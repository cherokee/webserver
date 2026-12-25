from base import *

from conf import (SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CA_FILE, SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)
import socket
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

    def _connect (self, host, port, sni, cert=None):
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2

        if cert is not None:
            ctx.load_cert_chain (cert[0], cert[1])

        raw = socket.create_connection ((host, port), 5)
        raw.settimeout (5)
        try:
            return ctx.wrap_socket (raw, server_hostname=sni)
        except Exception:
            raw.close ()
            raise

    def _request (self, sock, host):
        sock.sendall (("GET /index.html HTTP/1.1\r\nHost: %s\r\n"
                       "Connection: close\r\n\r\n" % host).encode ())
        data = b""
        while True:
            chunk = sock.recv (4096)
            if not chunk:
                break
            data += chunk
        return data

    def _works (self, host, port, sni, cert=None):
        try:
            s = self._connect (host, port, sni, cert)
            try:
                reply = self._request (s, sni)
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
