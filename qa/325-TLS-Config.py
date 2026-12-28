from base import *

import ssl

from tls_helpers import LocalServer, connect


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS server-wide configuration and validation"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _handshake (self, port, ciphers=None, max_version=None):
        sock = connect ("127.0.0.1", port, ciphers=ciphers,
                        max_version=max_version, timeout=3)
        try:
            return sock.version(), sock.cipher ()[0]
        finally:
            sock.close ()

    def _run_failure (self, extra_server, extra_vserver):
        return LocalServer (extra_server, extra_vserver).expect_failure ()

    def _pipe_with_worker (self, extra_server, extra_vserver, check):
        with LocalServer (extra_server, extra_vserver) as srv:
            return srv.try_check (check)

    def _client_supports_cipher (self, name):
        try:
            ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
            ctx.set_ciphers (name)
            return True
        except Exception:
            return False

    def _dh_supported (self):
        """Return True/False for server DH support, None on other errors.

        Older or OPENSSL_NO_DH builds reject explicit DH configuration
        with a specific error; those builds must skip the positive DH
        cases and check the rejection paths instead.
        """
        with LocalServer ("", "vserver!1!ssl_dh_length = 2048") as srv:
            if srv.try_check (
                    lambda p: self._handshake (
                        p, ciphers="DHE-RSA-AES128-GCM-SHA256",
                        max_version=ssl.TLSVersion.TLSv1_2
                    )[1] == "DHE-RSA-AES128-GCM-SHA256"):
                return True
            out = srv.output ().lower ()
        if "not supported by the tls library" in out:
            return False
        return None

    def Run (self, host, port):
        # Protocols older than TLS 1.2 are rejected by default.
        if not self._pipe_with_worker (
                "server!tls!protocol!TLSv1_3 = 0", "",
                lambda p: self._handshake (p)[0] == "TLSv1.2"):
            return -1

        # TLS 1.3 cipher suites are configurable server-wide when the
        # server's OpenSSL supports TLS 1.3.
        server_tls13 = False
        if getattr (ssl, "HAS_TLSv1_3", False):
            server_tls13 = self._pipe_with_worker (
                "", "", lambda p: self._handshake (p)[0] == "TLSv1.3")

        if server_tls13:
            if not self._pipe_with_worker (
                    "server!tls!ciphersuites = TLS_AES_128_GCM_SHA256", "",
                    lambda p: self._handshake (p) == ("TLSv1.3",
                                                      "TLS_AES_128_GCM_SHA256")):
                return -1

        # Explicit 2048-bit DH parameters and unsupported 512-bit values
        # (which fall back to automatic selection) both work; a build
        # compiled without DH must reject explicit DH configuration.
        if self._client_supports_cipher ("DHE-RSA-AES128-GCM-SHA256"):
            dh_supported = self._dh_supported ()
            if dh_supported is None:
                return -1
            if dh_supported:
                for dh_len in ("2048", "512"):
                    if not self._pipe_with_worker (
                            "",
                            "vserver!1!ssl_dh_length = %s" % dh_len,
                            lambda p: self._handshake (
                                p, ciphers="DHE-RSA-AES128-GCM-SHA256",
                                max_version=ssl.TLSVersion.TLSv1_2
                            )[1] == "DHE-RSA-AES128-GCM-SHA256"):
                        return -1

                # Custom DH parameters from server!tls!dh_param2048 are used
                # by explicit 2048-bit virtual servers on every TLS backend.
                if not self._pipe_with_worker (
                        "server!tls!dh_param2048 = %s" % SSL_DH_PARAMS_FILE,
                        "vserver!1!ssl_dh_length = 2048",
                        lambda p: self._handshake (
                            p, ciphers="DHE-RSA-AES128-GCM-SHA256",
                            max_version=ssl.TLSVersion.TLSv1_2
                        )[1] == "DHE-RSA-AES128-GCM-SHA256"):
                    return -1
            else:
                rc, out = self._run_failure (
                    "", "vserver!1!ssl_dh_length = 2048")
                if (rc is None) or (rc == 0) or ("Diffie-Hellman" not in out):
                    return -1
                rc, out = self._run_failure (
                    "server!tls!dh_param2048 = %s" % SSL_DH_PARAMS_FILE, "")
                if (rc is None) or (rc == 0) or ("Diffie-Hellman" not in out):
                    return -1

        # Configuration errors are detected at startup.
        rc, out = self._run_failure ("", "vserver!1!ssl_client_certs = require")
        if (rc is None) or (rc == 0) or ("CA list file" not in out):
            return -1

        rc, out = self._run_failure ("", "vserver!1!ssl_ciphers = NOT_A_REAL_CIPHER")
        if (rc is None) or (rc == 0):
            return -1

        rc, out = self._run_failure ("", "vserver!1!ssl_verify_depth = -1")
        if (rc is None) or (rc == 0):
            return -1

        if server_tls13:
            rc, out = self._run_failure (
                "server!tls!ciphersuites = NOT_A_REAL_SUITE", "")
            if (rc is None) or (rc == 0):
                return -1

        return 0
