from base import *

from conf import SSL_CERT_FILE, SSL_CERT_KEY_FILE
from tls_helpers import LocalServer, connect, http_get
import os
import socket

BINDS = [(True, "127.0.0.1"), (False, "127.0.0.1")]

# The default vserver requires HTTPS on its default rule.  The second
# vserver serves /app from its own document root: rule matching strips
# that prefix from the request, so the redirect must still send the
# client to the original URL.
VSERVER = """
vserver!1!rule!1!only_secure = 1

vserver!2!nick = app
vserver!2!document_root = %(droot)s
vserver!2!match = wildcard
vserver!2!match!domain!1 = app.test
vserver!2!ssl_certificate_file = %(cert)s
vserver!2!ssl_certificate_key_file = %(key)s
vserver!2!rule!1!match = directory
vserver!2!rule!1!match!directory = /app
vserver!2!rule!1!document_root = %(droot)s
vserver!2!rule!1!handler = common
vserver!2!rule!1!only_secure = 1
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Only-secure rules redirect to HTTPS"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        droot = self.Mkdir (www, "onlysecure334_app")
        self.WriteFile (droot, "index.html", 0o644, "ONLY-SECURE-334")
        self.droot = os.path.abspath (droot)

    def _plain (self, port, request):
        sock = socket.create_connection (("127.0.0.1", port), 4)
        sock.settimeout (4)
        try:
            sock.sendall (request)
            data = b""
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                data += chunk
        finally:
            sock.close ()
        return data

    def _tls_get (self, port, host_header, path):
        sock = connect ("127.0.0.1", port, sni=host_header, timeout=4)
        try:
            return http_get (sock, host_header, path)
        finally:
            sock.close ()

    def Run (self, host, port):
        vserver = VSERVER % {
            "droot": self.droot,
            "cert":  SSL_CERT_FILE,
            "key":   SSL_CERT_KEY_FILE,
        }

        with LocalServer (extra_vserver=vserver, binds=BINDS) as srv:
            if not srv.wait_tls ():
                return -1
            tls_port, plain = srv.ports

            # A plain request is redirected, without the old Upgrade header.
            reply = self._plain (plain, b"GET /private?q=1 HTTP/1.0\r\n"
                                        b"Host: example.test\r\n\r\n")
            head = reply.split (b"\r\n\r\n", 1)[0]
            if not head.startswith (b"HTTP/1.") or b" 308 " not in head:
                return -1
            if (b"Location: https://example.test:%d/private?q=1"
                    % tls_port) not in head:
                return -1
            if b"Upgrade:" in head:
                return -1

            # The redirect keeps the original URL even when the matching
            # rule serves a custom document root and trims the prefix.
            reply = self._plain (plain, b"GET /app/index.html?x=1 HTTP/1.0\r\n"
                                        b"Host: app.test\r\n\r\n")
            head = reply.split (b"\r\n\r\n", 1)[0]
            if b" 308 " not in head:
                return -1
            if (b"Location: https://app.test:%d/app/index.html?x=1"
                    % tls_port) not in head:
                return -1

            # The same requests over TLS are served.
            secure = self._tls_get (tls_port, "app.test", "/app/index.html")
            if b" 200 " not in secure.split (b"\r\n", 1)[0]:
                return -1
            if b"ONLY-SECURE-334" not in secure:
                return -1

            secure = self._tls_get (tls_port, "example.test", "/index.html")
            if b" 200 " not in secure.split (b"\r\n", 1)[0]:
                return -1
            if b"LOCAL-TLS" not in secure:
                return -1
        return 0
