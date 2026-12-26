from base import *

from conf import SSL_CA_FILE, SSL_CERT_FILE, SSL_CERT_KEY_FILE
from tls_helpers import (LocalServer, client_hello, connect, raw_exchange,
                         TLS10, TLS12)
import wrappers
import ssl
import time

MODERN_CIPHERS = [0x009e, 0xc02f]


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS handshake failure categories and log rate limit"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _wait_count (self, srv, needle, count, timeout=4.0):
        deadline = time.time () + wrappers.scale_timeout (timeout)
        while time.time () < deadline:
            text = srv.output ()
            if text.count (needle) >= count:
                return count
            time.sleep (0.05)
        return srv.output ().count (needle)

    def Run (self, host, port):
        hello = client_hello (TLS12, MODERN_CIPHERS)

        # 1. Each failure class gets its own message.
        with LocalServer () as srv:
            if not srv.wait_tls ():
                return -1

            raw_exchange ("127.0.0.1", srv.port,
                          client_hello (TLS10, MODERN_CIPHERS), timeout=2)
            if self._wait_count (srv, "protocol mismatch", 1) < 1:
                return -1

            raw_exchange ("127.0.0.1", srv.port,
                          client_hello (TLS12, [0x0005]), timeout=2)
            if self._wait_count (srv, "no shared cipher", 1) < 1:
                return -1

            # Plain HTTP sent to a TLS port is a protocol mismatch too.
            raw_exchange ("127.0.0.1", srv.port,
                          b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n", timeout=2)
            if self._wait_count (srv, "protocol mismatch", 2) < 2:
                return -1

            # An ALPN offer without HTTP/1.1 has its own failure class.
            try:
                sock = connect ("127.0.0.1", srv.port, alpn=["h2"])
                sock.close ()
                return -1
            except ssl.SSLError:
                pass
            if self._wait_count (srv, "ALPN negotiation failed", 1) < 1:
                return -1
            # The protocol mismatch class must not have picked it up.
            if srv.output ().count ("protocol mismatch") != 2:
                return -1

            raw_exchange ("127.0.0.1", srv.port, hello[:20],
                          timeout=2, half_close=True)
            if self._wait_count (srv, "connection closed", 1) < 1:
                return -1

            if "(127.0.0.1)" not in srv.output ():
                return -1

        # 2. A rejected client certificate is reported as such.
        with LocalServer (extra_vserver=("vserver!1!ssl_client_certs = require\n"
                                         "vserver!1!ssl_ca_list_file = %s\n"
                                         % SSL_CA_FILE)) as srv:
            if not srv.wait_tls ():
                return -1

            try:
                sock = connect ("127.0.0.1", srv.port,
                                cert=(SSL_CERT_FILE, SSL_CERT_KEY_FILE),
                                timeout=4, suppress_ragged_eofs=False)
                sock.sendall (b"GET / HTTP/1.0\r\n\r\n")
                sock.recv (64)
                sock.close ()
            except Exception:
                pass

            if self._wait_count (srv, "certificate verification failed", 1) < 1:
                return -1

        # 3. Repeats of one class are rate limited.
        with LocalServer () as srv:
            if not srv.wait_tls ():
                return -1

            for _ in range (15):
                raw_exchange ("127.0.0.1", srv.port,
                              client_hello (TLS10, MODERN_CIPHERS), timeout=2)

            time.sleep (0.3)
            logged = srv.output ().count ("protocol mismatch")
            if logged < 1 or logged >= 15:
                return -1

        return 0
