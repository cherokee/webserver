from base import *

from conf import TLS_PROVIDER_API
from tls_helpers import LocalServer, connect, http_get
import pqc_helpers

import shutil
import tempfile


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS with an ML-DSA server certificate"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl and pqc_helpers.has_mldsa ()

    def _https_request (self, port, cert_file, request):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=5,
                        verify=True, ca_file=cert_file,
                        check_hostname=True)
        try:
            sock.sendall (request)
            chunks = []
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                chunks.append (chunk)
            return b"".join (chunks)
        finally:
            sock.close ()

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_pqc_")
        cert    = key = None
        try:
            pair = pqc_helpers.make_mldsa_cert (workdir)
            if pair is None:
                # The openssl CLI in use cannot generate ML-DSA keys; the
                # library probe said the TLS library can, so the fixture
                # is the only missing piece.
                raise AssertionError (
                    "openssl CLI cannot generate ML-DSA keys; cannot build "
                    "the ML-DSA certificate fixture")
            cert, key = pair

            # The certificate itself is ML-DSA signed.
            algo = pqc_helpers.cert_signature_algorithm (cert)
            if (algo is None) or ("ml-dsa" not in algo.lower ()):
                return -1

            extra_vserver = ("vserver!1!ssl_certificate_file = %s\n"
                             "vserver!1!ssl_certificate_key_file = %s\n"
                             % (cert, key))
            extra_server = ""
            if TLS_PROVIDER_API:
                # Prove the provider path works end to end with a PQC
                # certificate.  Provider failure cases belong to test 398.
                extra_server = "server!tls!providers = default\n"

            with LocalServer (extra_server, extra_vserver) as srv:
                if not srv.wait_tls ():
                    return -1

                # HTTPS GET, verifying the ML-DSA certificate as its own
                # trust anchor and checking the host name.
                reply = self._https_request (
                    srv.port, cert,
                    b"GET /index.html HTTP/1.1\r\nHost: localhost\r\n"
                    b"Connection: close\r\n\r\n")
                if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                    return -1

                # HTTPS POST, same verification.
                body = b"pqc-post"
                reply = self._https_request (
                    srv.port, cert,
                    (b"POST /index.html HTTP/1.1\r\nHost: localhost\r\n"
                     b"Content-Length: %d\r\nConnection: close\r\n\r\n"
                     % len (body)) + body)
                if b" 200 " not in reply.split (b"\r\n", 1)[0]:
                    return -1

                # s_client verifies against the certificate as trust
                # anchor and reports the server's signature type.
                rc, out = pqc_helpers.run_pqc_s_client (
                    "127.0.0.1", srv.port,
                    args=["-servername", "localhost", "-CAfile", cert,
                          "-verify_return_error"],
                    input=b"GET /index.html HTTP/1.1\r\nHost: localhost\r\n"
                          b"Connection: close\r\n\r\n",
                    timeout=8)
                if rc is None:
                    return -1
                if "Verify return code: 0 (ok)" not in out:
                    return -1
                if "mldsa" not in out.lower () and "ml-dsa" not in out.lower ():
                    return -1

        finally:
            shutil.rmtree (workdir, ignore_errors=True)

        return 0
