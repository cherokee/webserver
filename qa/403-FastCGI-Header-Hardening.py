from base import *
from fcgi_backend import connect, read_response, status_code, run_fcgi

DIR = "/fcgi403"


def get_request (path="/x", keepalive=False):
    conn = b"keep-alive" if keepalive else b"close"
    return (b"GET %s%s HTTP/1.1\r\nHost: localhost\r\nConnection: %s\r\n\r\n"
            % (DIR.encode (), path.encode (), conn))


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI response header parsing hardening"
        self.proxy_suitable = False
        self.private_server = True

    def _expect_502 (self, mode):
        with run_fcgi (mode, directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ())
                head, body = read_response (sock)
                assert status_code (head) == 502, \
                    "%s: %r %r" % (mode, head, body)
                for leaked in (b"\r\nHTTP/", b"\r\nStatus:",
                               b"\r\nLocation:", b"\r\nX-Backend:"):
                    assert leaked not in head, \
                        "%s: leaked %r in %r" % (mode, leaked, head)
            finally:
                sock.close ()

    def Run (self, host, port):
        for mode in ("malformed_status", "short_status",
                     "malformed_headers_with_location",
                     "junk_content_length", "negative_content_length",
                     "duplicate_content_length", "oversized_headers"):
            self._expect_502 (mode)

        # Identical repeated Content-Length headers are accepted.
        with run_fcgi ("duplicate_same_content_length",
                       directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ())
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
            finally:
                sock.close ()

        return 0
