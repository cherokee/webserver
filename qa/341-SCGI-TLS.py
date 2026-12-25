from base import *

from conf import (SSL_CA_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE)
from tls_helpers import LocalServer, connect, http_get
from tls_backend import TLSBackend
import os


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "SCGI backend over verified upstream TLS"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def Run (self, host, port):
        ca = os.path.abspath (SSL_CA_FILE)

        backend = TLSBackend (SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE,
                              protocol="scgi", body=b"SCGI-TLS-OK")
        bport = backend.start ()
        try:
            server = ("source!1!type = host\n"
                      "source!1!host = 127.0.0.1:%d\n"
                      "source!1!tls = 1\n"
                      "source!1!tls_ca_file = %s\n" % (bport, ca))
            vserver = ("vserver!1!rule!2!match = default\n"
                       "vserver!1!rule!2!handler = scgi\n"
                       "vserver!1!rule!2!handler!balancer = round_robin\n"
                       "vserver!1!rule!2!handler!balancer!source!1 = 1\n")

            with LocalServer (extra_server=server, extra_vserver=vserver) as srv:
                if not srv.wait_tls ():
                    return -1
                sock = connect ("127.0.0.1", srv.port, sni="localhost", timeout=5)
                try:
                    reply = http_get (sock, "localhost", "/scgi")
                finally:
                    sock.close ()

            if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            if b"SCGI-TLS-OK" not in reply:
                return -1
            if not backend.requests:
                return -1
        finally:
            backend.stop ()

        return 0
