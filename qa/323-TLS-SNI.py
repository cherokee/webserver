from base import *

from conf import SSL_CERT_FILE, SSL_CERT2_FILE, SSL_CERT2_KEY_FILE
import socket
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

    def _pem_der (self, path):
        with open (path, "r") as f:
            return ssl.PEM_cert_to_DER_cert (f.read())

    def _connect (self, host, port, sni, max_version=None):
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE
        if max_version is not None:
            ctx.maximum_version = max_version

        raw = socket.create_connection ((host, port), 5)
        raw.settimeout (5)
        try:
            return ctx.wrap_socket (raw, server_hostname=sni)
        except Exception:
            raw.close()
            raise

    def _request (self, sock, host, path):
        sock.sendall (("GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n"
                       % (path, host)).encode ())
        data = b""
        while True:
            chunk = sock.recv (4096)
            if not chunk:
                break
            data += chunk
        return data

    def Run (self, host, port):
        der_default = self._pem_der (SSL_CERT_FILE)
        der_second  = self._pem_der (SSL_CERT2_FILE)

        try:
            # SNI selects the second virtual server's certificate and cipher list.
            s = self._connect (host, port, "second.local",
                               max_version=ssl.TLSVersion.TLSv1_2)
            try:
                if s.getpeercert (True) != der_second:
                    return -1
                if s.cipher()[0] != "ECDHE-RSA-AES256-GCM-SHA384":
                    return -1
                reply = self._request (s, "second.local", "/index.html")
                if b"SNI-SECOND-323" not in reply:
                    return -1
            finally:
                s.close ()

            # The default virtual server keeps its own certificate and cipher.
            s = self._connect (host, port, "default.local",
                               max_version=ssl.TLSVersion.TLSv1_2)
            try:
                if s.getpeercert (True) != der_default:
                    return -1
                if s.cipher()[0] != "ECDHE-RSA-AES128-GCM-SHA256":
                    return -1
                reply = self._request (s, "default.local", "/sni323.txt")
                if b"SNI-DEFAULT-323" not in reply:
                    return -1
            finally:
                s.close ()

            # Without SNI the default certificate is used.
            s = self._connect (host, port, None)
            try:
                if s.getpeercert (True) != der_default:
                    return -1
                reply = self._request (s, "default.local", "/sni323.txt")
                if b"SNI-DEFAULT-323" not in reply:
                    return -1
            finally:
                s.close ()

            # Unknown SNI names fall back to the default certificate.
            s = self._connect (host, port, "unknown.invalid")
            try:
                if s.getpeercert (True) != der_default:
                    return -1
            finally:
                s.close ()
        except Exception:
            return -1

        return 0
