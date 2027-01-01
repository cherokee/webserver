from base import *

from conf import SSL_CERT_FILE, SSL_CERT2_FILE, SSL_CERT2_KEY_FILE
from tls_helpers import connect, http_get, peer_cert_der, pem_to_der
import ssl

CONF = """
vserver!3230!nick = test3230
vserver!3230!document_root = %(droot)s
vserver!3230!match = wildcard
vserver!3230!match!domain!1 = second.local
vserver!3230!ssl_certificate_file = %(cert2)s
vserver!3230!ssl_certificate_key_file = %(key2)s
vserver!3230!ssl_ciphers = ECDHE-RSA-AES256-GCM-SHA384
vserver!3230!rule!3230!match = default
vserver!3230!rule!3230!handler = common
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS SNI certificate and cipher selection"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        droot = self.Mkdir (www, "tls323_second")
        self.WriteFile (droot, "index.html", 0o644, "SNI-SECOND-323")
        self.WriteFile (www, "sni323.txt", 0o644, "SNI-DEFAULT-323")

        self.conf = CONF % {
            "droot": droot,
            "cert2": SSL_CERT2_FILE,
            "key2":  SSL_CERT2_KEY_FILE,
        }

    def Run (self, host, port):
        der_default = pem_to_der (SSL_CERT_FILE)
        der_second  = pem_to_der (SSL_CERT2_FILE)

        try:
            # SNI selects the second virtual server's certificate and cipher list.
            s = connect (host, port, sni="second.local",
                         max_version=ssl.TLSVersion.TLSv1_2)
            try:
                if peer_cert_der (s) != der_second:
                    return -1
                if s.cipher()[0] != "ECDHE-RSA-AES256-GCM-SHA384":
                    return -1
                reply = http_get (s, "second.local", "/index.html")
                if b"SNI-SECOND-323" not in reply:
                    return -1
            finally:
                s.close ()

            # SNI host names are case-insensitive.
            s = connect (host, port, sni="SECOND.LOCAL",
                         max_version=ssl.TLSVersion.TLSv1_2)
            try:
                if peer_cert_der (s) != der_second:
                    return -1
                if s.cipher()[0] != "ECDHE-RSA-AES256-GCM-SHA384":
                    return -1
                reply = http_get (s, "second.local", "/index.html")
                if b"SNI-SECOND-323" not in reply:
                    return -1
            finally:
                s.close ()

            # The default virtual server keeps its own certificate and cipher.
            s = connect (host, port, sni="default.local",
                         max_version=ssl.TLSVersion.TLSv1_2)
            try:
                if peer_cert_der (s) != der_default:
                    return -1
                if s.cipher()[0] != "ECDHE-RSA-AES128-GCM-SHA256":
                    return -1
                reply = http_get (s, "default.local", "/sni323.txt")
                if b"SNI-DEFAULT-323" not in reply:
                    return -1
            finally:
                s.close ()

            # Without SNI the default certificate is used.
            s = connect (host, port)
            try:
                if peer_cert_der (s) != der_default:
                    return -1
                reply = http_get (s, "default.local", "/sni323.txt")
                if b"SNI-DEFAULT-323" not in reply:
                    return -1
            finally:
                s.close ()

            # Unknown SNI names fall back to the default certificate.
            s = connect (host, port, sni="unknown.invalid")
            try:
                if peer_cert_der (s) != der_default:
                    return -1
            finally:
                s.close ()
        except Exception:
            return -1

        return 0
