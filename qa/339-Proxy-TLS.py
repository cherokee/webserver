from base import *

from conf import (SSL_CA_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE, TLS_LIBRESSL)
from tls_helpers import LocalServer, connect, http_get, tls13_supported
from tls_backend import TLSBackend
import os
import ssl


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

    def _tls13_tickets (self):
        """Report TLS 1.3 session-ticket support.

        Returns True when the server sends a TLS 1.3 session ticket,
        False when it supports TLS 1.3 but sends none, and None when TLS
        1.3 is unavailable on the client or server.  LibreSSL accepts and
        serves TLS 1.3 but does not send tickets, so the upstream client
        cannot resume a TLS 1.3 session there.
        """
        if not getattr (ssl, "HAS_TLSv1_3", False):
            return None
        with LocalServer () as srv:
            if not srv.wait_tls ():
                return None
            if not tls13_supported (srv.port):
                return None
            sock = connect ("127.0.0.1", srv.port, sni="localhost",
                            timeout=5,
                            min_version=ssl.TLSVersion.TLSv1_3,
                            max_version=ssl.TLSVersion.TLSv1_3)
            try:
                http_get (sock, "localhost", "/index.html")
                session = sock.session
                return bool (session is not None and
                             getattr (session, "has_ticket", True))
            finally:
                sock.close ()

    def Run (self, host, port):
        chain = (SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE)
        ca    = os.path.abspath (SSL_CA_FILE)
        # Force upstream TLS 1.2 when TLS 1.3 tickets are unavailable so
        # the resumption path is still exercised.  Missing tickets on a
        # non-LibreSSL TLS 1.3 server are a regression, not a capability.
        tickets = self._tls13_tickets ()
        if (tickets is False) and (not TLS_LIBRESSL):
            return -1
        proto = "" if tickets else \
                "server!tls!protocol!TLSv1_3 = 0\n"

        # An IP literal source: verified through the IP SAN, no SNI sent,
        # and the second request resumes the cached TLS session.
        backend = TLSBackend (chain[0], chain[1])
        bport   = backend.start ()
        try:
            server, vserver = proxy_conf (bport, ca)
            server = proto + server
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
