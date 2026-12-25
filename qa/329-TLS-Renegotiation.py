from base import *

from conf import OPENSSL_BIN
from tls_helpers import connect
import os
import subprocess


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
        cmd = [OPENSSL_BIN, "s_client",
               "-connect", "%s:%d" % (host, port),
               "-tls1_2"]

        proc = subprocess.Popen (cmd,
                                 stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        try:
            out, _ = proc.communicate (input=b"R\n", timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill ()
            proc.communicate ()
            return -1

        text = out.decode ("utf-8", "replace").lower ()
        if "no renegotiation" not in text:
            return -1

        # The worker must remain able to serve fresh TLS connections.
        try:
            sock = connect (host, port)
            sock.close ()
        except Exception:
            return -1

        return 0
