from base import *

from conf import (SSL_CA_FILE, SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CERT2_KEY_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE, SSL_CLIENT_CERT_FILE,
                  SSL_CLIENT_KEY_FILE, SSL_CORRUPT_FILE,
                  SSL_EXPIRED_CERT_FILE, SSL_EXPIRED_KEY_FILE,
                  SSL_FUTURE_CERT_FILE, SSL_FUTURE_KEY_FILE,
                  SSL_INT_CLIENT_CERT_FULL_FILE,
                  SSL_INT_CLIENT_KEY_FILE)
from tls_helpers import LocalServer, request_outcome, verify_failure
import os

# Client certificate chains.  The intermediate-signed client sends its
# chain so the server can build leaf -> intermediate -> root.
ROOT_CLIENT = (SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)
INT_CLIENT  = (SSL_INT_CLIENT_CERT_FULL_FILE, SSL_INT_CLIENT_KEY_FILE)
# Self-signed: trusted only by a server that has it as its trust anchor.
SELF_CLIENT = (SSL_CERT_FILE, SSL_CERT_KEY_FILE)

# A path that must never exist, for unreadable-file startup failures.
MISSING = "ssl-keys/missing-331.pem"

# Virtual server matched by SNI with its own client certificate policy.
SNI_VSERVER = """vserver!%(num)d!nick = %(nick)s
vserver!%(num)d!document_root = %(droot)s
vserver!%(num)d!match = wildcard
vserver!%(num)d!match!domain!1 = %(domain)s
vserver!%(num)d!ssl_certificate_file = %(cert)s
vserver!%(num)d!ssl_certificate_key_file = %(key)s
vserver!%(num)d!ssl_client_certs = require
vserver!%(num)d!ssl_ca_list_file = %(ca)s
vserver!%(num)d!ssl_verify_depth = %(depth)d
vserver!%(num)d!rule!%(rule)s!match = default
vserver!%(num)d!rule!%(rule)s!handler = common
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS certificate and client-certificate boundaries"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        droot = self.Mkdir (www, "tls331_sni")
        self.WriteFile (droot, "index.html", 0o644, "SNI-331")
        self.droot = os.path.abspath (droot)

    def _server (self, server="", vserver=""):
        """Private worker with extra server-level and vserver-level settings."""
        return LocalServer (extra_server=server, extra_vserver=vserver)

    # -- server certificate verification --------------------------------

    def _server_certificates (self):
        chain = ("vserver!1!ssl_certificate_file = %s\n"
                 "vserver!1!ssl_certificate_key_file = %s\n"
                 % (SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE))

        # A leaf signed through the intermediate verifies against the root.
        with self._server (vserver=chain) as srv:
            if not srv.wait_tls ():
                return False
            if verify_failure ("127.0.0.1", srv.port, sni="localhost",
                               ca_file=SSL_CA_FILE) is not None:
                return False
            # The name the client asked for must match the SAN.
            err = verify_failure ("127.0.0.1", srv.port, sni="other.local",
                                  ca_file=SSL_CA_FILE)
            if (err is None) or ("Hostname mismatch" not in err):
                return False
            # An unrelated trust anchor cannot complete the chain.
            err = verify_failure ("127.0.0.1", srv.port, sni="localhost",
                                  ca_file=SSL_CERT_FILE)
            if (err is None) or ("local issuer" not in err):
                return False

        # Both certificates are signed by the QA CA; only the dates fail.
        for cert, key, name, expected in (
                (SSL_EXPIRED_CERT_FILE, SSL_EXPIRED_KEY_FILE,
                 "expired.local", "expired"),
                (SSL_FUTURE_CERT_FILE, SSL_FUTURE_KEY_FILE,
                 "future.local", "not yet valid")):
            settings = ("vserver!1!ssl_certificate_file = %s\n"
                        "vserver!1!ssl_certificate_key_file = %s\n"
                        % (cert, key))
            with self._server (vserver=settings) as srv:
                if not srv.wait_tls ():
                    return False
                err = verify_failure ("127.0.0.1", srv.port, sni=name,
                                      ca_file=SSL_CA_FILE)
                if (err is None) or (expected not in err):
                    return False
        return True

    # -- client certificate verification --------------------------------

    def _client_certificates (self):
        require_ca = ("vserver!1!ssl_client_certs = require\n"
                      "vserver!1!ssl_ca_list_file = %s\n" % SSL_CA_FILE)

        # Depth 0 allows only a certificate signed directly by the anchor:
        # the root-signed client works, the intermediate-signed one does not.
        with self._server (vserver=require_ca +
                           "vserver!1!ssl_verify_depth = 0\n") as srv:
            if not srv.wait_tls ():
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=ROOT_CLIENT) is not None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=INT_CLIENT) is None:
                return False

        # The default depth (1) already accepts one intermediate.
        with self._server (vserver=require_ca) as srv:
            if not srv.wait_tls ():
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=INT_CLIENT) is not None:
                return False

        # With depth to spare the chain is accepted, but an untrusted or
        # missing certificate is still rejected in require mode.
        with self._server (vserver=require_ca +
                           "vserver!1!ssl_verify_depth = 2\n") as srv:
            if not srv.wait_tls ():
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=INT_CLIENT) is not None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=SELF_CLIENT) is None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost") is None:
                return False

        # tolerate needs no trust store and accepts any certificate, or none.
        with self._server (vserver="vserver!1!ssl_client_certs = tolerate\n") as srv:
            if not srv.wait_tls ():
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=SELF_CLIENT) is not None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="localhost") is not None:
                return False
        return True

    # -- configuration and startup validation ---------------------------

    def _startup_failures (self):
        # Each case is (server-level settings, vserver-level settings, text
        # expected in the log; None checks the exit status only).
        cases = (
            # Client certificate modes and trust store requirements.
            ("", "vserver!1!ssl_client_certs = accept",  "CA list file"),
            ("", "vserver!1!ssl_client_certs = require", "CA list file"),
            ("", "vserver!1!ssl_client_certs = bogus",   None),
            ("", "vserver!1!ssl_verify_depth = abc",     None),
            ("", "vserver!1!ssl_client_certs = require\n"
                 "vserver!1!ssl_ca_list_file = %s" % MISSING, None),
            ("", "vserver!1!ssl_client_certs = require\n"
                 "vserver!1!ssl_ca_list_file = %s" % SSL_CORRUPT_FILE, None),
            # Server certificate and key files.
            ("", "vserver!1!ssl_certificate_file = %s" % SSL_CORRUPT_FILE, None),
            ("", "vserver!1!ssl_certificate_file = %s" % MISSING, None),
            ("", "vserver!1!ssl_certificate_key_file = %s" % SSL_CORRUPT_FILE,
             None),
            # set-1 certificate with the set-2 private key.
            ("", "vserver!1!ssl_certificate_key_file = %s" % SSL_CERT2_KEY_FILE,
             None),
            # Server-wide DH parameter files: corrupt and missing both
            # abort startup.  Explicit valid parameters are covered by 325.
            ("server!tls!dh_param2048 = %s" % SSL_CORRUPT_FILE, "", None),
            ("server!tls!dh_param2048 = %s" % MISSING, "", None),
        )
        for server, vserver, expected in cases:
            rc, out = self._server (server=server, vserver=vserver).expect_failure ()
            if (rc is None) or (rc == 0):
                return False
            if (expected is not None) and (expected not in out):
                return False
        return True

    # -- SNI switches the client certificate policy ---------------------

    def _sni_policies (self):
        def vserver (num, nick, domain, ca_file, depth):
            return SNI_VSERVER % {
                "num":    num,
                "nick":   nick,
                "domain": domain,
                "droot":  self.droot,
                "cert":   SSL_CERT_FILE,
                "key":    SSL_CERT_KEY_FILE,
                "ca":     ca_file,
                "depth":  depth,
                "rule":   "%d0" % num,
            }

        settings = (
            "vserver!1!ssl_client_certs = require\n"
            "vserver!1!ssl_ca_list_file = %s\n"
            "vserver!1!ssl_verify_depth = 2\n"
            % SSL_CA_FILE)
        settings += vserver (3310, "strict", "strict.local", SSL_CA_FILE, 0)
        settings += vserver (3311, "selfca", "selfca.local", SSL_CERT_FILE, 1)

        with self._server (vserver=settings) as srv:
            if not srv.wait_tls ():
                return False

            # The default vserver accepts the intermediate-signed client.
            if request_outcome ("127.0.0.1", srv.port, sni="localhost",
                                cert=INT_CLIENT) is not None:
                return False
            # strict.local lowers the depth: the intermediate chain fails,
            # the root-signed client still works.
            if request_outcome ("127.0.0.1", srv.port, sni="strict.local",
                                cert=INT_CLIENT) is None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="strict.local",
                                cert=ROOT_CLIENT) is not None:
                return False
            # selfca.local swaps the trust anchor for the self-signed
            # certificate: only that client is accepted there.
            if request_outcome ("127.0.0.1", srv.port, sni="selfca.local",
                                cert=SELF_CLIENT) is not None:
                return False
            if request_outcome ("127.0.0.1", srv.port, sni="selfca.local",
                                cert=ROOT_CLIENT) is None:
                return False
        return True

    def Run (self, host, port):
        for check in (self._server_certificates,
                      self._client_certificates,
                      self._startup_failures,
                      self._sni_policies):
            if not check ():
                return -1
        return 0
