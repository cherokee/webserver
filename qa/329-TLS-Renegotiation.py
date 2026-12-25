from base import *

from conf import OPENSSL_BIN
from tls_helpers import connect, s_client
import os


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS client-initiated renegotiation rejected"
        self.proxy_suitable = False

    def Precondition (self):
        return (self.is_ssl and bool (OPENSSL_BIN)
                and os.path.exists (OPENSSL_BIN))

    def Run (self, host, port):
        # s_client's interactive `R` command requests a TLS 1.2
        # renegotiation.  The server disables renegotiation, so the client
        # must receive the corresponding alert instead of a second
        # handshake.
        rc, out = s_client (host, port, args=["-tls1_2"], input=b"R\n")
        if rc is None:
            return -1

        text = out.lower ()
        if "no renegotiation" not in text:
            return -1

        # The worker must remain able to serve fresh TLS connections.
        try:
            sock = connect (host, port)
            sock.close ()
        except Exception:
            return -1

        return 0
