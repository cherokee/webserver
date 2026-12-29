#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Opt-in response-compression benchmark for a built Cherokee worker.

This tool is separate from the numbered functional tests.  It generates a
deterministic corpus, starts private workers with one encoder/level at a
time, and measures response compression with a small raw HTTP client:

* static HTTP/1.0 (connection close);
* static HTTP/1.1 keep-alive follow-up on one connection;
* CGI-like HTTP/1.1 chunked responses over a keep-alive connection;
* identity responses as a reference;
* concurrent HTTP/1.1 requests from several client threads.

For every case it records decoded body bytes, wire body bytes (including
chunk framing), ratio, wall time, worker CPU time, RSS and first-body
latency as medians over repeats, and writes a JSON report.

Run it from a configured and built tree:

    python3 qa/tools/compress_bench.py --label baseline
    python3 qa/tools/compress_bench.py --codecs gzip --levels 1,6,9 \
        --report baseline.json

The worker is started without a QA wrapper: benchmark numbers are meant
to come from an uninstrumented build, outside Valgrind and sanitizers.
"""

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True

TOOL_DIR = os.path.dirname (os.path.abspath (__file__))
QA_SOURCE_DIR = os.path.dirname (TOOL_DIR)
QA_DIR = os.environ.get ("CHEROKEE_QA_BUILD_DIR")
if not QA_DIR:
    for candidate in (os.getcwd (), QA_SOURCE_DIR):
        if os.path.exists (os.path.join (candidate, "conf.py")):
            QA_DIR = candidate
            break
if not QA_DIR or not os.path.exists (os.path.join (QA_DIR, "conf.py")):
    sys.stderr.write ("ERROR: qa/conf.py is missing; configure and "
                      "build the tree first (or set CHEROKEE_QA_BUILD_DIR)\n")
    sys.exit (2)
for path in (QA_SOURCE_DIR, QA_DIR):
    if path not in sys.path:
        sys.path.insert (0, path)

from conf import CHEROKEE_PATH, CHEROKEE_MODS
from tls_helpers import LocalServer


def _package_version ():
    script = os.path.join (os.path.dirname (QA_DIR), "cherokee-config")
    if os.path.exists (script):
        try:
            proc = subprocess.run (["sh", script, "--version"],
                                   stdout = subprocess.PIPE,
                                   stderr = subprocess.DEVNULL,
                                   text = True, timeout = 5)
            if proc.returncode == 0:
                return proc.stdout.strip ()
        except (OSError, subprocess.SubprocessError):
            pass
    return None


DEFAULT_CODECS = ("gzip", "deflate")
DEFAULT_LEVELS = tuple (range (0, 10))
CONCURRENT_THREADS = 4
CONCURRENT_PER_THREAD = 4


# ---------------------------------------------------------------------------
# Deterministic corpus

def _lcg_bytes (seed, size):
    """Return `size` deterministic bytes from a 32-bit LCG."""
    out = bytearray (size)
    state = seed & 0xFFFFFFFF
    for index in range (size):
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        out[index] = (state >> 16) & 0xFF
    return bytes (out)


def _text_bytes (seed, size):
    """Return `size` deterministic compressible-ish text bytes."""
    words = [
        b"cherokee", b"server", b"encoding", b"compression", b"request",
        b"response", b"header", b"cache", b"stream", b"handler", b"body",
        b"content", b"length", b"chunked", b"identity", b"negotiation",
    ]
    out = bytearray ()
    state = seed & 0xFFFFFFFF
    line = 0
    while len (out) < size:
        state = (state * 1103515245 + 12345) & 0xFFFFFFFF
        picks = [words[(state >> (i * 3)) % len (words)] for i in range (8)]
        out.extend (b"%06d " % line)
        out.extend (b" ".join (picks))
        out.extend (b"\n")
        line += 1
    return bytes (out[:size])


def build_corpus (www, large_mb):
    """Write the benchmark fixtures below `www/bench`."""
    root = os.path.join (www, "bench")
    os.makedirs (root, exist_ok = True)
    fixtures = {}
    contents = {
        "tiny.html":     b"<html><body><h1>cherokee</h1></body></html>\n",
        "typical.html":  _text_bytes (1, 32 * 1024),
        "mixed.txt":     _text_bytes (2, 1024 * 1024),
        "random.bin":    _lcg_bytes (3, 512 * 1024),
        "photo.jpg":     _lcg_bytes (4, 256 * 1024),
        "large.dat":     _text_bytes (5, large_mb * 1024 * 1024),
    }
    for name, data in contents.items ():
        path = os.path.join (root, name)
        with open (path, "wb") as fh:
            fh.write (data)
        fixtures[name] = len (data)

    cgi_dir = os.path.join (www, "bench-cgi")
    os.makedirs (cgi_dir, exist_ok = True)
    cgi_path = os.path.join (cgi_dir, "writer.cgi")
    source = os.path.join (root, "typical.html")
    with open (cgi_path, "w", encoding = "utf-8") as fh:
        fh.write ("#!/bin/sh\n"
                  "echo 'Content-Type: text/plain'\n"
                  "echo\n"
                  "cat '%s'\n" % source)
    os.chmod (cgi_path, 0o755)
    return fixtures


def make_extra_vserver (codec, level):
    """Return the vserver rules for one codec/level configuration."""
    lines = [
        "vserver!1!rule!10!match = directory",
        "vserver!1!rule!10!match!directory = /bench",
        "vserver!1!rule!10!handler = file",
        "vserver!1!rule!10!encoder!%s = 1" % codec,
        "vserver!1!rule!11!match = directory",
        "vserver!1!rule!11!match!directory = /bench-cgi",
        "vserver!1!rule!11!handler = cgi",
        "vserver!1!rule!11!encoder!%s = 1" % codec,
    ]
    if level is not None:
        if codec in ("gzip", "deflate"):
            key = "compression_level"
        elif codec == "brotli":
            key = "quality"
        else:
            key = "level"
        lines.insert (3, "vserver!1!rule!10!encoder!%s!%s = %d"
                      % (codec, key, level))
        lines.insert (8, "vserver!1!rule!11!encoder!%s!%s = %d"
                      % (codec, key, level))
    return "\n".join (lines)


def available_plugins ():
    """Return encoder module base names available in this build.

    Checks both dynamic `libplugin_<module>` files in the module directory
    and static modules recorded in the generated loader header.
    """
    names = set ()
    directory = os.path.abspath (CHEROKEE_MODS)
    if directory and os.path.isdir (directory):
        for entry in os.listdir (directory):
            if entry.startswith ("libplugin_"):
                rest = entry[len ("libplugin_"):]
                for suffix in (".so", ".dylib", ".la", ".bundle"):
                    if rest.endswith (suffix):
                        rest = rest[:-len (suffix)]
                        break
                names.add (rest)

    loader = os.path.join (os.path.dirname (os.path.abspath (QA_DIR)),
                           "cherokee", "loader.autoconf.h")
    if os.path.isfile (loader):
        try:
            text = open (loader, "r", encoding = "utf-8",
                         errors = "replace").read ()
        except OSError:
            text = ""
        for module in ("gzip", "deflate", "brotli", "zstd"):
            if ("cherokee_%s_info" % module) in text:
                names.add (module)
    return names


# ---------------------------------------------------------------------------
# Minimal raw HTTP client with wire accounting and keep-alive support

class HTTPResponse:
    def __init__ (self, status, headers, body, wire_bytes, first_byte_s):
        self.status       = status
        self.headers      = headers
        self.body         = body
        self.wire_bytes   = wire_bytes
        self.first_byte_s = first_byte_s


class HTTPClient:
    def __init__ (self, port, timeout = 60):
        self.port = port
        self.timeout = timeout
        self.sock = None
        self.buf = b""
        self.taken = 0
        self.closed = True
        self._body_start = None
        self._first_byte_at = None
        self._started = 0.0

    def connect (self):
        if self.sock is not None:
            self.close ()
        self.sock = socket.create_connection (("127.0.0.1", self.port),
                                              self.timeout)
        self.sock.settimeout (self.timeout)
        self.buf = b""
        self.taken = 0
        self.closed = False

    def close (self):
        if self.sock is not None:
            try:
                self.sock.close ()
            except OSError:
                pass
        self.sock = None
        self.buf = b""
        self.closed = True

    def _recv (self):
        data = self.sock.recv (65536)
        if not data:
            raise EOFError ("connection closed")
        self.buf += data
        if (self._body_start is not None and
            self._first_byte_at is None and len (self.buf) > 0):
            self._first_byte_at = time.perf_counter ()

    def _read_until (self, marker):
        while marker not in self.buf:
            self._recv ()
        index = self.buf.index (marker) + len (marker)
        out = self.buf[:index]
        self.buf = self.buf[index:]
        self.taken += len (out)
        return out

    def _read_exact (self, size):
        while len (self.buf) < size:
            self._recv ()
        out = self.buf[:size]
        self.buf = self.buf[size:]
        self.taken += len (out)
        return out

    def _read_line (self):
        return self._read_until (b"\r\n")

    def _read_eof (self):
        chunks = [self.buf]
        self.taken += len (self.buf)
        self.buf = b""
        while True:
            try:
                data = self.sock.recv (65536)
            except ConnectionResetError:
                break
            if not data:
                break
            if self._body_start is not None and self._first_byte_at is None:
                self._first_byte_at = time.perf_counter ()
            chunks.append (data)
            self.taken += len (data)
        return b"".join (chunks)

    def request (self, method, path, version, headers, connection):
        if self.closed or self.sock is None:
            self.connect ()
        lines = ["%s %s HTTP/%s" % (method, path, version),
                 "Host: localhost",
                 "Connection: %s" % connection]
        for name, value in headers.items ():
            lines.append ("%s: %s" % (name, value))
        payload = ("\r\n".join (lines) + "\r\n\r\n").encode ("latin1")

        self._body_start = None
        self._first_byte_at = None
        self._started = time.perf_counter ()
        self.sock.sendall (payload)

        head = self._read_until (b"\r\n\r\n")
        # Header bytes are not part of the wire-body accounting.
        self.taken -= len (head)
        lines = head.decode ("latin1").split ("\r\n")
        status = int (lines[0].split (" ", 2)[1])
        parsed = {}
        for line in lines[1:]:
            if not line or ":" not in line:
                continue
            name, value = line.split (":", 1)
            parsed.setdefault (name.strip ().lower (), []).append (
                value.strip ())

        body = b""
        wire = 0
        no_body = (method == "HEAD" or 100 <= status < 200 or
                   status in (204, 304))
        if not no_body:
            before = self.taken
            if len (self.buf) > 0:
                self._first_byte_at = time.perf_counter ()
            self._body_start = time.perf_counter ()
            transfer = ",".join (
                parsed.get ("transfer-encoding", [])).lower ()
            if "chunked" in transfer:
                parts = []
                while True:
                    line = self._read_line ().decode ("latin1").strip ()
                    size = int (line.split (";", 1)[0].strip (), 16)
                    if size == 0:
                        while self._read_line () != b"\r\n":
                            pass
                        break
                    parts.append (self._read_exact (size))
                    if self._read_exact (2) != b"\r\n":
                        raise RuntimeError ("bad chunk terminator")
                body = b"".join (parts)
            elif "content-length" in parsed:
                length = int (parsed["content-length"][0])
                body = self._read_exact (length)
            else:
                body = self._read_eof ()
                self.close ()
            wire = self.taken - before
        latency = ((self._first_byte_at or time.perf_counter ()) -
                   self._started)

        response_connection = ",".join (
            parsed.get ("connection", [])).lower ()
        if (connection == "close" or version == "1.0" or
            "close" in response_connection):
            self.close ()
        return HTTPResponse (status, parsed, body, wire, latency)


# ---------------------------------------------------------------------------
# Worker CPU and RSS sampling

def _parse_cputime (text):
    text = text.strip ()
    if not text:
        return None
    days = 0
    if "-" in text:
        day_part, text = text.split ("-", 1)
        try:
            days = int (day_part)
        except ValueError:
            return None
    parts = text.split (":")
    try:
        values = [float (part) for part in parts if part != ""]
    except ValueError:
        return None
    if not values:
        return None
    seconds = 0.0
    for value in values:
        seconds = seconds * 60.0 + value
    return seconds + days * 86400


def worker_cpu_seconds (pid):
    if pid is None:
        return None
    try:
        out = subprocess.run (
            ["ps", "-o", "cputime=", "-p", str (pid)],
            stdout = subprocess.PIPE, stderr = subprocess.DEVNULL,
            text = True, timeout = 5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return _parse_cputime (out)


def worker_rss_kb (pid):
    if pid is None:
        return None
    for flags in (["-o", "rss=", "-p", str (pid)],
                  ["-o", "RSS", "-p", str (pid)]):
        try:
            out = subprocess.run (
                ["ps"] + flags, stdout = subprocess.PIPE,
                stderr = subprocess.DEVNULL, text = True, timeout = 5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        fields = out.split ()
        if fields:
            try:
                return int (fields[-1])
            except ValueError:
                pass
    return None


# ---------------------------------------------------------------------------
# Requests and measurement

def _request_headers (accept_encoding):
    headers = {}
    if accept_encoding:
        headers["Accept-Encoding"] = accept_encoding
    return headers


def _agent_cpu_combined (pid):
    """Worker CPU plus any CGI child CPU is not attributed here.

    `ps -o cputime` reports the worker process only; CGI children are
    short lived and their cost is visible in wall time.
    """
    return worker_cpu_seconds (pid)


def _run_round (port, path, mode, accept_encoding, requests, pid):
    headers = _request_headers (accept_encoding)
    requests_done = 0
    total_wire = 0
    body_len = None
    latencies = []

    def record (resp):
        nonlocal requests_done, total_wire, body_len
        if resp.status != 200:
            raise RuntimeError ("GET %s returned HTTP %d: %r"
                                % (path, resp.status, resp.body[:120]))
        requests_done += 1
        total_wire += resp.wire_bytes
        body_len = len (resp.body)
        latencies.append (resp.first_byte_s)

    if mode == "concurrent":
        errors = []
        lock = threading.Lock ()

        def worker ():
            try:
                for _ in range (CONCURRENT_PER_THREAD):
                    client = HTTPClient (port)
                    try:
                        resp = client.request (
                            "GET", path, "1.1", headers, "close")
                        with lock:
                            record (resp)
                    finally:
                        client.close ()
            except Exception as exc:
                with lock:
                    errors.append (str (exc))

        threads = [threading.Thread (target = worker, daemon = True)
                   for _ in range (CONCURRENT_THREADS)]
        for thread in threads:
            thread.start ()
        for thread in threads:
            thread.join (120)
        if any (thread.is_alive () for thread in threads):
            raise RuntimeError ("concurrent workers timed out")
        if errors:
            raise RuntimeError ("concurrent request failed: %s" % errors[0])

    elif mode in ("keepalive", "chunked"):
        client = HTTPClient (port)
        try:
            for index in range (requests):
                connection = ("keep-alive" if index + 1 < requests else "close")
                resp = client.request ("GET", path, "1.1", headers,
                                       connection)
                record (resp)
                if client.closed and index + 1 < requests:
                    client.connect ()
        finally:
            client.close ()

    else:
        version = "1.0" if mode in ("static10", "identity") else "1.1"
        for _ in range (requests):
            client = HTTPClient (port)
            try:
                resp = client.request ("GET", path, version, headers, "close")
                record (resp)
            finally:
                client.close ()

    return {
        "requests":  requests_done,
        "concurrency": (CONCURRENT_THREADS if mode == "concurrent" else 1),
        "body_bytes":  body_len if body_len is not None else 0,
        "wire_bytes": (total_wire / requests_done) if requests_done else 0,
        "latencies":   latencies,
    }


def measure_case (port, path, mode, accept_encoding, original_size,
                  requests, repeat, worker_pid):
    """Run a case `repeat` times and return median measurements.

    `requests` is the number of responses measured in one sample; for the
    concurrent mode it is `CONCURRENT_THREADS * CONCURRENT_PER_THREAD`.
    `body_bytes` is the decoded response body size, and `wire_bytes` is the
    average bytes received for the response body on the wire (including
    chunked framing) per response.
    """
    # Warm-up (compression state, caches, worker pages).
    for _ in range (2):
        _run_round (port, path, mode, accept_encoding, 1, worker_pid)

    samples = []
    for _round in range (repeat):
        cpu_before = _agent_cpu_combined (worker_pid)
        rss_before = worker_rss_kb (worker_pid)
        began = time.perf_counter ()
        result = _run_round (port, path, mode, accept_encoding, requests,
                             worker_pid)
        wall = time.perf_counter () - began
        cpu_after = _agent_cpu_combined (worker_pid)
        rss_after = worker_rss_kb (worker_pid)
        cpu = None
        if cpu_before is not None and cpu_after is not None:
            cpu = max (0.0, cpu_after - cpu_before)
        rss_values = [value for value in (rss_before, rss_after)
                      if value is not None]
        latencies = result["latencies"]
        samples.append ({
            "body_bytes":    result["body_bytes"],
            "wire_bytes":    result["wire_bytes"],
            "requests":      result["requests"],
            "concurrency":   result["concurrency"],
            "wall_s":        wall,
            "cpu_s":         cpu,
            "rss_kb":        max (rss_values) if rss_values else None,
            "first_byte_ms": (statistics.median (latencies) * 1000.0
                              if latencies else None),
            "bytes_per_s":   (original_size * result["requests"] / wall
                              if wall > 0 else 0.0),
            "rps":           (result["requests"] / wall if wall > 0 else 0.0),
        })

    def median_value (key):
        values = [sample[key] for sample in samples
                  if sample[key] is not None]
        if not values:
            return None
        return statistics.median (values)

    return {
        "body_bytes":    median_value ("body_bytes"),
        "wire_bytes":    median_value ("wire_bytes"),
        "wall_s":        median_value ("wall_s"),
        "cpu_s":         median_value ("cpu_s"),
        "rss_kb":        median_value ("rss_kb"),
        "first_byte_ms": median_value ("first_byte_ms"),
        "bytes_per_s":   median_value ("bytes_per_s"),
        "rps":           median_value ("rps"),
        "requests":      requests,
        "concurrency":   (CONCURRENT_THREADS if mode == "concurrent" else 1),
    }


def run_codec_level (codec, level, args):
    extra = make_extra_vserver (codec, level)
    server = LocalServer (extra_vserver = extra, tls = False, wrapper = None,
                          timeout = 60)
    results = []
    try:
        server._prepare ()
        # LocalServer._prepare creates the www tree and config file.
        fixture_sizes = build_corpus (
            os.path.join (server.tempdir, "www"), args.large_mb)
        port = server.port
        server._launch (server.config_path)
        server_ready = False
        deadline = time.time () + 30.0
        while time.time () < deadline:
            if server.proc.poll () is not None:
                raise RuntimeError ("worker exited during startup:\n%s"
                                    % server.output ())
            try:
                probe = socket.create_connection (("127.0.0.1", port), 0.3)
                probe.close ()
                server_ready = True
                break
            except OSError:
                time.sleep (0.05)
        if not server_ready:
            raise RuntimeError ("worker did not start:\n%s"
                                % server.output ())
        pid = server.proc.pid
        accept = "br" if codec == "brotli" else codec
        for name in ("tiny.html", "typical.html", "mixed.txt",
                     "random.bin", "photo.jpg", "large.dat"):
            if name not in fixture_sizes:
                continue
            if args.skip_large and name == "large.dat":
                continue
            size = fixture_sizes[name]
            if size >= 8 * 1024 * 1024:
                requests = 1
            elif size >= 1024 * 1024:
                requests = 2
            elif size >= 128 * 1024:
                requests = 4
            else:
                requests = 16
            case = measure_case (port, "/bench/" + name, "static10",
                                 accept, size, requests, args.repeat, pid)
            case.update ({"codec": codec, "level": level,
                          "fixture": name, "mode": "static10",
                          "orig_bytes": size})
            case["ratio"] = (case["body_bytes"] / size) if size else None
            results.append (case)

        # Static HTTP/1.1 keep-alive follow-up on one connection.
        size = fixture_sizes["typical.html"]
        case = measure_case (port, "/bench/typical.html", "keepalive",
                             accept, size, 8, args.repeat, pid)
        case.update ({"codec": codec, "level": level,
                      "fixture": "typical.html", "mode": "keepalive",
                      "orig_bytes": size})
        case["ratio"] = (case["body_bytes"] / size) if size else None
        results.append (case)

        # CGI-like chunked writer over HTTP/1.1 keep-alive.
        size = fixture_sizes["typical.html"]
        case = measure_case (port, "/bench-cgi/writer.cgi", "chunked",
                             accept, size, 8, args.repeat, pid)
        case.update ({"codec": codec, "level": level,
                      "fixture": "typical.html", "mode": "chunked",
                      "orig_bytes": size})
        case["ratio"] = (case["body_bytes"] / size) if size else None
        results.append (case)

        # Identity passthrough as a reference without Accept-Encoding.
        size = fixture_sizes["typical.html"]
        case = measure_case (port, "/bench/typical.html", "identity",
                             None, size, 8, args.repeat, pid)
        case.update ({"codec": "identity", "level": None,
                      "fixture": "typical.html", "mode": "identity",
                      "orig_bytes": size})
        case["ratio"] = 1.0
        results.append (case)

        # Concurrent requests from several client threads.
        size = fixture_sizes["typical.html"]
        concurrent_requests = CONCURRENT_THREADS * CONCURRENT_PER_THREAD
        case = measure_case (port, "/bench/typical.html", "concurrent",
                             accept, size, concurrent_requests,
                             args.repeat, pid)
        case.update ({"codec": codec, "level": level,
                      "fixture": "typical.html", "mode": "concurrent",
                      "orig_bytes": size})
        case["ratio"] = (case["body_bytes"] / size) if size else None
        results.append (case)
    finally:
        try:
            server.stop ()
        except Exception:
            pass
    return results


def parse_levels (text):
    if not text:
        return list (DEFAULT_LEVELS)
    levels = []
    for part in text.split (","):
        part = part.strip ()
        if not part:
            continue
        if "-" in part and not part.startswith ("-"):
            begin, end = part.split ("-", 1)
            levels.extend (range (int (begin), int (end) + 1))
        else:
            levels.append (int (part))
    return levels


def main (argv = None):
    parser = argparse.ArgumentParser (
        description = "Benchmark Cherokee response compression")
    parser.add_argument ("--codecs", default = ",".join (DEFAULT_CODECS),
                         help = "comma-separated codec list (gzip,deflate,"
                                "brotli,zstd; default gzip,deflate)")
    parser.add_argument ("--levels", default = None,
                         help = "levels list/range (default 0-9 for "
                                "gzip/deflate, 3 for zstd, 5 for brotli)")
    parser.add_argument ("--repeat", type = int, default = 3,
                         help = "measurement repeats (default 3)")
    parser.add_argument ("--large-mb", type = int, default = 10,
                         help = "size of large.dat in MiB (default 10)")
    parser.add_argument ("--skip-large", action = "store_true",
                         help = "skip the large.dat fixture")
    parser.add_argument ("--label", default = "unlabelled",
                         help = "label stored in the JSON report")
    parser.add_argument ("--report", default = None,
                         help = "write the JSON report to this file")
    args = parser.parse_args (argv)

    plugins = available_plugins ()
    codecs = [codec.strip () for codec in args.codecs.split (",")
              if codec.strip ()]
    results = []
    for codec in codecs:
        if plugins and codec not in plugins:
            sys.stderr.write ("Skipping %s: plugin is not built\n" % codec)
            continue
        if args.levels:
            levels = parse_levels (args.levels)
        elif codec == "zstd":
            levels = [3]
        elif codec == "brotli":
            levels = [5]
        else:
            levels = parse_levels (None)
        for level in levels:
            sys.stderr.write ("Running %s level %s...\n" % (codec, level))
            results.extend (run_codec_level (codec, level, args))

    report = {
        "label":      args.label,
        "generated":  time.strftime ("%Y-%m-%dT%H:%M:%SZ", time.gmtime ()),
        "host":       platform.node (),
        "platform":   platform.platform (),
        "machine":    platform.machine (),
        "version":    _package_version (),
        "server":     os.path.abspath (CHEROKEE_PATH),
        "module_dir": os.path.abspath (CHEROKEE_MODS),
        "repeat":     args.repeat,
        "results":    results,
    }
    text = json.dumps (report, indent = 2, sort_keys = True)
    if args.report:
        with open (args.report, "w", encoding = "utf-8") as fh:
            fh.write (text + "\n")
        sys.stderr.write ("Wrote %s (%d cases)\n"
                          % (args.report, len (results)))
    else:
        print (text)
    return 0


if __name__ == "__main__":
    sys.exit (main ())
