#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Stability and reliability scenarios for a built Cherokee worker.

This is an opt-in QA tool, separate from the functional tests.  It runs
private workers with self-contained configurations and measures both
protocol correctness under load and resource stability on Linux.  The
scenarios cover static HTTP and keep-alive, chunked uploads, TLS and
failed handshakes, malformed requests, graceful reloads, and verified
upstream TLS through the proxy and SCGI handlers.

Run it from a configured and built tree:

    python3 qa/tools/stability.py --scenarios http --duration 30
    python3 qa/tools/stability.py --scenarios all --duration 300
    python3 qa/tools/stability.py --scenarios http --wrapper memcheck

The tool needs the QA TLS fixture files for scenarios that use TLS.
`make stress` generates them in the same way as `make test`.  Resource
metrics use `/proc` and are reported as unavailable on other platforms.
"""

import argparse
import http.client
import json
import os
import random
import socket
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
for path in (QA_DIR, QA_SOURCE_DIR):
    if path not in sys.path:
        sys.path.insert (0, path)

from conf import (SSL_CERT_FILE, SSL_CERT_KEY_FILE, SSL_CA_FILE,
                  SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE)
from tls_backend import TLSBackend
from tls_helpers import LocalServer, LocalSupervisor, client_context
import wrappers

SCENARIO_NAMES = ("http", "chunked", "tls", "failures", "reload",
                  "proxy", "scgi")

TLS_FIXTURES = (SSL_CERT_FILE, SSL_CERT_KEY_FILE, SSL_CA_FILE,
                SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE)


class LoadError (RuntimeError):
    """A server answered a request incorrectly."""


class ScenarioError (RuntimeError):
    """A scenario could not be configured or the worker failed."""


class Counters:
    """Thread-safe request and diagnostic counters."""

    def __init__ (self):
        self.lock      = threading.Lock ()
        self.requests  = 0
        self.failures  = 0
        self.injections = 0
        self.reloads   = 0
        self.errors    = []

    def request (self, count=1):
        with self.lock:
            self.requests += count

    def inject (self, count=1):
        with self.lock:
            self.injections += count

    def reload (self):
        with self.lock:
            self.reloads += 1

    def fail (self, message):
        with self.lock:
            self.failures += 1
            if len (self.errors) < 10:
                self.errors.append (message)


class ScenarioResult:
    """Outcome and measurements for one scenario."""

    def __init__ (self, name):
        self.name       = name
        self.duration   = 0.0
        self.requests   = 0
        self.failures   = 0
        self.injections = 0
        self.reloads    = 0
        self.metrics    = {}
        self.errors     = []

    def add_error (self, message):
        self.errors.append (str (message))

    @property
    def passed (self):
        return not self.errors

    def to_dict (self):
        return {
            "name":       self.name,
            "passed":     self.passed,
            "duration":   round (self.duration, 3),
            "requests":   self.requests,
            "failures":   self.failures,
            "injections": self.injections,
            "reloads":    self.reloads,
            "metrics":    self.metrics,
            "errors":     list (self.errors),
        }


class ResourceMonitor:
    """Sample the resources of a worker process tree from /proc.

    The root PID is a callable so a supervisor's tree can change during
    a reload.  Only the server processes themselves are counted; short
    lived CGI children do not distort the totals.
    """

    def __init__ (self, root_pid, interval=0.25):
        self._root_pid  = root_pid
        self._interval  = interval
        self._stop      = threading.Event ()
        self._thread    = None
        self.samples    = []

    @staticmethod
    def _children_of (pid):
        """Return direct child PIDs without scanning all of /proc."""
        path = "/proc/%d/task/%d/children" % (pid, pid)
        try:
            with open (path, "r") as f:
                return [int (part) for part in f.read ().split ()]
        except (OSError, ValueError):
            return None

    @staticmethod
    def _children_map ():
        """Fallback for kernels without the per-task children file."""
        children = {}
        try:
            entries = os.listdir ("/proc")
        except OSError:
            return None
        for entry in entries:
            if not entry.isdigit ():
                continue
            pid = int (entry)
            try:
                with open ("/proc/%d/stat" % pid, "rb") as f:
                    data = f.read ()
            except OSError:
                continue
            end = data.rfind (b")")
            if end < 0:
                continue
            fields = data[end + 2:].split ()
            if len (fields) < 2:
                continue
            try:
                ppid = int (fields[1])
            except ValueError:
                continue
            children.setdefault (ppid, []).append (pid)
        return children

    @staticmethod
    def _is_server (pid):
        try:
            exe = os.readlink ("/proc/%d/exe" % pid)
        except OSError:
            exe = ""
        if os.path.basename (exe) in ("cherokee", "cherokee-worker"):
            return True
        try:
            with open ("/proc/%d/cmdline" % pid, "rb") as f:
                cmdline = f.read ()
        except OSError:
            return False
        return b"cherokee-worker" in cmdline

    @classmethod
    def _pids (cls, root):
        if not os.path.isdir ("/proc"):
            return []
        fallback = None
        result   = []
        queue    = [root]
        seen     = set ()
        while queue:
            pid = queue.pop (0)
            if pid in seen:
                continue
            seen.add (pid)
            if (pid == root) or cls._is_server (pid):
                result.append (pid)
            children = cls._children_of (pid)
            if children is None:
                if fallback is None:
                    fallback = cls._children_map () or {}
                children = fallback.get (pid, [])
            queue.extend (children)
        return result

    def sample (self):
        if not os.path.isdir ("/proc"):
            return None
        try:
            root = self._root_pid ()
        except Exception:
            return None
        if root is None:
            return None
        pids = self._pids (root)
        if not pids:
            return None

        rss_kb  = 0
        fds     = 0
        threads = 0
        live    = []
        for pid in pids:
            try:
                with open ("/proc/%d/status" % pid, "r") as f:
                    status = f.read ()
            except OSError:
                continue
            pid_rss     = None
            pid_threads = None
            for line in status.splitlines ():
                if line.startswith ("VmRSS:"):
                    pid_rss = int (line.split ()[1])
                elif line.startswith ("Threads:"):
                    pid_threads = int (line.split ()[1])
            if pid_rss is None or pid_threads is None:
                continue
            try:
                pid_fds = len (os.listdir ("/proc/%d/fd" % pid))
            except OSError:
                pid_fds = 0
            rss_kb  += pid_rss
            fds     += pid_fds
            threads += pid_threads
            live.append (pid)
        if not live:
            return None
        return {"pids": sorted (live), "rss_kb": rss_kb,
                "fds": fds, "threads": threads}

    def _loop (self):
        while not self._stop.wait (self._interval):
            sample = self.sample ()
            if sample is not None:
                self.samples.append (sample)

    def start (self):
        self._thread = threading.Thread (target=self._loop, daemon=True)
        self._thread.start ()

    def stop (self):
        self._stop.set ()
        if self._thread is not None:
            self._thread.join (timeout=2)
            self._thread = None


# ---------------------------------------------------------------------------
# HTTP and raw request helpers

def _close_conn (state):
    conn = state.get ("conn")
    if conn is not None:
        try:
            conn.close ()
        except Exception:
            pass
        state["conn"] = None


def _http_get (state, host, port, path, tls=False, body_check=None,
               retries=1, timeout=5):
    """Fetch one path over a persistent connection, retrying once.

    Reusing `state` exercises keep-alive; `reconnect_every` closes the
    connection periodically to exercise handshakes and connection churn.
    """
    last_error = None
    for attempt in range (retries + 1):
        conn = state.get ("conn")
        try:
            if conn is None:
                timeout_scaled = wrappers.scale_timeout (timeout)
                if tls:
                    if state.get ("ctx") is None:
                        state["ctx"] = client_context ()
                    conn = http.client.HTTPSConnection (
                        host, port, timeout=timeout_scaled,
                        context=state["ctx"])
                else:
                    conn = http.client.HTTPConnection (
                        host, port, timeout=timeout_scaled)
                state["conn"] = conn
            conn.request ("GET", path,
                          headers={"Host": "localhost",
                                   "Connection": "keep-alive"})
            resp = conn.getresponse ()
            status = resp.status
            will_close = resp.will_close
            body = resp.read ()
            if will_close or conn.sock is None:
                _close_conn (state)
            if status != 200:
                raise LoadError ("GET %s returned HTTP %d" % (path, status))
            if body_check is not None:
                body_check (body)
            state["n"] = state.get ("n", 0) + 1
            every = state.get ("reconnect_every")
            if every and (state["n"] % every) == 0:
                _close_conn (state)
            return
        except LoadError:
            _close_conn (state)
            raise
        except (OSError, http.client.HTTPException) as exc:
            _close_conn (state)
            last_error = exc
            if attempt < retries:
                delay = wrappers.scale_timeout (0.02 * (attempt + 1))
                time.sleep (delay if delay is not None else 0.02)
                continue
            raise
    raise last_error


def _health_check (srv, path="/index.html", tls=False, expected=b"LOCAL-TLS"):
    state = {"conn": None}
    last_error = None
    for attempt in range (20):
        try:
            _http_get (state, srv.host, srv.port, path, tls=tls,
                       retries=0, timeout=5,
                       body_check=lambda body: _require_contains (body, expected))
            return True, None
        except Exception as exc:
            last_error = exc
            time.sleep (wrappers.scale_timeout (0.05))
    _close_conn (state)
    return False, str (last_error)


def _require_contains (body, expected):
    if expected not in body:
        raise LoadError ("response body did not contain %r" % (expected,))


def _read_until_close (sock, limit=262144):
    chunks = []
    total  = 0
    while total < limit:
        try:
            data = sock.recv (8192)
        except (socket.timeout, OSError):
            break
        if not data:
            break
        chunks.append (data)
        total += len (data)
    return b"".join (chunks)


def _raw_request (host, port, wire, read_reply=True, timeout=3):
    timeout_scaled = wrappers.scale_timeout (timeout)
    sock = socket.create_connection ((host, port), timeout_scaled)
    try:
        sock.settimeout (timeout_scaled)
        sock.sendall (wire)
        try:
            sock.shutdown (socket.SHUT_WR)
        except OSError:
            pass
        if read_reply:
            return _read_until_close (sock)
        return b""
    finally:
        sock.close ()


# ---------------------------------------------------------------------------
# Scenarios

class _BaseScenario:
    name             = "base"
    tls_required     = False
    health_path      = "/index.html"
    health_body      = b"LOCAL-TLS"

    def __init__ (self, opts):
        self.opts    = opts
        self.wrapper = opts.wrapper

    def create_server (self):
        raise NotImplementedError

    def after_start (self, srv):
        pass

    def close (self):
        pass

    def wait_ready (self, srv):
        if self.tls_required:
            return srv.wait_tls ()
        return srv.wait_ready ()

    def new_client (self, srv):
        return {}

    def close_client (self, state):
        _close_conn (state)

    def client_request (self, srv, state, rng, counters):
        raise NotImplementedError

    def trigger_interval (self):
        return None

    def trigger (self, srv, counters):
        pass

    def health_check (self, srv):
        return _health_check (srv, self.health_path,
                              tls=self.tls_required, expected=self.health_body)

    def server_kwargs (self, tls=False, extra_server="", extra_vserver=""):
        server = "server!thread_number = %d\n%s" % (
            self.opts.server_threads, extra_server)
        return {"tls": tls, "extra_server": server,
                "extra_vserver": extra_vserver, "wrapper": self.wrapper}


def _populate_www (srv):
    www = os.path.join (srv.tempdir, "www")
    small = b"stability-small-payload\n" * 32
    big   = bytes ((i * 17 + 3) % 251 for i in range (65536))
    with open (os.path.join (www, "small.txt"), "wb") as f:
        f.write (small)
    with open (os.path.join (www, "big.bin"), "wb") as f:
        f.write (big)
    return small, big


class HttpScenario (_BaseScenario):
    name = "http"

    def create_server (self):
        return LocalServer (**self.server_kwargs (tls=False))

    def after_start (self, srv):
        self.small, self.big = _populate_www (srv)

    def new_client (self, srv):
        return {"conn": None, "n": 0, "reconnect_every": 16}

    def client_request (self, srv, state, rng, counters):
        choice = rng.randrange (10)
        if choice < 6:
            path  = "/index.html"
            check = lambda body: (_require_eq (body, b"LOCAL-TLS\n"))
        elif choice < 9:
            path  = "/small.txt"
            check = lambda body: (_require_eq (body, self.small))
        else:
            path  = "/big.bin"
            check = lambda body: (_require_eq (body, self.big))
        _http_get (state, srv.host, srv.port, path, tls=False,
                   body_check=check, retries=1)
        counters.request ()


def _require_eq (body, expected):
    if body != expected:
        raise LoadError ("response body differed from expected (%d vs %d bytes)"
                         % (len (body), len (expected)))


class ChunkedScenario (_BaseScenario):
    name = "chunked"

    CONF_VSERVER = """
vserver!1!rule!2!match = directory
vserver!1!rule!2!match!directory = /cgi
vserver!1!rule!2!handler = cgi
"""

    CGI_SCRIPT = """#!/bin/sh
printf 'Content-Type: text/plain\\r\\n\\r\\n'
cat
"""

    HEAD = (b"POST /cgi/echo.cgi HTTP/1.0\r\n"
            b"Host: localhost\r\n"
            b"Transfer-Encoding: chunked\r\n"
            b"Connection: close\r\n\r\n")

    def create_server (self):
        return LocalServer (**self.server_kwargs (
            tls=False, extra_vserver=self.CONF_VSERVER))

    def after_start (self, srv):
        cgi_dir = os.path.join (srv.tempdir, "www", "cgi")
        os.mkdir (cgi_dir)
        script = os.path.join (cgi_dir, "echo.cgi")
        with open (script, "w") as f:
            f.write (self.CGI_SCRIPT)
        os.chmod (script, 0o755)

    def new_client (self, srv):
        return {"n": 0}

    def _inject_bad_chunk (self, srv, rng):
        bodies = (b"7fffffff\r\nAAAA",
                  b"ffffffff\r\nAAAA",
                  b"5\r\nhel",
                  b"5\r\nhelloXX0\r\n\r\n",
                  b"5\r\nhello\r\n0\r\nXX",
                  b"5\r\nhello\r\n0\r\n",
                  b"\r\n\r\n",
                  b"")
        wire = self.HEAD + rng.choice (bodies)
        try:
            _raw_request (srv.host, srv.port, wire, read_reply=True, timeout=2)
        except OSError:
            pass

    def client_request (self, srv, state, rng, counters):
        state["n"] += 1
        if (state["n"] % 12) == 0:
            self._inject_bad_chunk (srv, rng)
            counters.inject ()
            return

        length  = rng.randrange (8, 257)
        payload = bytes (rng.getrandbits (8) for _ in range (length))
        chunks  = []
        offset  = 0
        while offset < len (payload):
            size = rng.randrange (1, min (64, len (payload) - offset) + 1)
            chunks.append (b"%x\r\n" % size +
                           payload[offset:offset + size] + b"\r\n")
            offset += size
        wire = self.HEAD + b"".join (chunks) + b"0\r\n\r\n"

        # Split the wire bytes across several writes.  TCP may coalesce
        # them, but it still exercises incremental server reads.
        parts = []
        start = 0
        while start < len (wire):
            take = rng.randrange (1, 32)
            parts.append (wire[start:start + take])
            start += take
        timeout = wrappers.scale_timeout (5)
        sock = socket.create_connection ((srv.host, srv.port), timeout)
        try:
            sock.settimeout (timeout)
            for part in parts:
                sock.sendall (part)
            try:
                sock.shutdown (socket.SHUT_WR)
            except OSError:
                pass
            reply = _read_until_close (sock)
        finally:
            sock.close ()
        first = reply.split (b"\r\n", 1)[0]
        if b" 200 " not in first:
            raise LoadError ("chunked POST returned %r" % (first,))
        if payload not in reply:
            raise LoadError ("chunked POST reply did not contain the body")
        counters.request ()


class TlsScenario (_BaseScenario):
    name         = "tls"
    tls_required = True

    def create_server (self):
        return LocalServer (**self.server_kwargs (tls=True))

    def after_start (self, srv):
        self.small, self.big = _populate_www (srv)

    def new_client (self, srv):
        return {"conn": None, "n": 0, "reconnect_every": 5,
                "ctx": client_context ()}

    def _noise (self, srv, rng):
        payloads = (b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
                    b"\x16\x03\x01\x00\x05hello",
                    b"\x16\x03\x01\x00",
                    b"not tls\r\n")
        timeout = wrappers.scale_timeout (2)
        try:
            sock = socket.create_connection ((srv.host, srv.port), timeout)
        except OSError:
            raise
        try:
            sock.settimeout (timeout)
            sock.sendall (rng.choice (payloads))
        except OSError:
            pass
        finally:
            sock.close ()

    def client_request (self, srv, state, rng, counters):
        state["n"] += 1
        if (state["n"] % 25) == 0:
            self._noise (srv, rng)
            counters.inject ()
            return
        choice = rng.randrange (8)
        if choice < 5:
            path  = "/index.html"
            check = lambda body: (_require_eq (body, b"LOCAL-TLS\n"))
        elif choice < 7:
            path  = "/small.txt"
            check = lambda body: (_require_eq (body, self.small))
        else:
            path  = "/big.bin"
            check = lambda body: (_require_eq (body, self.big))
        _http_get (state, srv.host, srv.port, path, tls=True,
                   body_check=check, retries=1)
        counters.request ()


class FailuresScenario (_BaseScenario):
    name = "failures"

    MALFORMED = (
        b"GARBAGE\r\n\r\n",
        b"GET / HTTP/1.1\r\nHost: localhost\r\n",
        b"GET / HTTP/1.1\r\nHost: localhost\r\nX-Big: " + b"A" * 4096 + b"\r\n\r\n",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\nffffffff\r\nAAAA",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n5\r\nhel",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n5\r\nhelloXX0\r\n\r\n",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\nXX",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n",
        b"POST / HTTP/1.0\r\nHost: localhost\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n\r\n\r\n",
        b"GET / HTTP/1.1\r\nHost: localhost\r\nContent-Length: -1\r\n\r\n",
        b"\x00\x01\x02\x03\r\n\r\n",
    )

    def create_server (self):
        return LocalServer (**self.server_kwargs (tls=False))

    def new_client (self, srv):
        return {"conn": None, "n": 0}

    def client_request (self, srv, state, rng, counters):
        state["n"] += 1
        if (state["n"] % 4) == 0:
            _http_get (state, srv.host, srv.port, "/index.html", tls=False,
                       body_check=lambda body: _require_eq (body, b"LOCAL-TLS\n"),
                       retries=1)
            counters.request ()
            return
        wire = rng.choice (self.MALFORMED)
        try:
            _raw_request (srv.host, srv.port, wire, read_reply=True, timeout=2)
        except OSError:
            pass
        counters.inject ()


class ReloadScenario (_BaseScenario):
    name         = "reload"
    tls_required = True

    def create_server (self):
        return LocalSupervisor (**self.server_kwargs (tls=True))

    def after_start (self, srv):
        self.small, self.big = _populate_www (srv)

    def new_client (self, srv):
        return {"conn": None, "n": 0, "reconnect_every": 8,
                "ctx": client_context ()}

    def client_request (self, srv, state, rng, counters):
        _http_get (state, srv.host, srv.port, "/index.html", tls=True,
                   body_check=lambda body: _require_eq (body, b"LOCAL-TLS\n"),
                   retries=4)
        counters.request ()

    def trigger_interval (self):
        return self.opts.reload_interval

    def trigger (self, srv, counters):
        srv.reload ()
        counters.reload ()

    def health_check (self, srv):
        return _health_check (srv, "/index.html", tls=True,
                              expected=b"LOCAL-TLS")


class _NullList:
    """Ignore recorder entries in the TLS backend during soak runs."""

    def append (self, item):
        pass


class _QuietTLSBackend (TLSBackend):
    def __init__ (self, *args, **kwargs):
        TLSBackend.__init__ (self, *args, **kwargs)
        self.sni      = _NullList ()
        self.alpn     = _NullList ()
        self.resumed  = _NullList ()
        self.requests = _NullList ()


class _UpstreamScenario (_BaseScenario):
    tls_required = True
    protocol     = "http"
    handler      = "proxy"
    front_path   = "/"
    backend_body = b"BACKEND-OK"

    def __init__ (self, opts):
        _BaseScenario.__init__ (self, opts)
        self.backend = None

    def create_server (self):
        self.backend = _QuietTLSBackend (
            SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE,
            protocol=self.protocol, body=self.backend_body)
        bport = self.backend.start ()
        ca    = os.path.abspath (SSL_CA_FILE)
        server = ("source!1!type = host\n"
                  "source!1!host = 127.0.0.1:%d\n"
                  "source!1!tls = 1\n"
                  "source!1!tls_ca_file = %s\n" % (bport, ca))
        vserver = ("vserver!1!rule!2!match = default\n"
                   "vserver!1!rule!2!handler = %s\n"
                   "vserver!1!rule!2!handler!balancer = round_robin\n"
                   "vserver!1!rule!2!handler!balancer!source!1 = 1\n"
                   % self.handler)
        return LocalServer (**self.server_kwargs (
            tls=True, extra_server=server, extra_vserver=vserver))

    def close (self):
        if self.backend is not None:
            self.backend.stop ()
            self.backend = None

    def new_client (self, srv):
        return {"conn": None, "n": 0, "reconnect_every": 8,
                "ctx": client_context ()}

    def client_request (self, srv, state, rng, counters):
        _http_get (state, srv.host, srv.port, self.front_path, tls=True,
                   body_check=lambda body: _require_contains (
                       body, self.backend_body),
                   retries=2)
        counters.request ()

    def health_check (self, srv):
        return _health_check (srv, self.front_path, tls=True,
                              expected=self.backend_body)


class ProxyScenario (_UpstreamScenario):
    name         = "proxy"
    protocol     = "http"
    handler      = "proxy"
    front_path   = "/"
    backend_body = b"PROXY-TLS-OK"


class ScgiScenario (_UpstreamScenario):
    name         = "scgi"
    protocol     = "scgi"
    handler      = "scgi"
    front_path   = "/scgi"
    backend_body = b"SCGI-TLS-OK"


_SCENARIOS = {
    "http":     HttpScenario,
    "chunked":  ChunkedScenario,
    "tls":      TlsScenario,
    "failures": FailuresScenario,
    "reload":   ReloadScenario,
    "proxy":    ProxyScenario,
    "scgi":     ScgiScenario,
}


# ---------------------------------------------------------------------------
# Runner

def _require_tls_fixtures ():
    missing = [path for path in TLS_FIXTURES if not os.path.exists (path)]
    if missing:
        raise ScenarioError (
            "missing TLS fixtures (%s); build the QA fixtures first, "
            "for example with `make test-ssl`" % ", ".join (missing))


def _run_phase (scenario, srv, seconds, opts, trigger=False):
    counters = Counters ()
    if seconds <= 0:
        return counters
    stop_event = threading.Event ()
    deadline   = time.monotonic () + seconds
    states     = [scenario.new_client (srv) for _ in range (opts.concurrency)]

    def worker (index):
        rng = random.Random (opts.seed * 1000003 + index)
        state = states[index]
        while not stop_event.is_set () and time.monotonic () < deadline:
            try:
                scenario.client_request (srv, state, rng, counters)
            except Exception as exc:
                counters.fail ("%s worker %d: %s: %s"
                               % (scenario.name, index,
                                  type (exc).__name__, exc))
                if counters.failures >= 20:
                    stop_event.set ()
                    break
                delay = wrappers.scale_timeout (0.01)
                time.sleep (delay if delay is not None else 0.01)

    threads = []
    for index in range (opts.concurrency):
        thread = threading.Thread (target=worker, args=(index,), daemon=True)
        threads.append (thread)
        thread.start ()

    interval = scenario.trigger_interval () if trigger else None
    next_trigger = (time.monotonic () + interval) if interval else None
    try:
        while time.monotonic () < deadline:
            if (srv.proc is None) or (srv.proc.poll () is not None):
                counters.fail ("server process exited during load")
                stop_event.set ()
                break
            if interval and time.monotonic () >= next_trigger:
                try:
                    scenario.trigger (srv, counters)
                except Exception as exc:
                    counters.fail ("reload trigger failed: %s: %s"
                                   % (type (exc).__name__, exc))
                    stop_event.set ()
                    break
                next_trigger = time.monotonic () + interval
            time.sleep (0.02)
    finally:
        stop_event.set ()
        join_timeout = wrappers.scale_timeout (5)
        join_deadline = time.monotonic () + (join_timeout or 5)
        for thread in threads:
            remaining = join_deadline - time.monotonic ()
            thread.join (timeout=max (0.05, remaining))
            if thread.is_alive ():
                counters.fail ("client worker did not stop")
        for state in states:
            scenario.close_client (state)
    return counters


def _metrics_summary (monitor, baseline, final, opts):
    if baseline is None or final is None:
        reason = ("/proc is not available"
                  if not os.path.isdir ("/proc")
                  else "worker process was not found")
        return {"available": False, "reason": reason}

    samples = list (monitor.samples)
    samples.extend ([baseline, final])
    peak = {
        "rss_kb":  max (sample["rss_kb"] for sample in samples),
        "fds":     max (sample["fds"] for sample in samples),
        "threads": max (sample["threads"] for sample in samples),
    }
    growth = {
        "rss_kb":  final["rss_kb"] - baseline["rss_kb"],
        "fds":     final["fds"] - baseline["fds"],
        "threads": final["threads"] - baseline["threads"],
    }
    return {
        "available": True,
        "baseline":  baseline,
        "final":     final,
        "peak":      peak,
        "growth":    growth,
        "thresholds": {
            "rss_kb":  opts.max_rss_growth_kb,
            "fds":     opts.max_fd_growth,
            "threads": opts.max_thread_growth,
        },
    }


def _check_metrics (result, metrics, opts):
    if not metrics.get ("available"):
        return
    growth = metrics["growth"]
    if growth["rss_kb"] > opts.max_rss_growth_kb:
        result.add_error (
            "worker RSS grew by %d KiB (threshold %d KiB)"
            % (growth["rss_kb"], opts.max_rss_growth_kb))
    if growth["fds"] > opts.max_fd_growth:
        result.add_error (
            "worker file descriptors grew by %d (threshold %d)"
            % (growth["fds"], opts.max_fd_growth))
    if growth["threads"] > opts.max_thread_growth:
        result.add_error (
            "worker threads grew by %d (threshold %d)"
            % (growth["threads"], opts.max_thread_growth))


def _run_scenario (scenario, opts):
    result  = ScenarioResult (scenario.name)
    srv     = None
    monitor = None
    started = time.monotonic ()
    try:
        if scenario.tls_required:
            _require_tls_fixtures ()
        srv = scenario.create_server ()
        srv.start ()
        scenario.after_start (srv)
        if not scenario.wait_ready (srv):
            output = srv.output ()
            raise ScenarioError (
                "worker did not become ready%s"
                % (("\n" + output) if output else ""))

        monitor = ResourceMonitor (
            lambda: srv.proc.pid if srv.proc is not None else None,
            interval=opts.sample_interval)
        monitor.start ()

        warmup = _run_phase (scenario, srv, opts.warmup, opts, trigger=False)
        if warmup.failures:
            result.add_error ("warmup failures: " +
                              "; ".join (warmup.errors[:3]))
        settle = wrappers.scale_timeout (opts.settle)
        time.sleep (settle if settle is not None else opts.settle)
        baseline = monitor.sample ()

        counts = _run_phase (scenario, srv, opts.duration, opts, trigger=True)
        result.requests   = counts.requests
        result.failures   = counts.failures
        result.injections = counts.injections
        result.reloads    = counts.reloads
        for error in counts.errors:
            result.add_error (error)

        time.sleep (settle if settle is not None else opts.settle)
        final = monitor.sample ()
        time.sleep (0.05)
        monitor.stop ()
        metrics = _metrics_summary (monitor, baseline, final, opts)
        result.metrics = metrics
        _check_metrics (result, metrics, opts)

        healthy, error = scenario.health_check (srv)
        if not healthy:
            result.add_error ("health check failed: %s" % error)
    except wrappers.WrapperError as exc:
        result.add_error ("wrapper: %s" % exc)
    except Exception as exc:
        result.add_error ("%s: %s" % (type (exc).__name__, exc))
    finally:
        if monitor is not None:
            monitor.stop ()
        try:
            if srv is not None:
                try:
                    srv.stop ()
                except wrappers.WrapperError as exc:
                    result.add_error ("wrapper: %s" % exc)
                except Exception as exc:
                    result.add_error ("cleanup: %s: %s"
                                      % (type (exc).__name__, exc))
        finally:
            scenario.close ()
    result.duration = time.monotonic () - started
    return result


def _parse_scenarios (value):
    names = []
    for item in value.split (","):
        item = item.strip ().lower ()
        if not item:
            continue
        if item == "all":
            for name in SCENARIO_NAMES:
                if name not in names:
                    names.append (name)
            continue
        if item not in _SCENARIOS:
            raise ValueError ("unknown scenario: %s" % item)
        if item not in names:
            names.append (item)
    if not names:
        raise ValueError ("no scenarios selected")
    return names


def _build_parser ():
    parser = argparse.ArgumentParser (
        description="Run Cherokee QA stability and reliability scenarios.",
        epilog="Resource metrics require Linux /proc; elsewhere the "
               "protocol scenarios still run and report metrics as "
               "unavailable.  TLS scenarios need the QA SSL fixtures.")
    parser.add_argument (
        "--scenarios", default=",".join (SCENARIO_NAMES),
        help="comma-separated scenarios or 'all' (default: all)")
    parser.add_argument (
        "--duration", type=float, default=10.0,
        help="measured load time per scenario in seconds (default: 10)")
    parser.add_argument (
        "--warmup", type=float, default=1.0,
        help="warm-up load time per scenario in seconds (default: 1)")
    parser.add_argument (
        "--settle", type=float, default=0.5,
        help="idle settle time before resource samples (default: 0.5)")
    parser.add_argument (
        "--concurrency", type=int, default=4,
        help="client worker threads per scenario (default: 4)")
    parser.add_argument (
        "--server-threads", type=int, default=8,
        help="worker server!thread_number (default: 8)")
    parser.add_argument (
        "--seed", type=int, default=1,
        help="deterministic workload seed (default: 1)")
    parser.add_argument (
        "--reload-interval", type=float, default=0.5,
        help="seconds between graceful reloads in the reload scenario")
    parser.add_argument (
        "--sample-interval", type=float, default=0.25,
        help="resource sample interval in seconds (default: 0.25)")
    parser.add_argument (
        "--max-rss-growth-kb", type=int, default=16384,
        help="allowed RSS growth after warm-up in KiB")
    parser.add_argument (
        "--max-fd-growth", type=int, default=8,
        help="allowed file-descriptor growth after warm-up")
    parser.add_argument (
        "--max-thread-growth", type=int, default=2,
        help="allowed thread-count growth after warm-up")
    parser.add_argument (
        "--wrapper", default="none",
        metavar="{none,memcheck,helgrind,drd}",
        help="run private workers under a wrapper (default: none)")
    parser.add_argument (
        "--report", default=None,
        help="write a JSON report to this path")
    return parser


def main (argv=None):
    parser = _build_parser ()
    opts = parser.parse_args (argv)

    try:
        scenario_names = _parse_scenarios (opts.scenarios)
        if opts.duration <= 0:
            raise ValueError ("duration must be positive")
        if opts.warmup < 0:
            raise ValueError ("warmup cannot be negative")
        if opts.settle < 0:
            raise ValueError ("settle cannot be negative")
        if opts.concurrency < 1:
            raise ValueError ("concurrency must be at least 1")
        if opts.server_threads < 1:
            raise ValueError ("server threads must be at least 1")
        if opts.reload_interval <= 0:
            raise ValueError ("reload interval must be positive")
        if opts.sample_interval <= 0:
            raise ValueError ("sample interval must be positive")
        if min (opts.max_rss_growth_kb, opts.max_fd_growth,
                opts.max_thread_growth) < 0:
            raise ValueError ("resource thresholds cannot be negative")
    except ValueError as exc:
        parser.error (str (exc))

    try:
        wrapper = wrappers.make_wrapper (opts.wrapper)
    except (ValueError, wrappers.WrapperError) as exc:
        parser.error (str (exc))
    opts.wrapper = wrapper
    wrappers.set_active_wrapper (wrapper)

    report_path = os.path.abspath (opts.report) if opts.report else None
    os.chdir (QA_DIR)

    results = []
    print ("Stability scenarios: %s" % ", ".join (scenario_names),
           flush=True)
    for name in scenario_names:
        print ("Running %s scenario..." % name, flush=True)
        scenario = _SCENARIOS[name] (opts)
        result   = _run_scenario (scenario, opts)
        results.append (result)
        status = "PASS" if result.passed else "FAIL"
        print ("%-10s %s  (%d requests, %d failures, %d injections, "
               "%d reloads, %.2fs)"
               % (name, status, result.requests, result.failures,
                  result.injections, result.reloads, result.duration),
               flush=True)
        metrics = result.metrics
        if metrics.get ("available"):
            base  = metrics["baseline"]
            final = metrics["final"]
            peak  = metrics["peak"]
            growth = metrics["growth"]
            print ("           rss %d -> %d KiB (peak %d, delta %+d); "
                   "fds %d -> %d (peak %d, delta %+d); "
                   "threads %d -> %d (peak %d, delta %+d)"
                   % (base["rss_kb"], final["rss_kb"], peak["rss_kb"],
                      growth["rss_kb"],
                      base["fds"], final["fds"], peak["fds"],
                      growth["fds"],
                      base["threads"], final["threads"], peak["threads"],
                      growth["threads"]),
                   flush=True)
        else:
            print ("           resources: unavailable (%s)"
                   % metrics.get ("reason", "unknown"), flush=True)
        for error in result.errors:
            print ("           error: %s" % error, flush=True)

    overall = all (result.passed for result in results)
    print ("Overall: %s" % ("PASS" if overall else "FAIL"), flush=True)

    if report_path:
        report = {
            "ok":        overall,
            "scenarios": [result.to_dict () for result in results],
            "options": {
                "duration":          opts.duration,
                "warmup":            opts.warmup,
                "settle":            opts.settle,
                "concurrency":       opts.concurrency,
                "server_threads":    opts.server_threads,
                "seed":              opts.seed,
                "reload_interval":   opts.reload_interval,
                "sample_interval":   opts.sample_interval,
                "max_rss_growth_kb": opts.max_rss_growth_kb,
                "max_fd_growth":     opts.max_fd_growth,
                "max_thread_growth": opts.max_thread_growth,
                "wrapper":           opts.wrapper.name
                                     if opts.wrapper is not None else "none",
            },
        }
        with open (report_path, "w") as f:
            json.dump (report, f, indent=2, sort_keys=True)
            f.write ("\n")

    return 0 if overall else 1


if __name__ == "__main__":
    try:
        sys.exit (main ())
    except KeyboardInterrupt:
        sys.stderr.write ("\nInterrupted\n")
        sys.exit (130)
