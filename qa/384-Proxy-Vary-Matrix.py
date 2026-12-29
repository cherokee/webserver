from base import *
from util import *

import gzip
import socket
import threading

from tls_helpers import LocalServer

DIR  = "proxy384"
BODY = ("Proxy compression body line %04d\n" % i for i in range(128))
BODY = "".join (BODY).encode ("utf-8")
GZIP_BODY = gzip.compress (BODY)


def _tokens (values):
    tokens = []
    for value in values:
        for token in value.split (","):
            token = token.strip ().lower ()
            if token:
                tokens.append (token)
    return tokens


class Backend:
    """Small HTTP backend with per-path status/headers/body responses."""

    def __init__ (self):
        self.responses = {}
        self.sock = None
        self.thread = None
        self.stopped = False

    def add (self, path, status, headers, body = b""):
        lines = ["HTTP/1.1 %s" % status]
        for name, value in headers:
            lines.append ("%s: %s" % (name, value))
        if status.startswith (("200", "205", "302")):
            if not any (name.lower () == "content-length"
                        for name, _ in headers):
                lines.append ("Content-Length: %d" % len (body))
        self.responses[path] = ("\r\n".join (lines) + "\r\n\r\n").encode () + body

    def start (self):
        self.sock = socket.socket ()
        self.sock.setsockopt (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind (("127.0.0.1", 0))
        self.sock.listen (16)
        self.sock.settimeout (0.2)
        self.port = self.sock.getsockname ()[1]
        self.thread = threading.Thread (target = self._serve, daemon = True)
        self.thread.start ()
        return self.port

    def stop (self):
        self.stopped = True
        if self.sock is not None:
            try:
                self.sock.close ()
            except OSError:
                pass
            self.sock = None
        if self.thread is not None:
            self.thread.join (timeout = 2)
            self.thread = None

    def _serve (self):
        while not self.stopped:
            sock = self.sock
            if sock is None:
                return
            try:
                conn, _addr = sock.accept ()
            except socket.timeout:
                continue
            except OSError:
                return
            worker = threading.Thread (target = self._connection,
                                       args = (conn,), daemon = True)
            worker.start ()

    def _connection (self, conn):
        try:
            conn.settimeout (5)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv (4096)
                if not chunk:
                    return
                data += chunk
            line = data.split (b"\r\n", 1)[0].decode ("latin1")
            path = line.split (" ")[1]
            response = self.responses.get (path)
            if response is None:
                response = (b"HTTP/1.1 404 Not Found\r\n"
                            b"Content-Length: 0\r\n\r\n")
            conn.sendall (response)
        except OSError:
            pass
        finally:
            try:
                conn.close ()
            except OSError:
                pass


def _start_backend ():
    backend = Backend ()
    backend.add ("/plain", "200 OK",
                 [("Content-Type", "text/plain")], BODY)
    backend.add ("/cookie", "200 OK",
                 [("Content-Type", "text/plain"), ("Vary", "Cookie")], BODY)
    backend.add ("/star", "200 OK",
                 [("Content-Type", "text/plain"), ("Vary", "*")], BODY)
    backend.add ("/ae", "200 OK",
                 [("Content-Type", "text/plain"),
                  ("Vary", "Accept-Encoding")], BODY)
    backend.add ("/upce", "200 OK",
                 [("Content-Type", "text/plain"),
                  ("Content-Encoding", "gzip")], GZIP_BODY)
    backend.add ("/upcevary", "200 OK",
                 [("Content-Type", "text/plain"),
                  ("Vary", "Accept-Encoding"),
                  ("Content-Encoding", "gzip")], GZIP_BODY)
    backend.add ("/no-content", "204 No Content", [])
    backend.add ("/reset", "205 Reset Content", [])
    backend.add ("/redirect", "302 Found",
                 [("Location", "/elsewhere")], b"")
    backend.add ("/not-modified", "304 Not Modified",
                 [("ETag", '"384"')])
    backend.start ()
    return backend


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Proxy full-header Vary and encoding matrix"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return HAVE_ZLIB

    @staticmethod
    def _request (port, method, path, ae = None):
        headers = ["%s /%s%s HTTP/1.1" % (method, DIR, path),
                   "Host: localhost",
                   "Connection: close"]
        if ae is not None:
            headers.append ("Accept-Encoding: %s" % ae)
        sock = socket.create_connection (("127.0.0.1", port), 5)
        try:
            sock.sendall (("\r\n".join (headers) + "\r\n\r\n").encode ())
            data = b""
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                data += chunk
        finally:
            sock.close ()
        head, _, body = data.partition (b"\r\n\r\n")
        lines = head.decode ("latin1").split ("\r\n")
        status = int (lines[0].split (" ", 2)[1])
        parsed = {}
        for line in lines[1:]:
            if ":" not in line:
                continue
            name, value = line.split (":", 1)
            parsed.setdefault (name.strip ().lower (), []).append (value.strip ())
        return status, parsed, body

    @staticmethod
    def _check (condition, message):
        if not condition:
            raise AssertionError (message)

    def _vary_tokens (self, headers):
        return _tokens (headers.get ("vary", []))

    def _expect_body (self, headers, body):
        if headers.get ("content-encoding", [""])[0].lower () == "gzip":
            self._check (gzip.decompress (body) == BODY,
                         "decoded body mismatch")
        else:
            self._check (body == BODY, "identity body mismatch")

    def Run (self, host, port):
        backend = _start_backend ()
        extra_server = ("source!1!type = host\n"
                        "source!1!host = 127.0.0.1:%d\n" % backend.port)
        extra_vserver = """
vserver!1!rule!2!match = directory
vserver!1!rule!2!match!directory = /proxy384
vserver!1!rule!2!handler = proxy
vserver!1!rule!2!handler!balancer = round_robin
vserver!1!rule!2!handler!balancer!source!1 = 1
vserver!1!rule!2!encoder!gzip = 1
"""
        try:
            with LocalServer (extra_server = extra_server,
                              extra_vserver = extra_vserver,
                              tls = False) as srv:
                def ready (port):
                    st, _h, _b = self._request (port, "GET", "/plain")
                    return st == 200
                if not srv.wait_for (ready):
                    return -1

                # Plain identity response still carries Vary when the rule
                # configures an encoder.
                st, h, b = self._request (srv.port, "GET", "/plain")
                self._check (st == 200 and b == BODY, "plain identity")
                self._check ("content-encoding" not in h, "identity encoded")
                self._check (self._vary_tokens (h) == ["accept-encoding"],
                             "identity Vary: %r" % h.get ("vary"))

                # Encoded proxy response carries Content-Encoding and Vary.
                st, h, b = self._request (srv.port, "GET", "/plain", "gzip")
                self._check (st == 200, "plain status %d" % st)
                self._check (h.get ("content-encoding") == ["gzip"],
                             "plain CE: %r" % h.get ("content-encoding"))
                self._check (self._vary_tokens (h) == ["accept-encoding"],
                             "plain Vary: %r" % h.get ("vary"))
                self._expect_body (h, b)

                # Existing Vary tokens are merged without duplicates.
                st, h, b = self._request (srv.port, "GET", "/cookie", "gzip")
                self._check (st == 200 and h.get ("content-encoding") == ["gzip"],
                             "cookie response headers")
                self._check (self._vary_tokens (h) == ["cookie", "accept-encoding"],
                             "cookie Vary: %r" % h.get ("vary"))
                self._expect_body (h, b)

                st, h, b = self._request (srv.port, "GET", "/ae", "gzip")
                self._check (st == 200 and h.get ("content-encoding") == ["gzip"],
                             "ae response headers")
                self._check (self._vary_tokens (h) == ["accept-encoding"],
                             "ae Vary duplicated: %r" % h.get ("vary"))
                self._expect_body (h, b)

                # Vary: * stays untouched.
                st, h, b = self._request (srv.port, "GET", "/star", "gzip")
                self._check (st == 200 and h.get ("content-encoding") == ["gzip"],
                             "star response headers")
                self._check (self._vary_tokens (h) == ["*"],
                             "star Vary: %r" % h.get ("vary"))
                self._expect_body (h, b)

                # Upstream Content-Encoding is passed through once and the
                # upstream Vary (present or absent) is left untouched.
                for path in ("/upce", "/upcevary"):
                    st, h, b = self._request (srv.port, "GET", path, "gzip")
                    self._check (st == 200, "%s status %d" % (path, st))
                    self._check (h.get ("content-encoding") == ["gzip"],
                                 "%s CE: %r" % (path, h.get ("content-encoding")))
                    self._check (b == GZIP_BODY,
                                 "%s body was re-encoded" % path)
                    tokens = self._vary_tokens (h)
                    if path == "/upce":
                        self._check (not tokens,
                                     "upstream CE gained Vary: %r" % tokens)
                    else:
                        self._check (tokens == ["accept-encoding"],
                                     "upstream Vary: %r" % tokens)

                # Non-200 statuses skip Vary and Content-Encoding.
                for path, expected in (("/no-content", 204),
                                       ("/reset", 205),
                                       ("/redirect", 302)):
                    st, h, b = self._request (srv.port, "GET", path, "gzip")
                    self._check (st == expected,
                                 "%s status %d" % (path, st))
                    self._check ("content-encoding" not in h,
                                 "%s encoded" % path)
                    self._check (not self._vary_tokens (h),
                                 "%s Vary: %r" % (path, h.get ("vary")))

                # A 304 response keeps Vary (the 200 would have it) but has
                # no Content-Encoding.
                st, h, b = self._request (srv.port, "GET", "/not-modified",
                                          "gzip")
                self._check (st == 304, "304 status %d" % st)
                self._check ("content-encoding" not in h, "304 encoded")
                self._check (self._vary_tokens (h) == ["accept-encoding"],
                             "304 Vary: %r" % h.get ("vary"))

                # HEAD mirrors GET headers (including Content-Encoding) with
                # no body.
                st, h, b = self._request (srv.port, "HEAD", "/plain", "gzip")
                self._check (st == 200 and b == b"", "HEAD response")
                self._check (h.get ("content-encoding") == ["gzip"],
                             "HEAD CE: %r" % h.get ("content-encoding"))
                self._check (self._vary_tokens (h) == ["accept-encoding"],
                             "HEAD Vary: %r" % h.get ("vary"))

                # Explicit identity refusal still falls back to identity.
                st, h, b = self._request (srv.port, "GET", "/plain",
                                          "identity;q=0")
                self._check (st == 200 and b == BODY,
                             "identity refusal fallback")
                self._check ("content-encoding" not in h,
                             "identity refusal encoded")
        finally:
            backend.stop ()
        return 0
