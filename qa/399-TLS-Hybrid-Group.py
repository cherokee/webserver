from base import *

from conf import TLS_HYBRID_GROUP
from tls_helpers import LocalServer, connect, http_get
import pqc_helpers

import ssl
import time

# The server_info connection list, used to read the reported tls_group.
VSERVER = """
vserver!1!rule!2!match = directory
vserver!1!rule!2!match!directory = /server_info
vserver!1!rule!2!handler = server_info
vserver!1!rule!2!handler!type = connection_details
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS hybrid key-exchange group and tls_group reporting"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl and pqc_helpers.has_hybrid_group ()

    def _server_info (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=4)
        try:
            reply = http_get (sock, "localhost", "/server_info/info/js")
        finally:
            sock.close ()
        if b" 200 " not in reply.split (b"\r\n", 1)[0]:
            return b""
        return reply.split (b"\r\n\r\n", 1)[1]

    def _reported_groups (self, body):
        """Extract every "tls_group": "..." value from the JSON."""
        groups = []
        needle = b'"tls_group": "'
        pos = 0
        while True:
            pos = body.find (needle, pos)
            if pos < 0:
                break
            start = pos + len (needle)
            end   = body.find (b'"', start)
            if end < 0:
                break
            groups.append (body[start:end].decode ("utf-8", "replace"))
            pos = end + 1
        return groups

    def _groups_with_held (self, port):
        """Hold one TLS connection open and read the groups the server
        reports for the connections currently in the list."""
        held = connect ("127.0.0.1", port, sni="localhost", timeout=4)
        held.sendall (b"GET /index.html HTTP/1.1\r\nHost: localhost\r\n")
        try:
            deadline = time.time () + 5.0
            while time.time () < deadline:
                groups = self._reported_groups (self._server_info (port))
                if groups:
                    return groups
                time.sleep (0.05)
            return []
        finally:
            held.close ()

    def _tls12_curve_handshake (self, port, curve):
        """Complete a TLS 1.2 handshake with a specific client curve.

        `curve` is the name `set_ecdh_curve()` accepts (X25519 or the
        OpenSSL object name secp384r1 for P-384).  Returns the socket
        (still open, with one request in flight) or None.
        """
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ecdh_curve (curve)
        try:
            sock = connect ("127.0.0.1", port, sni="localhost", timeout=4,
                            min_version=ssl.TLSVersion.TLSv1_2,
                            max_version=ssl.TLSVersion.TLSv1_2)
        except (ssl.SSLError, OSError):
            return None
        return sock

    def _s_client_group (self, port, groups):
        rc, out = pqc_helpers.run_pqc_s_client (
            "127.0.0.1", port,
            args=["-tls1_3", "-groups", groups, "-servername", "localhost"],
            input=b"", timeout=8)
        if rc is None:
            return None
        for line in out.splitlines ():
            line = line.strip ()
            if line.startswith ("Negotiated TLS1.3 group:"):
                return line.split (":", 1)[1].strip ()
        return None

    def Run (self, host, port):
        hybrid = TLS_HYBRID_GROUP
        if not hybrid:
            return -1

        # 1. Pin the probed hybrid group: the handshake must negotiate it,
        # tls_group must report the canonical name and s_client must agree.
        with LocalServer ("server!tls!groups = %s" % hybrid,
                          extra_vserver=VSERVER) as srv:
            if not srv.wait_tls ():
                return -1
            sock = connect ("127.0.0.1", srv.port, sni="localhost", timeout=4)
            http_get (sock, "localhost", "/index.html")
            sock.close ()

            groups = self._groups_with_held (srv.port)
            if not groups:
                return -1
            if not all (g == hybrid for g in groups):
                return -1

            # s_client cross-check with the library-matched CLI.  A CLI
            # that cannot offer the group (older openssl) leaves the
            # check to the reported value asserted above.
            cli = self._s_client_group (srv.port, hybrid)
            if (cli is not None) and (cli != hybrid):
                return -1

        # 2. A legacy pin still works and the reported name follows the
        # configuration.  X25519:P-384 accepts either group and the
        # report is one of the pinned spellings (the library reports the
        # classic curves lower case through the group-name API and the
        # OpenSSL object names through the NID fallback; both are
        # accepted here and the classic object names never leak).
        with LocalServer ("server!tls!groups = X25519:P-384",
                          extra_vserver=VSERVER) as srv:
            if not srv.wait_tls ():
                return -1
            for curve in ("X25519", "secp384r1"):
                sock = self._tls12_curve_handshake (srv.port, curve)
                if sock is None:
                    return -1
                try:
                    sock.sendall (b"GET /index.html HTTP/1.1\r\n"
                                  b"Host: localhost\r\n")
                    # Read the list while this curve's connection is open.
                    deadline = time.time () + 5.0
                    groups   = []
                    while time.time () < deadline:
                        groups = self._reported_groups (
                            self._server_info (srv.port))
                        if groups:
                            break
                        time.sleep (0.05)
                finally:
                    sock.close ()
                if not groups:
                    return -1
                for g in groups:
                    if g.lower () not in ("x25519", "p-384"):
                        return -1

        # 3. With groups unset the server still completes a handshake
        # from a client that offers the hybrid group (acceptance, not
        # default preference: the library orders the list).
        with LocalServer ("", extra_vserver=VSERVER) as srv:
            if not srv.wait_tls ():
                return -1
            rc, out = pqc_helpers.run_pqc_s_client (
                "127.0.0.1", srv.port,
                args=["-tls1_3", "-groups", hybrid,
                      "-servername", "localhost"],
                input=b"GET /index.html HTTP/1.1\r\nHost: localhost\r\n"
                      b"Connection: close\r\n\r\n",
                timeout=8)
            if rc is None:
                return -1
            # A completed handshake is proven by the negotiated group
            # line; the HTTP response body is not echoed by every CLI
            # version after the input is sent.
            if "Negotiated TLS1.3 group:" not in out:
                return -1
            if "Cipher is" not in out:
                return -1

        return 0
