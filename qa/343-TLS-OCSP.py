from base import *

from ocsp_helpers import OCSPFixture, has_staple, staple_output
from tls_helpers import LocalServer, connect, free_port, http_get


def ocsp_conf (fixture, responder=None):
    conf = ("vserver!1!ssl_certificate_file = %s\n"
            "vserver!1!ssl_certificate_key_file = %s\n"
            "vserver!1!ssl_ocsp_stapling = 1\n"
            % (fixture.cert_file, fixture.key_file))
    if responder is not None:
        conf += "vserver!1!ssl_ocsp_responder = %s\n" % responder
    return conf


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS OCSP stapling"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _get (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost")
        try:
            return http_get (sock, "localhost")
        finally:
            sock.close ()

    def Run (self, host, port):
        # 1. The responder URI comes from the certificate AIA extension.
        fixture = OCSPFixture ()
        try:
            fixture.start_responder ()
            with LocalServer (extra_vserver=ocsp_conf (fixture)) as srv:
                if not srv.wait_tls ():
                    return -1
                if not has_staple (staple_output (srv.port)):
                    return -1
                # The virtual server still answers normal requests.
                if not self._get (srv.port).startswith (b"HTTP/"):
                    return -1
        finally:
            fixture.close ()

        # 2. ssl_ocsp_responder overrides a certificate AIA URI that
        # points at a dead port.
        dead    = free_port ()
        fixture = OCSPFixture (aia_port=dead)
        try:
            fixture.start_responder ()
            responder = "http://127.0.0.1:%d/ocsp" % fixture.port
            with LocalServer (extra_vserver=ocsp_conf (fixture, responder)) as srv:
                if not srv.wait_tls ():
                    return -1
                if not has_staple (staple_output (srv.port)):
                    return -1
        finally:
            fixture.close ()

        # 3. Under SNI, each virtual server staples the response for its
        # own certificate.
        one = OCSPFixture (ca_cn="QA-OCSP-CA-ONE")
        two = OCSPFixture (ca_cn="QA-OCSP-CA-TWO")
        try:
            one.start_responder ()
            two.start_responder ()

            extra = ("vserver!2!nick = second.test\n"
                     "vserver!2!document_root = %s\n"
                     "vserver!2!ssl_certificate_file = %s\n"
                     "vserver!2!ssl_certificate_key_file = %s\n"
                     "vserver!2!ssl_ocsp_stapling = 1\n"
                     "vserver!2!rule!2!match = default\n"
                     "vserver!2!rule!2!handler = common\n"
                     % (two.dir, two.cert_file, two.key_file))
            extra += ocsp_conf (one)

            with LocalServer (extra_vserver=extra) as srv:
                if not srv.wait_tls ():
                    return -1

                out = staple_output (srv.port, servername="second.test")
                if not has_staple (out) or "QA-OCSP-CA-TWO" not in out:
                    return -1

                out = staple_output (srv.port)
                if not has_staple (out) or "QA-OCSP-CA-ONE" not in out:
                    return -1
        finally:
            one.close ()
            two.close ()

        return 0
