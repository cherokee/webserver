from base import *

from tls_helpers import LocalServer, client_hello, connect, http_get
import socket
import time

MODERN_CIPHERS = [0x009e, 0xc02f]


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS handshake timeout"
        self.proxy_suitable = False
        self.wrapper_sensitive = True
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _request_ok (self, port):
        try:
            sock = connect ("127.0.0.1", port)
            try:
                reply = http_get (sock, "localhost", "/index.html")
            finally:
                sock.close ()
            return b"LOCAL-TLS" in reply
        except Exception:
            return False

    def _stalled_connection_closes (self, port, payload):
        raw = socket.create_connection (("127.0.0.1", port), 5)
        raw.settimeout (8)
        try:
            if payload:
                raw.sendall (payload)
            start = time.time ()

            # A stalled handshake must not block the rest of the server.
            time.sleep (0.2)
            if not self._request_ok (port):
                return False

            try:
                data = raw.recv (1)
            except Exception:
                return False
            elapsed = time.time () - start

            if data != b"":
                return False
            if elapsed < 1.0 or elapsed > 6.0:
                return False
            return True
        finally:
            raw.close ()

    def Run (self, host, port):
        # Keep the general connection timeout long so only the dedicated
        # handshake timeout can close the stalled connections quickly.
        with LocalServer (
                extra_server="server!tls!timeout_handshake = 2",
                timeout=20) as srv:
            if not srv.wait_tls ():
                return -1

            hello = client_hello (0x0303, MODERN_CIPHERS)
            if not self._stalled_connection_closes (srv.port, b""):
                return -1
            if not self._stalled_connection_closes (srv.port, hello[:24]):
                return -1

            if not self._request_ok (srv.port):
                return -1

        return 0
