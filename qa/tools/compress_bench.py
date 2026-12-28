#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Opt-in response-compression benchmark for a built Cherokee worker.

This tool is separate from the numbered functional tests.  It generates a
deterministic corpus, starts private workers with one encoder/level at a
time, fetches every fixture over static HTTP/1.0, static HTTP/1.1 and a
CGI-like chunked writer, and records compressed sizes, wire bytes, wall
time, worker CPU time, RSS and first-body latency as JSON.

Run it from a configured and built tree:

    python3 qa/tools/compress_bench.py --label baseline
    python3 qa/tools/compress_bench.py --codecs gzip --levels 1,6,9 \
        --report baseline.json

The worker is started without a QA wrapper: benchmark numbers are meant
to come from an uninstrumented build, outside Valgrind and sanitizers.
"""

import argparse
import http.client
import json
import os
import platform
import statistics
import subprocess
import sys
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
    """Return plugin base names present in the build's module directory."""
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
    return names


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
# Requests

def fetch_once (port, path, mode, accept_encoding):
    """Issue one request and return (body_bytes, wire_body_bytes, latency)."""
    host = "127.0.0.1"
    if mode == "chunked":
        conn = http.client.HTTPConnection (host, port, timeout = 60)
    else:
        conn = http.client.HTTPConnection (host, port, timeout = 60)
    headers = {"Host": "localhost"}
    if mode == "static10":
        headers["Connection"] = "close"
    elif mode in ("static11", "identity"):
        headers["Connection"] = "close"
    else:
        headers["Connection"] = "keep-alive"
    if accept_encoding:
        headers["Accept-Encoding"] = accept_encoding

    began = time.perf_counter ()
    try:
        conn.request ("GET", path, headers = headers)
        resp = conn.getresponse ()
        if resp.status != 200:
            body = resp.read ()
            raise RuntimeError ("GET %s returned HTTP %d: %r"
                                % (path, resp.status, body[:120]))
        first = resp.read (1)
        first_latency = time.perf_counter () - began
        rest = resp.read ()
        body = first + rest
    finally:
        conn.close ()
    wire = len (body)
    return body, wire, first_latency


def measure_case (port, path, mode, accept_encoding, original_size,
                  requests, repeat, worker_pid):
    """Run `requests` requests and return median measurement dict."""
    samples = []
    for _warm in range (2):
        fetch_once (port, path, mode, accept_encoding)
    for _round in range (repeat):
        cpu_before = worker_cpu_seconds (worker_pid)
        rss_before = worker_rss_kb (worker_pid)
        began = time.perf_counter ()
        bytes_wire = 0
        body_len = None
        latencies = []
        for _ in range (requests):
            body, wire, latency = fetch_once (
                port, path, mode, accept_encoding)
            bytes_wire += wire
            body_len = len (body)
            latencies.append (latency)
        wall = time.perf_counter () - began
        cpu_after = worker_cpu_seconds (worker_pid)
        rss_after = worker_rss_kb (worker_pid)
        cpu = None
        if cpu_before is not None and cpu_after is not None:
            cpu = max (0.0, cpu_after - cpu_before)
        rss_values = [value for value in (rss_before, rss_after)
                      if value is not None]
        samples.append ({
            "body_bytes":    body_len if body_len is not None else 0,
            "wire_bytes":    bytes_wire,
            "wall_s":        wall,
            "cpu_s":         cpu,
            "rss_kb":        max (rss_values) if rss_values else None,
            "first_byte_ms": statistics.median (latencies) * 1000.0,
            "bytes_per_s":   (original_size * requests / wall) if wall > 0 else 0.0,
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
        import socket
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
                          "requests": requests, "orig_bytes": size})
            case["ratio"] = (case["body_bytes"] / size) if size else None
            results.append (case)

        # CGI-like chunked writer over HTTP/1.1 keep-alive.
        size = fixture_sizes["typical.html"]
        case = measure_case (port, "/bench-cgi/writer.cgi", "chunked",
                             accept, size, 8, args.repeat, pid)
        case.update ({"codec": codec, "level": level,
                      "fixture": "typical.html", "mode": "chunked",
                      "requests": 8, "orig_bytes": size})
        case["ratio"] = (case["body_bytes"] / size) if size else None
        results.append (case)

        # Identity passthrough as a reference without Accept-Encoding.
        size = fixture_sizes["typical.html"]
        case = measure_case (port, "/bench/typical.html", "identity",
                             None, size, 8, args.repeat, pid)
        case.update ({"codec": "identity", "level": None,
                      "fixture": "typical.html", "mode": "identity",
                      "requests": 8, "orig_bytes": size})
        case["ratio"] = 1.0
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
        if "-" in part:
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
        plugin_name = {"brotli": "brotli", "zstd": "zstd"}.get (codec, codec)
        if plugins and plugin_name not in plugins:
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
