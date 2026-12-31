from base import *

from conf import SSL_CA_FILE, SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE
from tls_helpers import LocalServer, client_context, connect, http_get
import os
import wrappers
import socket
import ssl
import time

TEMPLATE = ("${tls_protocol}|${tls_cipher}|${tls_sni}|${tls_session_reused}|"
            "${tls_client_verify}|${tls_client_dn}|${transport}|${tls_group}")

CLIENT_CERT = (SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS log tokens: protocol, cipher, group, SNI, resumption and client certificate"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _logger (self, log):
        return ("vserver!1!logger = custom\n"
                "vserver!1!logger!access!type = file\n"
                "vserver!1!logger!access!filename = %s\n"
                "vserver!1!logger!access_template = %s\n"
                "vserver!1!ssl_client_certs = tolerate\n"
                "vserver!1!ssl_ca_list_file = %s\n"
                % (log, TEMPLATE, SSL_CA_FILE))

    def _read_lines (self, log, count, timeout=6.0):
        deadline = time.time () + wrappers.scale_timeout (timeout)
        while time.time () < deadline:
            if os.path.exists (log):
                lines = [l for l in open (log).read().splitlines () if l]
                if len (lines) >= count:
                    return lines
            time.sleep (0.1)
        return []

    def _session_connect (self, ctx, port, session=None):
        timeout = wrappers.scale_timeout (4)
        raw = socket.create_connection (("127.0.0.1", port), timeout)
        raw.settimeout (timeout)
        try:
            if session is not None:
                return ctx.wrap_socket (raw, server_hostname="localhost", session=session)
            return ctx.wrap_socket (raw, server_hostname="localhost")
        except Exception:
            raw.close ()
            raise

    def Run (self, host, port):
        log = os.path.join (self.tmp, "tls336_access.log")
        if os.path.exists (log):
            os.unlink (log)

        with LocalServer (extra_vserver=self._logger (log),
                          extra_server="server!log_flush_lapse = 1",
                          binds=[(False, "127.0.0.1"),
                                 (True, "127.0.0.1")]) as srv:
            # Wait until the TLS listener (the second bind) completes a
            # handshake; wait_tls() probes port, which is the plain one.
            def _tls_ready (port):
                sock = connect ("127.0.0.1", srv.ports[1], sni="localhost",
                                timeout=2)
                sock.close ()
                return True
            if not srv.try_check (_tls_ready):
                return -1

            # 1. Plain TLS request without a client certificate.
            sock = connect ("127.0.0.1", srv.ports[1], sni="localhost", timeout=4)
            http_get (sock, "localhost", "/index.html")
            sock.close ()

            # 2. Same request presenting a trusted client certificate.
            sock = connect ("127.0.0.1", srv.ports[1], sni="localhost",
                            cert=CLIENT_CERT, timeout=4)
            http_get (sock, "localhost", "/index.html")
            sock.close ()

            # 3 and 4. A TLS 1.2 connection followed by one that resumes it.
            ctx = client_context (min_version=ssl.TLSVersion.TLSv1_2,
                                  max_version=ssl.TLSVersion.TLSv1_2)
            sock = self._session_connect (ctx, srv.ports[1])
            http_get (sock, "localhost", "/index.html")
            session = sock.session
            sock.close ()

            sock = self._session_connect (ctx, srv.ports[1], session)
            http_get (sock, "localhost", "/index.html")
            sock.close ()

            lines = self._read_lines (log, 4)

            # 5. Plain HTTP request logged by the same worker on the
            # first (non-TLS) listener, so the group token also renders `-`
            # outside a TLS connection.
            sock = socket.create_connection (("127.0.0.1", srv.ports[0]),
                                             wrappers.scale_timeout (4))
            try:
                sock.settimeout (wrappers.scale_timeout (4))
                sock.sendall (b"GET /index.html HTTP/1.1\r\n"
                              b"Host: localhost\r\nConnection: close\r\n\r\n")
                while sock.recv (4096):
                    pass
            finally:
                sock.close ()
            lines = self._read_lines (log, 5)
        if len (lines) < 5:
            return -1

        fields = [line.split ("|") for line in lines[:4]]
        if any (len (f) != 8 for f in fields):
            return -1

        plain, with_cert, first, resumed = fields

        # Protocol version and cipher of every connection.
        for row in (plain, with_cert, first, resumed):
            if not row[0].startswith ("TLSv"):
                return -1
            if (not row[1]) or row[1] == "-":
                return -1
            if row[2] != "localhost":
                return -1
            if row[6] != "https":
                return -1
            # The negotiated group depends on the linked library: OpenSSL
            # 1.x and LibreSSL leave it empty, which renders the `-`
            # placeholder, while a library with the group API reports a
            # group name.
            if row[7] == "":
                return -1

        # Client certificate columns.
        if plain[3] != "no" or plain[4] != "NONE" or plain[5] != "-":
            return -1
        if with_cert[3] != "no" or with_cert[4] != "OK":
            return -1
        if with_cert[5] != "/CN=cherokee-qa-client":
            return -1

        # TLS 1.2 session resumption shows up on the second connection.
        if first[3] != "no" or resumed[3] != "yes":
            return -1

        # On plain HTTP the group token renders the same `-` placeholder
        # as the other TLS tokens.
        plain_fields = lines[4].split ("|")
        if len (plain_fields) != 8:
            return -1
        if plain_fields[0] != "-" or plain_fields[7] != "-":
            return -1

        return 0
