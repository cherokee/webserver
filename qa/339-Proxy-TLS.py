from base import *

from conf import (SSL_CA_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE)
from tls_helpers import LocalServer, connect, http_get
from tls_backend import TLSBackend
import os


def proxy_conf (backend_port, ca_file, host="127.0.0.1", extra_source=""):
    server = ("source!1!type = host\n"
              "source!1!host = %s:%d\n"
              "source!1!tls = 1\n"
              "source!1!tls_ca_file = %s\n%s"
              % (host, backend_port, ca_file, extra_source))
    vserver = ("vserver!1!rule!2!match = default\n"
               "vserver!1!rule!2!handler = proxy\n"
               "vserver!1!rule!2!handler!balancer = round_robin\n"
               "vserver!1!rule!2!handler!balancer!source!1 = 1\n")
    return server, vserver


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Reverse proxy over verified upstream TLS"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _fetch (self, srv_port, path="/hello"):
        sock = connect ("127.0.0.1", srv_port, sni="localhost", timeout=5)
        try:
            return http_get (sock, "localhost", path)
        finally:
            sock.close ()

    def Run (self, host, port):
        chain = (SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE)
        ca    = os.path.abspath (SSL_CA_FILE)

        # An IP literal source: verified through the IP SAN, no SNI sent,
        # and the second request resumes the cached TLS session.
        backend = TLSBackend (chain[0], chain[1])
        bport   = backend.start ()
        try:
            server, vserver = proxy_conf (bport, ca)
            with LocalServer (extra_server=server, extra_vserver=vserver) as srv:
                if not srv.wait_tls ():
                    return -1
                for _ in range (2):
                    reply = self._fetch (srv.port)
                    if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                        return -1
                    if b"BACKEND-OK" not in reply:
                        return -1

                lines = (backend.requests[0].split ("\r\n")
                         if backend.requests else [])
                if "X-Forwarded-Proto: https" not in lines:
                    return -1
                if "X-Forwarded-SSL: on" not in lines:
                    return -1
                # No SNI for an IP literal, HTTP/1.1 through ALPN and
                # the session was resumed.
                if backend.sni != [None, None]:
                    return -1
                if backend.alpn != ["http/1.1", "http/1.1"]:
                    return -1
                if backend.resumed != [False, True]:
                    return -1
        finally:
            backend.stop ()

        # A DNS name source: SNI carries the name and the SAN matches it.
        backend = TLSBackend (chain[0], chain[1])
        bport   = backend.start ()
        try:
            server, vserver = proxy_conf (bport, ca, host="localhost")
            with LocalServer (extra_server=server, extra_vserver=vserver) as srv:
                if not srv.wait_tls ():
                    return -1
                reply = self._fetch (srv.port)
                if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                    return -1
                if backend.sni != ["localhost"]:
                    return -1
                if backend.alpn != ["http/1.1"]:
                    return -1
        finally:
            backend.stop ()

        return 0
