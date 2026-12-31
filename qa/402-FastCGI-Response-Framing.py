import socket
import time

from base import *
from fcgi_backend import connect, read_response, status_code, run_fcgi

DIR = "/fcgi402"


def get_request (path="/x", keepalive=True):
    conn = b"keep-alive" if keepalive else b"close"
    return (b"GET %s%s HTTP/1.1\r\nHost: localhost\r\nConnection: %s\r\n\r\n"
            % (DIR.encode (), path.encode (), conn))


def no_second_response (sock):
    """Send another request and require that no response bytes arrive."""
    try:
        sock.sendall (get_request ("/second"))
    except OSError:
        return True
    try:
        data = sock.recv (1024)
    except (socket.timeout, TimeoutError):
        return False
    except OSError:
        return True
    return data == b""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI response framing and validation"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        self._bodyless_keepalive ()
        self._eof_without_end ()
        self._close_empty ()
        self._content_length_mismatch ()
        self._bad_records ()
        self._unknown_record ()
        self._app_status ()
        self._stderr ()
        self._trailing_records ()
        return 0

    def _bodyless_keepalive (self):
        with run_fcgi ("bodyless_sleep", directory=DIR,
                       sleep_after=10.0) as (srv, backend):
            sock = connect (srv.port, timeout=2.0)
            try:
                sock.sendall (get_request ("/bodyless"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"", body

                # The response is complete after END_REQUEST even though the
                # backend has not closed its socket.  Keep-alive must work.
                sock.sendall (get_request ("/second"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"", body
            finally:
                sock.close ()

    def _eof_without_end (self):
        with run_fcgi ("eof_no_end", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/eof"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
                assert no_second_response (sock)
            finally:
                sock.close ()
            assert len (backend.recorded ()) == 1, backend.recorded ()

    def _close_empty (self):
        with run_fcgi ("close_empty", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/empty", keepalive=False))
                head, body = read_response (sock)
                assert status_code (head) == 502, head
            finally:
                sock.close ()

    def _content_length_mismatch (self):
        # Short body: close the client connection, never reuse keep-alive.
        with run_fcgi ("short_body", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/short"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
                assert no_second_response (sock)
            finally:
                sock.close ()

        # Long body: emit only the declared length and close.
        with run_fcgi ("long_body", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/long"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
                try:
                    extra = sock.recv (1024)
                except (socket.timeout, TimeoutError):
                    extra = b"timeout"
                assert extra == b"", extra
            finally:
                sock.close ()

        # Content-Length: 0 with extra bytes is still a framing error.
        with run_fcgi ("content_length_zero_extra", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/zero"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"", body
                try:
                    extra = sock.recv (1024)
                except (socket.timeout, TimeoutError):
                    extra = b"timeout"
                assert extra == b"", extra
            finally:
                sock.close ()

    def _bad_records (self):
        bad_modes = [
            "bad_end_request_id",
            "bad_stdout_id",
            "bad_protocol_status",
            "short_end_request",
            "bad_version",
            "bad_type",
        ]
        for mode in bad_modes:
            with run_fcgi (mode, directory=DIR) as (srv, backend):
                sock = connect (srv.port)
                try:
                    sock.sendall (get_request ("/bad", keepalive=False))
                    head, body = read_response (sock)
                    assert status_code (head) == 502, \
                        "%s: %r %r" % (mode, head, body)
                finally:
                    sock.close ()

    def _unknown_record (self):
        with run_fcgi ("unknown_type", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/unknown"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
            finally:
                sock.close ()

    def _app_status (self):
        with run_fcgi ("app_status", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                for _ in range (2):
                    sock.sendall (get_request ("/appstatus"))
                    head, body = read_response (sock)
                    assert status_code (head) == 200, head
                    assert body == b"abc", body
            finally:
                sock.close ()

    def _stderr (self):
        with run_fcgi ("stderr", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/stderr", keepalive=False))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"ok", body
            finally:
                sock.close ()
        output = srv.output ()
        assert "\x01" not in output and "\x02" not in output, output
        assert "line one line two.." in output, output

    def _trailing_records (self):
        with run_fcgi ("trailing_stdout", directory=DIR) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/trailing"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body

                sock.sendall (get_request ("/second"))
                head, body = read_response (sock)
                assert status_code (head) == 200, head
                assert body == b"abc", body
            finally:
                sock.close ()
