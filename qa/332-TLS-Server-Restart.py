from base import *

from conf import (SSL_CERT_FILE, SSL_CERT2_FILE, SSL_CERT2_KEY_FILE)
from tls_helpers import LocalServer, connect, pem_to_der


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS worker restart, configuration reload and log capture"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _served_cert (self, port):
        sock = connect ("127.0.0.1", port, timeout=4)
        try:
            return sock.getpeercert (True)
        finally:
            sock.close ()

    def Run (self, host, port):
        with LocalServer () as srv:
            if not srv.wait_tls ():
                return -1
            if self._served_cert (srv.port) != pem_to_der (SSL_CERT_FILE):
                return -1

            # Switching the certificate and restarting must reuse the port
            # and serve the new certificate.
            first_port = srv.port
            srv.extra_vserver = ("vserver!1!ssl_certificate_file = %s\n"
                                 "vserver!1!ssl_certificate_key_file = %s\n"
                                 % (SSL_CERT2_FILE, SSL_CERT2_KEY_FILE))
            srv.write_config ()
            srv.restart ()
            if srv.port != first_port:
                return -1
            if not srv.wait_tls ():
                return -1
            if self._served_cert (srv.port) != pem_to_der (SSL_CERT2_FILE):
                return -1

            # The worker log spans the whole lifetime of the helper.
            if not srv.output ():
                return -1

            # A standalone worker exits on its graceful restart signal.
            if not srv.graceful_stop ():
                return -1
            if not srv.output ():
                return -1
        return 0
