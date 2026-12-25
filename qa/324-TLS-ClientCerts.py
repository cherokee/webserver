from base import *

from conf import (SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CA_FILE, SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)
from tls_helpers import connect, http_get
import ssl

CONF = """
vserver!3242!nick = test3242
vserver!3242!document_root = %(droot)s
vserver!3242!match = wildcard
vserver!3242!match!domain!1 = require.local
vserver!3242!ssl_certificate_file = %(cert)s
vserver!3242!ssl_certificate_key_file = %(key)s
vserver!3242!ssl_client_certs = require
vserver!3242!ssl_ca_list_file = %(ca)s
vserver!3242!ssl_verify_depth = 5
vserver!3242!rule!3242!match = default
vserver!3242!rule!3242!handler = common

vserver!3243!nick = test3243
vserver!3243!document_root = %(droot)s
vserver!3243!match = wildcard
vserver!3243!match!domain!1 = accept.local
vserver!3243!ssl_certificate_file = %(cert)s
vserver!3243!ssl_certificate_key_file = %(key)s
vserver!3243!ssl_client_certs = accept
vserver!3243!ssl_ca_list_file = %(ca)s
vserver!3243!rule!3243!match = default
vserver!3243!rule!3243!handler = common

vserver!3244!nick = test3244
vserver!3244!document_root = %(droot)s
vserver!3244!match = wildcard
vserver!3244!match!domain!1 = tolerate.local
vserver!3244!ssl_certificate_file = %(cert)s
vserver!3244!ssl_certificate_key_file = %(key)s
vserver!3244!ssl_client_certs = tolerate
vserver!3244!ssl_ca_list_file = %(ca)s
vserver!3244!rule!3244!match = default
vserver!3244!rule!3244!handler = common

vserver!3245!nick = test3245
vserver!3245!document_root = %(droot)s
vserver!3245!match = wildcard
vserver!3245!match!domain!1 = tolerate-noca.local
vserver!3245!ssl_certificate_file = %(cert)s
vserver!3245!ssl_certificate_key_file = %(key)s
vserver!3245!ssl_client_certs = tolerate
vserver!3245!rule!3245!match = default
vserver!3245!rule!3245!handler = common
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS client certificate modes"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        droot = self.Mkdir (www, "tls324")
        self.WriteFile (droot, "index.html", 0o644, "MTLS-324")

        self.conf = CONF % {
            "droot": droot,
            "cert":  SSL_CERT_FILE,
            "key":   SSL_CERT_KEY_FILE,
            "ca":    SSL_CA_FILE,
        }

    def _works (self, host, port, sni, cert=None):
        try:
            s = connect (host, port, sni=sni, cert=cert,
                         max_version=ssl.TLSVersion.TLSv1_2)
            try:
                reply = http_get (s, sni, "/index.html")
                return b"MTLS-324" in reply
            finally:
                s.close ()
        except Exception:
            return False

    def Run (self, host, port):
        valid   = (SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)
        invalid = (SSL_CERT_FILE, SSL_CERT_KEY_FILE)

        # require: no certificate or an untrusted one fails, a valid one works.
        if self._works (host, port, "require.local"):
            return -1
        if self._works (host, port, "require.local", invalid):
            return -1
        if not self._works (host, port, "require.local", valid):
            return -1

        # accept: the certificate is optional, but validated when present.
        if not self._works (host, port, "accept.local"):
            return -1
        if self._works (host, port, "accept.local", invalid):
            return -1
        if not self._works (host, port, "accept.local", valid):
            return -1

        # tolerate: requests a certificate but accepts any result.
        if not self._works (host, port, "tolerate.local"):
            return -1
        if not self._works (host, port, "tolerate.local", invalid):
            return -1

        # tolerate does not require a CA list to be configured.
        if not self._works (host, port, "tolerate-noca.local"):
            return -1

        return 0
