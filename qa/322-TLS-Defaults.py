from base import *

import socket
import ssl

LEGACY = ("3DES", "DES-CBC3", "CBC", "RC4", "SHA1", "MD5")


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS protocol and cipher defaults"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def _connect (self, host, port, ciphers=None, minv=None, maxv=None):
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE

        if ciphers is not None:
            ctx.set_ciphers (ciphers)
        if minv is not None:
            ctx.minimum_version = minv
        if maxv is not None:
            ctx.maximum_version = maxv

        s = socket.create_connection ((host, port), 5)
        s.settimeout (5)
        return ctx.wrap_socket (s)

    def _is_legacy (self, cipher):
        return any (token in cipher for token in LEGACY)

    def Run (self, host, port):
        # The default negotiation must use TLS 1.2 or newer and a modern
        # AEAD cipher suite.
        try:
            s = self._connect (host, port)
            version = s.version()
            cipher  = s.cipher()[0]
            s.close()
        except Exception:
            return -1

        if version not in ("TLSv1.2", "TLSv1.3"):
            return -1
        if self._is_legacy (cipher):
            return -1

        # TLS 1.2 must still work and must not select a legacy suite.
        try:
            s = self._connect (host, port, maxv=ssl.TLSVersion.TLSv1_2)
            version = s.version()
            cipher  = s.cipher()[0]
            s.close()
        except Exception:
            return -1

        if version != "TLSv1.2":
            return -1
        if self._is_legacy (cipher):
            return -1

        # Legacy cipher suites from the previous default list are rejected.
        for suite in ("DES-CBC3-SHA:@SECLEVEL=0", "AES128-SHA:@SECLEVEL=0"):
            try:
                s = self._connect (host, port, ciphers=suite,
                                   maxv=ssl.TLSVersion.TLSv1_2)
                s.close()
                return -1
            except (ssl.SSLError, OSError, ValueError):
                pass

        # Protocol versions older than TLS 1.2 are rejected.
        try:
            s = self._connect (host, port,
                               minv=ssl.TLSVersion.TLSv1_1,
                               maxv=ssl.TLSVersion.TLSv1_1)
            s.close()
            return -1
        except (ssl.SSLError, OSError, ValueError, AttributeError):
            pass

        return 0
