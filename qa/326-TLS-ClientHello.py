from base import *

from tls_helpers import (client_hello, connect, http_get, has_alert,
                         has_server_hello, raw_exchange,
                         SSL3, TLS10, TLS11, TLS12)
import os

# A minimal TLS 1.2 cipher list that the default server configuration
# supports, used as the positive control for the raw ClientHello builder.
MODERN_DHE_CIPHER = 0x009e          # TLS_DHE_RSA_WITH_AES_128_GCM_SHA256
MODERN_ECDHE_CIPHER = 0xc02f        # TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256

# Cipher suites from the old default list that must no longer negotiate.
LEGACY_CIPHERS = [
    0x000a,                         # TLS_RSA_WITH_3DES_EDE_CBC_SHA
    0x002f,                         # TLS_RSA_WITH_AES_128_CBC_SHA
    0x0035,                         # TLS_RSA_WITH_AES_256_CBC_SHA
    0x0005,                         # TLS_RSA_WITH_RC4_128_SHA
]


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS ClientHello protocol and cipher policy"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        self.WriteFile (www, "tls326.txt", 0o644, "TLS326-OK")

    def _alive (self, host, port):
        try:
            sock = connect (host, port)
            try:
                reply = http_get (sock, "localhost", "/tls326.txt")
            finally:
                sock.close ()
            return b"TLS326-OK" in reply
        except Exception:
            return False

    def Run (self, host, port):
        # Positive control: this proves the raw ClientHello itself is valid.
        hello = client_hello (TLS12,
                              [MODERN_DHE_CIPHER, MODERN_ECDHE_CIPHER])
        reply = raw_exchange (host, port, hello)
        if not has_server_hello (reply):
            return -1

        # Protocol versions older than TLS 1.2 must be refused by the server.
        for version, label in ((TLS11, "TLS 1.1"),
                               (TLS10, "TLS 1.0"),
                               (SSL3,  "SSL 3.0")):
            reply = raw_exchange (host, port,
                                  client_hello (version,
                                                [MODERN_DHE_CIPHER]))
            if has_server_hello (reply) or not has_alert (reply):
                return -1

        # Cipher suites from the old default list must be refused.
        reply = raw_exchange (host, port,
                              client_hello (TLS12, LEGACY_CIPHERS))
        if has_server_hello (reply) or not has_alert (reply):
            return -1

        # SSLv2 uses its own record format; the server must not answer with
        # a TLS ServerHello and should either alert or close the connection.
        body = (b"\x01\x00\x02"         # client hello, SSLv2
                + b"\x00\x03"           # cipher-spec length
                + b"\x00\x00"           # session-id length
                + b"\x00\x10"           # challenge length
                + b"\x00\x00\x2f"       # one cipher spec
                + os.urandom (16))
        sslv2 = bytes ([0x80 | (len (body) >> 8), len (body) & 0xff]) + body
        reply = raw_exchange (host, port, sslv2)
        if has_server_hello (reply):
            return -1
        if reply and not has_alert (reply):
            return -1

        if not self._alive (host, port):
            return -1

        return 0
