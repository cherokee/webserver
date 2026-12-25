from base import *

from tls_helpers import LocalServer, connect, http_get
import socket

# The first TLS listener is a wildcard one, so a redirect that named the
# first TLS listener of the server would use the wrong port.  The request
# arrives on the plain 127.0.0.1 listener, so the redirect must name the
# TLS listener of that same interface.
BINDS = [
    (True,  "0.0.0.0"),
    (True,  "127.0.0.1"),
    (False, "127.0.0.1"),
]

VSERVER = """
vserver!1!hsts = 1
vserver!1!hsts!max_age = 63072000
vserver!1!hsts!subdomains = 1
vserver!1!hsts!preload = 1
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "HSTS redirect: port, status and header directives"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _plain (self, port, request):
        sock = socket.create_connection (("127.0.0.1", port), 4)
        sock.settimeout (4)
        try:
            sock.sendall (request)
            data = b""
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                data += chunk
        finally:
            sock.close ()
        return data

    def Run (self, host, port):
        # max_age is a non-negative integer of seconds: junk, negative
        # numbers and overflow abort startup instead of becoming 0.
        for max_age in ("abc", "-1", "12x", "99999999999999999999"):
            vserver = ("vserver!1!hsts = 1\n"
                       "vserver!1!hsts!max_age = %s\n" % max_age)
            rc, _out = LocalServer (extra_vserver=vserver).expect_failure ()
            if (rc is None) or (rc == 0):
                return -1

        with LocalServer (extra_vserver=VSERVER, binds=BINDS) as srv:
            if not srv.wait_tls ():
                return -1
            first_tls, loop_tls, plain = srv.ports

            # Plain request: 308 to the TLS listener of the same interface.
            reply = self._plain (plain, b"GET /some/path?q=1&r=2 HTTP/1.0\r\n"
                                        b"Host: example.test\r\n\r\n")
            head = reply.split (b"\r\n\r\n", 1)[0]
            if not head.startswith (b"HTTP/1.") or b" 308 " not in head:
                return -1
            location = b"Location: https://example.test:%d/some/path?q=1&r=2" % loop_tls
            if location not in head:
                return -1
            if (b":%d/" % first_tls) in head:
                return -1

            # 308 instead of the obsolete 426 + Upgrade handshake.
            if b"Upgrade:" in head:
                return -1

            # POST is redirected with the same status, so the method and
            # the request body survive the hop.
            reply = self._plain (plain, b"POST /submit HTTP/1.0\r\n"
                                        b"Host: example.test\r\n"
                                        b"Content-Length: 0\r\n\r\n")
            head = reply.split (b"\r\n\r\n", 1)[0]
            if b" 308 " not in head:
                return -1
            if b"Location: https://example.test:" not in head:
                return -1
            if b"/submit" not in head:
                return -1

            # Secure responses carry the canonical directives.
            sock = connect (host, loop_tls, timeout=4)
            try:
                secure = http_get (sock, "example.test", "/index.html")
            finally:
                sock.close ()
            header = (b"Strict-Transport-Security: max-age=63072000; "
                      b"includeSubDomains; preload")
            if header not in secure:
                return -1
        return 0
