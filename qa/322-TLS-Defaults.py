from base import *

from tls_helpers import connect
import ssl

LEGACY = ("3DES", "DES-CBC3", "CBC", "RC4", "SHA1", "MD5")


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS protocol and cipher defaults"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def _is_legacy (self, cipher):
        return any (token in cipher for token in LEGACY)

    def Run (self, host, port):
        # The default negotiation must use TLS 1.2 or newer and a modern
        # AEAD cipher suite.
        try:
            s = connect (host, port)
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
            s = connect (host, port, max_version=ssl.TLSVersion.TLSv1_2)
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
                s = connect (host, port, ciphers=suite,
                             max_version=ssl.TLSVersion.TLSv1_2)
                s.close()
                return -1
            except (ssl.SSLError, OSError, ValueError):
                pass

        # Protocol versions older than TLS 1.2 are rejected.
        try:
            s = connect (host, port,
                         min_version=ssl.TLSVersion.TLSv1_1,
                         max_version=ssl.TLSVersion.TLSv1_1)
            s.close()
            return -1
        except (ssl.SSLError, OSError, ValueError, AttributeError):
            pass

        return 0
