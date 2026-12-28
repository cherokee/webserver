from base import *

from conf import (OPENSSL_BIN, SSL_CA_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE, TLS_OPENSSL_3)
from tls_backend import TLSBackend
from tls_helpers import LocalServer, client_context, connect, http_get

import os
import shutil
import socket
import ssl
import subprocess
import tempfile

ECDHE_ONLY = "ECDHE-RSA-AES128-GCM-SHA256"


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS server-wide groups and security level"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _make_cert (self, workdir, name, bits):
        key  = os.path.join (workdir, name + ".key")
        cert = os.path.join (workdir, name + ".pem")
        gen = subprocess.run (
            [OPENSSL_BIN, "req", "-batch", "-new", "-x509",
             "-newkey", "rsa:%d" % bits, "-nodes",
             "-keyout", key, "-out", cert, "-days", "30",
             "-subj", "/CN=localhost"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if gen.returncode != 0:
            return None
        return cert, key

    def _curve_handshake (self, port, curve):
        ctx = client_context (ciphers=ECDHE_ONLY,
                              max_version=ssl.TLSVersion.TLSv1_2)
        ctx.set_ecdh_curve (curve)
        raw = socket.create_connection (("127.0.0.1", port), 3)
        raw.settimeout (3)
        try:
            sock = ctx.wrap_socket (raw, server_hostname="localhost")
            version = sock.version ()
            sock.close ()
            return version
        except (ssl.SSLError, OSError):
            return None
        finally:
            raw.close ()

    def _handshake_ok (self, port):
        sock = connect ("127.0.0.1", port, timeout=2)
        sock.close ()
        return True

    def _weak_handshake (self, port):
        sock = connect ("127.0.0.1", port,
                        ciphers="DEFAULT:@SECLEVEL=0", timeout=3)
        sock.close ()
        return True

    def _proxy_get (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=5)
        try:
            return http_get (sock, "localhost", "/hello")
        finally:
            sock.close ()

    def _startup_fails (self, extra_server, needle):
        rc, out = LocalServer (extra_server).expect_failure ()
        if (rc is None) or (rc == 0):
            return False
        return needle.lower () in out.lower ()

    def _probe_capability (self, extra_server, check):
        """Return True/False for a server option, or None on other errors.

        Older TLS libraries reject the key with a specific "not supported
        by the TLS library" error; those builds skip the corresponding
        checks instead of failing the test.
        """
        with LocalServer (extra_server) as srv:
            if srv.try_check (check):
                return True
            out = srv.output ().lower ()
        if "not supported by the tls library" in out:
            return False
        return None

    def _vserver_cert (self, pair):
        return ("vserver!1!ssl_certificate_file = %s\n"
                "vserver!1!ssl_certificate_key_file = %s\n"
                % pair)

    def _upstream_client_context (self, strong):
        """Check that server-wide policy reaches the upstream SSL_CTX.

        A 3072-bit frontend certificate keeps the vserver context valid
        at security level 3 while the upstream client context must reject
        the 2048-bit QA backend certificate.  Without level 3 the same
        proxy setup succeeds, so a missing apply_security_level() in
        _client_ctx_new() would fail this check.
        """
        backend = TLSBackend (SSL_CHAIN_CERT_FULL_FILE,
                              SSL_CHAIN_CERT_KEY_FILE)
        bport = backend.start ()
        try:
            source = ("source!1!type = host\n"
                      "source!1!host = 127.0.0.1:%d\n"
                      "source!1!tls = 1\n"
                      "source!1!tls_ca_file = %s\n"
                      % (bport, os.path.abspath (SSL_CA_FILE)))
            vserver = (self._vserver_cert (strong) +
                       "vserver!1!rule!2!match = default\n"
                       "vserver!1!rule!2!handler = proxy\n"
                       "vserver!1!rule!2!handler!balancer = round_robin\n"
                       "vserver!1!rule!2!handler!balancer!source!1 = 1\n")

            with LocalServer (source, vserver) as srv:
                if not srv.wait_tls ():
                    return False
                reply = self._proxy_get (srv.port)
                if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                    return False
                if b"BACKEND-OK" not in reply:
                    return False
                if len (backend.requests) != 1:
                    return False

            backend.requests = []
            with LocalServer ("server!tls!security_level = 3\n" + source,
                              vserver) as srv:
                if not srv.wait_tls ():
                    return False
                reply = self._proxy_get (srv.port)
                if b" 200 " in reply.split (b"\r\n", 1)[0]:
                    return False
                if b"BACKEND-OK" in reply:
                    return False
                if len (backend.requests) != 0:
                    return False
            return True
        finally:
            backend.stop ()

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_groups_")
        try:
            strong = self._make_cert (workdir, "strong", 3072)
            weak   = self._make_cert (workdir, "weak", 1024)
            if (strong is None) or (weak is None):
                return -1

            # Unset keys keep the TLS library defaults and accept common
            # default groups.
            with LocalServer ("") as srv:
                if not srv.try_check (
                        lambda p: self._curve_handshake (p, "secp384r1") == "TLSv1.2"):
                    return -1
                if not srv.try_check (
                        lambda p: self._curve_handshake (p, "prime256v1") == "TLSv1.2"):
                    return -1

            sec_supported = self._probe_capability (
                "server!tls!security_level = 0", self._handshake_ok)
            if sec_supported is None:
                return -1

            # The unset security level must remain the library default:
            # level 2 on OpenSSL 3+ rejects the 1024-bit certificate,
            # level 1 on OpenSSL 1.1.x/LibreSSL accepts it.
            if sec_supported:
                with LocalServer ("", self._vserver_cert (weak)) as srv:
                    ok = srv.try_check (self._weak_handshake)
                    if TLS_OPENSSL_3:
                        if ok:
                            return -1
                        out = srv.output ().lower ()
                        if ("key too small" not in out and
                            "certificate" not in out and
                            "security level" not in out):
                            return -1
                    elif not ok:
                        return -1

            groups_supported = self._probe_capability (
                "server!tls!groups = secp384r1",
                lambda p: self._curve_handshake (p, "secp384r1") == "TLSv1.2")
            if groups_supported is None:
                return -1

            if groups_supported:
                # A configured group list restricts the groups the server
                # offers: P-384 succeeds and P-256 is refused.
                with LocalServer ("server!tls!groups = secp384r1") as srv:
                    if not srv.try_check (
                            lambda p: self._curve_handshake (p, "secp384r1") == "TLSv1.2"):
                        return -1
                    if self._curve_handshake (srv.port, "prime256v1") is not None:
                        return -1

                if not self._startup_fails (
                        "server!tls!groups = NOT_A_REAL_GROUP", "group list"):
                    return -1

            if sec_supported:
                # Explicit security levels 0 and 2 work with the QA
                # certificate; level 3 rejects it (startup or handshake).
                for level in ("0", "2"):
                    with LocalServer ("server!tls!security_level = %s" % level) as srv:
                        if not srv.try_check (lambda p: self._handshake_ok (p)):
                            return -1

                with LocalServer ("server!tls!security_level = 3") as srv:
                    if srv.wait_ready (timeout=3):
                        try:
                            sock = connect (srv.host, srv.port, timeout=2)
                        except (ssl.SSLError, OSError):
                            pass
                        else:
                            sock.close ()
                            return -1
                    else:
                        out = srv.output ().lower ()
                        if not ("key too small" in out or
                                "certificate" in out or
                                "security level" in out):
                            return -1

                for value in ("9", "-1", "abc", "2x", "3abc"):
                    if not self._startup_fails (
                            "server!tls!security_level = %s" % value,
                            "security level"):
                        return -1

            if sec_supported:
                if not self._upstream_client_context (strong):
                    return -1

            return 0
        finally:
            shutil.rmtree (workdir, ignore_errors=True)
