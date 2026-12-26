from base import *

from conf import (SSL_CA_FILE, SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CERT2_FILE, SSL_CERT2_KEY_FILE, SSL_CLIENT_CERT_FILE,
                  SSL_CLIENT_KEY_FILE)
from tls_helpers import LocalSupervisor, connect, pem_to_der, request_outcome
import os
import wrappers


def _read_response (sock):
    """Read one HTTP response with a Content-Length body."""
    sock.settimeout (wrappers.scale_timeout (4))
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv (4096)
        if not chunk:
            return None
        data += chunk
    head, body = data.split (b"\r\n\r\n", 1)
    length = 0
    for line in head.split (b"\r\n")[1:]:
        if line.lower ().startswith (b"content-length:"):
            length = int (line.split (b":", 1)[1].strip ())
    while len (body) < length:
        chunk = sock.recv (4096)
        if not chunk:
            return None
        body += chunk
    return body[:length]


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS certificate and CA reload on graceful restart"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _vserver (self, cert, key, extra=""):
        return ("vserver!1!ssl_certificate_file = %s\n"
                "vserver!1!ssl_certificate_key_file = %s\n%s"
                % (os.path.abspath (cert), os.path.abspath (key), extra))

    def _keepalive_get (self, sock):
        sock.sendall (b"GET /index.html HTTP/1.1\r\n"
                      b"Host: localhost\r\n"
                      b"Connection: keep-alive\r\n\r\n")
        body = _read_response (sock)
        return (body is not None) and (b"LOCAL-TLS" in body)

    def Run (self, host, port):
        client_cert = (os.path.abspath (SSL_CLIENT_CERT_FILE),
                       os.path.abspath (SSL_CLIENT_KEY_FILE))

        with LocalSupervisor (
                extra_vserver=self._vserver (SSL_CERT_FILE,
                                             SSL_CERT_KEY_FILE)) as srv:
            if not srv.wait_tls ():
                return -1

            # An established keep-alive connection to the old worker.
            old = connect ("127.0.0.1", srv.port, sni="localhost", timeout=4)
            try:
                if old.getpeercert (True) != pem_to_der (SSL_CERT_FILE):
                    return -1
                if not self._keepalive_get (old):
                    return -1

                # Rotate the certificate and reload gracefully.
                srv.extra_vserver = self._vserver (SSL_CERT2_FILE,
                                                   SSL_CERT2_KEY_FILE)
                srv.write_config ()
                srv.reload ()

                def serves_new (port):
                    sock = connect ("127.0.0.1", port, sni="localhost",
                                    timeout=1)
                    try:
                        return (sock.getpeercert (True) ==
                                pem_to_der (SSL_CERT2_FILE))
                    finally:
                        sock.close ()

                if not srv.wait_for (serves_new, timeout=12):
                    return -1

                # The drained connection keeps its original certificate
                # and still completes requests on the old worker.
                if old.getpeercert (True) != pem_to_der (SSL_CERT_FILE):
                    return -1
                if not self._keepalive_get (old):
                    return -1
            finally:
                old.close ()

            # Rotate the client-certificate policy and CA list too.
            srv.extra_vserver = self._vserver (
                SSL_CERT2_FILE, SSL_CERT2_KEY_FILE,
                "vserver!1!ssl_client_certs = require\n"
                "vserver!1!ssl_ca_list_file = %s\n"
                % os.path.abspath (SSL_CA_FILE))
            srv.write_config ()
            srv.reload ()

            def requires_client_cert (port):
                return request_outcome ("127.0.0.1", port, "/index.html",
                                        sni="localhost") is not None

            if not srv.wait_for (requires_client_cert, timeout=12):
                return -1

            if request_outcome ("127.0.0.1", srv.port, "/index.html",
                                sni="localhost", cert=client_cert) is not None:
                return -1

        return 0
