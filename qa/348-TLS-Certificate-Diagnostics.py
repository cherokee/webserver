from base import *

from conf import (OPENSSL_BIN, SSL_CA_FILE, SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CHAIN_CERT_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE, SSL_CLIENT_CERT_FILE,
                  SSL_CLIENT_KEY_FILE, SSL_EXPIRED_CERT_FILE,
                  SSL_EXPIRED_KEY_FILE, SSL_FUTURE_CERT_FILE,
                  SSL_FUTURE_KEY_FILE)
from tls_helpers import LocalServer
import os
import re
import shutil
import subprocess
import tempfile


def _flat (text):
    """Collapse log line wrapping so phrases can be matched."""
    return re.sub (r"\s+", " ", text)


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS key permissions and certificate diagnostics"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _vserver (self, cert, key):
        return ("vserver!1!ssl_certificate_file = %s\n"
                "vserver!1!ssl_certificate_key_file = %s\n"
                % (os.path.abspath (cert), os.path.abspath (key)))

    def _copy (self, src, dst, mode):
        shutil.copyfile (src, dst)
        os.chmod (dst, mode)
        return dst

    def _read (self, path):
        with open (os.path.abspath (path), "rb") as f:
            return f.read ()

    def _output (self, vserver):
        with LocalServer (extra_vserver=vserver) as srv:
            if not srv.wait_tls ():
                return None
            return _flat (srv.output ())

    def Run (self, host, port):
        work = tempfile.mkdtemp (prefix="cherokee_tlsdiag_")
        try:
            # Loose private key permissions are a warning, not a failure;
            # an owner-only copy stays quiet.
            loose = self._copy (os.path.abspath (SSL_CERT_KEY_FILE),
                                os.path.join (work, "loose.key"), 0o644)
            with LocalServer (extra_vserver=self._vserver (SSL_CERT_FILE,
                                                           loose)) as srv:
                if not srv.wait_tls ():
                    return -1
                if "accessible by group or others" not in _flat (srv.output ()):
                    return -1

            strict = self._copy (os.path.abspath (SSL_CERT_KEY_FILE),
                                 os.path.join (work, "strict.key"), 0o600)
            with LocalServer (extra_vserver=self._vserver (SSL_CERT_FILE,
                                                           strict)) as srv:
                if not srv.wait_tls ():
                    return -1
                if "accessible by group or others" in _flat (srv.output ()):
                    return -1

            # Expired and not-yet-valid certificates warn and keep serving.
            out = self._output (self._vserver (SSL_EXPIRED_CERT_FILE,
                                               SSL_EXPIRED_KEY_FILE))
            if (out is None) or ("has expired" not in out) or \
                    ("expired.local" not in out):
                return -1

            out = self._output (self._vserver (SSL_FUTURE_CERT_FILE,
                                               SSL_FUTURE_KEY_FILE))
            if (out is None) or ("is not valid yet" not in out) or \
                    ("future.local" not in out):
                return -1

            # A leaf signed by a CA but shipped without its intermediates
            # is reported; the full chain file is not.
            out = self._output (self._vserver (SSL_CHAIN_CERT_FILE,
                                               SSL_CHAIN_CERT_KEY_FILE))
            if (out is None) or ("contains no intermediate certificates" not in out):
                return -1
            out = self._output (self._vserver (SSL_CHAIN_CERT_FULL_FILE,
                                               SSL_CHAIN_CERT_KEY_FILE))
            if (out is None) or ("contains no intermediate certificates" in out):
                return -1

            # Invalid certificates in the chain are reported as well.
            leaf = self._read (SSL_CHAIN_CERT_FILE)
            chain_exp = os.path.join (work, "chain-expired.pem")
            with open (chain_exp, "wb") as dst:
                dst.write (leaf)
                dst.write (self._read (SSL_EXPIRED_CERT_FILE))
            out = self._output (self._vserver (chain_exp,
                                               SSL_CHAIN_CERT_KEY_FILE))
            if (out is None) or ("contains an expired certificate" not in out) or \
                    ("expired.local" not in out):
                return -1

            chain_future = os.path.join (work, "chain-future.pem")
            with open (chain_future, "wb") as dst:
                dst.write (leaf)
                dst.write (self._read (SSL_FUTURE_CERT_FILE))
            out = self._output (self._vserver (chain_future,
                                               SSL_CHAIN_CERT_KEY_FILE))
            if (out is None) or \
                    ("contains a certificate that is not valid yet" not in out) or \
                    ("future.local" not in out):
                return -1

            # A freshly issued short-lived certificate triggers the
            # expiring-soon warning.
            exp_cert = os.path.join (work, "expiring.pem")
            exp_key  = os.path.join (work, "expiring.key")
            gen = subprocess.run (
                [OPENSSL_BIN, "req", "-batch", "-x509", "-newkey", "rsa:2048",
                 "-nodes", "-keyout", exp_key, "-out", exp_cert,
                 "-days", "5", "-subj", "/CN=expiring.local"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if gen.returncode != 0:
                return -1
            out = self._output (self._vserver (exp_cert, exp_key))
            if (out is None) or ("expires soon" not in out) or \
                    ("expiring.local" not in out):
                return -1

            # The same warning covers upstream client keys.
            loose_client = self._copy (os.path.abspath (SSL_CLIENT_KEY_FILE),
                                       os.path.join (work, "loose-client.key"),
                                       0o644)
            source = ("source!1!type = host\n"
                      "source!1!host = 127.0.0.1:1\n"
                      "source!1!tls = 1\n"
                      "source!1!tls_ca_file = %s\n"
                      "source!1!tls_client_cert = %s\n"
                      "source!1!tls_client_key = %s\n"
                      % (os.path.abspath (SSL_CA_FILE),
                         os.path.abspath (SSL_CLIENT_CERT_FILE),
                         loose_client))
            with LocalServer (extra_server=source) as srv:
                if not srv.wait_tls ():
                    return -1
                out = _flat (srv.output ())
                if ("accessible by group or others" not in out) or \
                        ("loose-client.key" not in out):
                    return -1
        finally:
            shutil.rmtree (work, ignore_errors=True)

        return 0
