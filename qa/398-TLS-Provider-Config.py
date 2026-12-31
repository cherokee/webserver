from base import *

from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS,
                  CHEROKEE_THEMES, SSL_CERT_FILE, SSL_CERT_KEY_FILE)
from tls_helpers import LocalServer, connect, http_get
import os
import shutil
import subprocess
import tempfile
import wrappers


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS provider configuration (server!tls!providers)"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _flat (self, text):
        return " ".join (text.split ())

    def _startup_fails (self, extra_server, needle):
        rc, out = LocalServer (extra_server).expect_failure ()
        if (rc is None) or (rc == 0):
            return False
        return self._flat (needle).lower () in self._flat (out).lower ()

    def _probe_provider_api (self, extra_server, check):
        """Return True/False for the provider key, or None on other errors.

        A build without the provider API rejects server!tls!providers with
        the "not supported by the TLS library" error; the capability
        checks then skip instead of failing.
        """
        with LocalServer (extra_server) as srv:
            if srv.try_check (check):
                return True
            out = srv.output ().lower ()
        if "not supported by the tls library" in out:
            return False
        return None

    def _handshake_ok (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=3)
        sock.close ()
        return True

    def _https_get (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=4)
        try:
            return http_get (sock, "localhost", "/index.html")
        finally:
            sock.close ()

    def _https_post (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=4)
        try:
            body = b"provider-post"
            req  = (b"POST /index.html HTTP/1.1\r\nHost: localhost\r\n"
                    b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len (body)) + body
            sock.sendall (req)
            chunks = []
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                chunks.append (chunk)
            return b"".join (chunks)
        finally:
            sock.close ()

    def _test_mode_fails (self, extra, needle):
        """Run `cherokee-worker -t` on a hand-written config; return True
        when the test-mode check fails with the provider error."""
        workdir = tempfile.mkdtemp (prefix="cherokee_provider_")
        try:
            cfg = os.path.join (workdir, "test.conf")
            with open (cfg, "w") as f:
                f.write ("server!bind!1!port = 1\n"
                         "server!pid_file = %s\n"
                         "server!module_dir = %s\n"
                         "server!module_deps = %s\n"
                         "server!themes_dir = %s\n"
                         "server!tls = libssl\n"
                         "%s\n"
                         "vserver!1!nick = default\n"
                         "vserver!1!document_root = %s\n"
                         "vserver!1!ssl_certificate_file = %s\n"
                         "vserver!1!ssl_certificate_key_file = %s\n"
                         "vserver!1!rule!1!match = default\n"
                         "vserver!1!rule!1!handler = common\n"
                         % (os.path.join (workdir, "pid"),
                            os.path.abspath (CHEROKEE_MODS),
                            os.path.abspath (CHEROKEE_DEPS),
                            os.path.abspath (CHEROKEE_THEMES),
                            extra, workdir,
                            SSL_CERT_FILE, SSL_CERT_KEY_FILE))
            wrapper = wrappers.active_wrapper ()
            cmd     = [os.path.abspath (CHEROKEE_PATH), "-C", cfg, "-t"]
            env     = None
            if wrapper is not None:
                run = wrapper.wrap (cmd, log_dir=workdir, tag="testmode")
                cmd = run.argv
                env = run.environment ()
            proc = subprocess.run (
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=env, timeout=wrappers.scale_timeout (10))
            out = proc.stdout.decode ("utf-8", "replace")
            # Test mode exits with EXIT_OK_ONCE (2) on success; any other
            # non-zero exit means the configuration check failed.
            if proc.returncode in (0, 2):
                return False
            return self._flat (needle).lower () in self._flat (out).lower ()
        finally:
            shutil.rmtree (workdir, ignore_errors=True)

    def Run (self, host, port):
        provider_supported = self._probe_provider_api (
            "server!tls!providers = default", self._handshake_ok)
        if provider_supported is None:
            return -1

        # A name with an illegal character fails validation before any
        # provider is loaded, whatever the TLS library supports.
        for bad in ("bad name", "bad:name", "..", "/etc/passwd",
                    "default:", ":default"):
            if not self._startup_fails (
                    "server!tls!providers = %s" % bad,
                    "cannot load provider"):
                return -1

        if not provider_supported:
            # OpenSSL 1.x / LibreSSL: the key is rejected with the
            # unsupported message, and leaving it unset works as before.
            if not self._startup_fails (
                    "server!tls!providers = default",
                    "not supported by the tls library"):
                return -1
            with LocalServer ("") as srv:
                if not srv.try_check (self._handshake_ok):
                    return -1
            return 0

        # Provider API present: `default` loads and serves HTTPS GET/POST.
        with LocalServer ("server!tls!providers = default") as srv:
            if not srv.try_check (self._handshake_ok):
                return -1
            reply = self._https_get (srv.port)
            if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            reply = self._https_post (srv.port)
            if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            out = srv.output ().lower ()
        if ("cannot load provider" in out or
                "provider configuration is not supported" in out):
            return -1

        # Repeated names are accepted and loaded once; a second provider
        # in the same list still loads.
        with LocalServer ("server!tls!providers = default:default") as srv:
            if not srv.try_check (self._handshake_ok):
                srv.output ()
                return -1

        # An unknown provider name is a fatal startup error.
        if not self._startup_fails (
                "server!tls!providers = not_a_real_provider",
                "cannot load provider 'not_a_real_provider'"):
            return -1

        # The same invalid name fails the `-t` configuration check.
        if not self._test_mode_fails (
                "server!tls!providers = not_a_real_provider",
                "cannot load provider 'not_a_real_provider'"):
            return -1

        # Too many providers in one list is rejected by validation.
        many = ":".join (["default"] * 17)
        if not self._startup_fails (
                "server!tls!providers = %s" % many,
                "cannot load provider"):
            return -1

        return 0
