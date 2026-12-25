from base import *

from tls_helpers import LocalServer, client_context, http_get
import socket
import ssl


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS session resumption: session IDs and tickets"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _connect (self, port, ctx, session=None):
        raw = socket.create_connection (("127.0.0.1", port), 4)
        raw.settimeout (4)
        try:
            if session is not None:
                return ctx.wrap_socket (raw, session=session)
            return ctx.wrap_socket (raw)
        except Exception:
            raw.close ()
            raise

    def _resumed (self, port, version):
        """True when a second connection with the first session is resumed.

        Reading the response matters for TLS 1.3: the server sends its
        session ticket after the handshake, so the client only holds a
        resumable session once it has read that far.
        """
        ctx = client_context (min_version=version, max_version=version)

        sock = self._connect (port, ctx)
        try:
            http_get (sock, "localhost", "/index.html")
            session = sock.session
        finally:
            sock.close ()

        sock = self._connect (port, ctx, session)
        try:
            return sock.session_reused
        finally:
            sock.close ()

    def Run (self, host, port):
        with LocalServer () as srv:
            if not srv.wait_tls ():
                return -1

            # TLS 1.2 resumes through the server-side session cache.
            if not self._resumed (srv.port, ssl.TLSVersion.TLSv1_2):
                return -1

            # TLS 1.3 resumes through stateless session tickets.
            if getattr (ssl, "HAS_TLSv1_3", False):
                if not self._resumed (srv.port, ssl.TLSVersion.TLSv1_3):
                    return -1
        return 0
