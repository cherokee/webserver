from base import *

from tls_helpers import (client_hello, connect, has_server_hello,
                         http_get, raw_exchange, tls_record,
                         TLS12)
import os

MODERN_CIPHERS = [0x009e, 0xc02f]


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS handshake robustness and close_notify"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        self.WriteFile (www, "tls327.txt", 0o644, "TLS327-OK")

    def _alive (self, host, port):
        try:
            sock = connect (host, port)
            try:
                reply = http_get (sock, "localhost", "/tls327.txt")
            finally:
                sock.close ()
            return b"TLS327-OK" in reply
        except Exception:
            return False

    def _abrupt_tls_close (self, host, port, request=None):
        sock = connect (host, port)
        if request is not None:
            sock.sendall (request)
        fd = sock.detach ()
        os.close (fd)

    def Run (self, host, port):
        hello = client_hello (TLS12, MODERN_CIPHERS)

        malformed = [
            ("truncated ClientHello", hello[:20], True),
            ("truncated record header", b"\x16\x03\x03\x00\x40", True),
            ("malformed handshake", tls_record (0x16, TLS12,
                                                b"\x01\x00\x00\x00"), False),
            ("garbage plaintext", b"not a TLS ClientHello\r\n", False),
        ]
        for _label, payload, half_close in malformed:
            reply = raw_exchange (host, port, payload,
                                  timeout=2, half_close=half_close)
            if has_server_hello (reply):
                return -1
            if not self._alive (host, port):
                return -1

        # A normal HTTP/1.0 response must end with a TLS close_notify.
        # suppress_ragged_eofs=False turns an omitted close_notify into
        # ssl.SSLEOFError, so read_all() completing without an exception
        # verifies the server's clean TLS shutdown.
        try:
            sock = connect (host, port, suppress_ragged_eofs=False)
            try:
                reply = http_get (sock, "localhost", "/tls327.txt")
            finally:
                sock.close ()
        except Exception:
            return -1
        if b"TLS327-OK" not in reply:
            return -1

        # A client that drops the TCP connection without sending close_notify
        # must not crash or wedge the worker, both mid-request and while the
        # server is replying.
        try:
            self._abrupt_tls_close (
                host, port,
                b"GET /tls327.txt HTTP/1.0\r\nHost: localhost\r\n")
            self._abrupt_tls_close (
                host, port,
                b"GET /tls327.txt HTTP/1.0\r\nHost: localhost\r\n\r\n")
        except Exception:
            return -1

        if not self._alive (host, port):
            return -1

        return 0
