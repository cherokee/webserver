from base import *

from conf import TLS_LIBRESSL
from tls_helpers import (LocalServer, client_context, http_get, s_client,
                         ticket_key_length, tls13_supported)
import os
import shutil
import socket
import ssl
import stat
import tempfile


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS ticket keys across worker restarts"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _versions (self, server_tls13):
        versions = [ssl.TLSVersion.TLSv1_2]
        if getattr (ssl, "HAS_TLSv1_3", False) and server_tls13:
            versions.append (ssl.TLSVersion.TLSv1_3)
        return versions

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

    def _session (self, port, version):
        """Return (context, session) for a completed request.

        Reading the response matters for TLS 1.3, where the session
        ticket arrives after the handshake.
        """
        ctx  = client_context (min_version=version, max_version=version)
        sock = self._connect (port, ctx)
        try:
            http_get (sock, "localhost", "/index.html")
            return ctx, sock.session
        finally:
            sock.close ()

    def _resumed (self, port, ctx, session):
        sock = self._connect (port, ctx, session)
        try:
            return sock.session_reused
        finally:
            sock.close ()

    def _has_ticket (self, session):
        return (session is not None and
                getattr (session, "has_ticket", True))

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_tickets_")
        try:
            key_len = ticket_key_length (workdir)

            # 1. A shared ticket key lets TLS 1.2 and TLS 1.3 sessions
            # resume in the restarted worker.
            key_file = os.path.join (workdir, "ticket.key")
            with open (key_file, "wb") as f:
                f.write (os.urandom (key_len))
            os.chmod (key_file, 0o600)

            conf = "server!tls!ticket_key_file = %s\n" % key_file
            tls13_tickets = False
            with LocalServer (extra_server=conf) as srv:
                if not srv.wait_tls ():
                    return -1

                server_tls13 = tls13_supported (srv.port)
                for version in self._versions (server_tls13):
                    ctx, session = self._session (srv.port, version)
                    if version == ssl.TLSVersion.TLSv1_3:
                        # LibreSSL serves TLS 1.3 but sends no tickets;
                        # any other library must issue them.
                        tls13_tickets = self._has_ticket (session)
                        if not tls13_tickets:
                            if not TLS_LIBRESSL:
                                return -1
                            continue
                    srv.restart ()
                    if not srv.wait_ready ():
                        return -1
                    if not self._resumed (srv.port, ctx, session):
                        return -1

                ticket_version = (ssl.TLSVersion.TLSv1_3 if tls13_tickets
                                  else ssl.TLSVersion.TLSv1_2)

                # 2. Replacing the key file rotates the keys: a session
                # from the old key no longer resumes.
                ctx, session = self._session (srv.port, ticket_version)
                with open (key_file, "wb") as f:
                    f.write (os.urandom (key_len))
                srv.restart ()
                if not srv.wait_ready ():
                    return -1
                if self._resumed (srv.port, ctx, session):
                    return -1

            # 3. Without a configured key file resumption stays per worker.
            with LocalServer () as srv:
                if not srv.wait_tls ():
                    return -1
                ctx, session = self._session (srv.port, ticket_version)
                srv.restart ()
                if not srv.wait_ready ():
                    return -1
                if self._resumed (srv.port, ctx, session):
                    return -1

            # 4. ticket_key_generate creates the missing file (0600, the
            # library's key length) and never overwrites it afterwards.
            gen_file = os.path.join (workdir, "generated.key")
            conf = ("server!tls!ticket_key_file = %s\n"
                    "server!tls!ticket_key_generate = 1\n" % gen_file)
            with LocalServer (extra_server=conf) as srv:
                if not srv.wait_tls ():
                    return -1
                if not os.path.isfile (gen_file):
                    return -1
                st = os.stat (gen_file)
                if stat.S_IMODE (st.st_mode) != 0o600:
                    return -1
                with open (gen_file, "rb") as f:
                    first = f.read ()
                if len (first) != key_len:
                    return -1

                ctx, session = self._session (srv.port, ticket_version)
                srv.restart ()
                if not srv.wait_ready ():
                    return -1
                with open (gen_file, "rb") as f:
                    if f.read () != first:
                        return -1
                if not self._resumed (srv.port, ctx, session):
                    return -1

            # 5. Loose permissions are reported and the key still works.
            loose_file = os.path.join (workdir, "loose.key")
            with open (loose_file, "wb") as f:
                f.write (os.urandom (key_len))
            os.chmod (loose_file, 0o644)
            conf = "server!tls!ticket_key_file = %s\n" % loose_file
            with LocalServer (extra_server=conf) as srv:
                if not srv.wait_tls ():
                    return -1
                if "accessible by group or others" not in " ".join (srv.output ().split ()):
                    return -1
                ctx, session = self._session (srv.port, ssl.TLSVersion.TLSv1_2)
                srv.restart ()
                if not srv.wait_ready ():
                    return -1
                if not self._resumed (srv.port, ctx, session):
                    return -1

            # 6. session_timeout sets the ticket lifetime hint.
            with LocalServer (extra_server="server!tls!session_timeout = 120\n") as srv:
                if not srv.wait_tls ():
                    return -1
                rc, out = s_client ("127.0.0.1", srv.port,
                                    args=["-tls1_2", "-servername", "localhost"],
                                    input=b"")
                if "TLS session ticket lifetime hint: 120 (seconds)" not in out:
                    return -1
        finally:
            shutil.rmtree (workdir, ignore_errors=True)

        return 0
