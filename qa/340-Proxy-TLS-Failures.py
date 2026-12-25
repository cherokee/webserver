from base import *

from conf import (SSL_CA_FILE, SSL_CERT_FILE, SSL_CERT_KEY_FILE,
                  SSL_CERT2_FILE, SSL_CERT2_KEY_FILE,
                  SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE,
                  SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE)
from tls_helpers import LocalServer, connect, http_get
from tls_backend import TLSBackend
import os
import ssl
import time


def proxy_conf (backend_port, host="127.0.0.1", tls_keys=""):
    server = ("source!1!type = host\n"
              "source!1!host = %s:%d\n"
              "source!1!tls = 1\n%s" % (host, backend_port, tls_keys))
    vserver = ("vserver!1!rule!2!match = default\n"
               "vserver!1!rule!2!handler = proxy\n"
               "vserver!1!rule!2!handler!balancer = round_robin\n"
               "vserver!1!rule!2!handler!balancer!source!1 = 1\n")
    return server, vserver


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Upstream TLS verification, client certificates and policy"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _status (self, srv_port):
        sock = connect ("127.0.0.1", srv_port, sni="localhost", timeout=5)
        try:
            reply = http_get (sock, "localhost", "/hello")
        finally:
            sock.close ()
        return reply

    def _proxy_request (self, backend, host, tls_keys):
        server, vserver = proxy_conf (backend.port, host=host, tls_keys=tls_keys)
        with LocalServer (extra_server=server, extra_vserver=vserver) as srv:
            if not srv.wait_tls ():
                return None, srv.output ()
            reply = self._status (srv.port)
            time.sleep (0.2)
            return reply, srv.output ()

    def Run (self, host, port):
        chain = (SSL_CHAIN_CERT_FULL_FILE, SSL_CHAIN_CERT_KEY_FILE)
        ca    = os.path.abspath (SSL_CA_FILE)
        selfc = os.path.abspath (SSL_CERT2_FILE)

        # 1. Unknown issuer: the backend chain does not verify against an
        #    unrelated self-signed certificate used as trust anchor.
        backend = TLSBackend (chain[0], chain[1]); backend.start ()
        try:
            reply, log = self._proxy_request (backend, "127.0.0.1",
                                              "source!1!tls_ca_file = %s\n" % selfc)
            if reply is None or b" 502 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            if "certificate verification failed" not in log:
                return -1
        finally:
            backend.stop ()

        # 2. Host name mismatch: the chain is trusted (self-signed leaf as
        #    its own anchor) but its name does not match the source host.
        backend = TLSBackend (SSL_CERT2_FILE, SSL_CERT2_KEY_FILE); backend.start ()
        try:
            reply, log = self._proxy_request (
                backend, "localhost",
                "source!1!tls_ca_file = %s\n" % selfc)
            if reply is None or b" 502 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            if "certificate verification failed" not in log:
                return -1
        finally:
            backend.stop ()

        # 3. Protocol policy: the client only speaks TLS 1.2 or newer.
        backend = TLSBackend (chain[0], chain[1],
                              min_version=ssl.TLSVersion.TLSv1_1,
                              max_version=ssl.TLSVersion.TLSv1_1)
        backend.start ()
        try:
            reply, log = self._proxy_request (backend, "127.0.0.1",
                                              "source!1!tls_ca_file = %s\n" % ca)
            if reply is None or b" 502 " not in reply.split (b"\r\n", 1)[0]:
                return -1
            if "protocol mismatch" not in log:
                return -1
        finally:
            backend.stop ()

        # 4. Mutual TLS: the backend requires a client certificate.
        backend = TLSBackend (chain[0], chain[1], ca=ca, require_client=True)
        backend.start ()
        try:
            reply, log = self._proxy_request (backend, "127.0.0.1",
                                              "source!1!tls_ca_file = %s\n" % ca)
            if reply is None or b" 502 " not in reply.split (b"\r\n", 1)[0]:
                return -1

            client_keys = ("source!1!tls_ca_file = %s\n"
                           "source!1!tls_client_cert = %s\n"
                           "source!1!tls_client_key = %s\n"
                           % (ca, SSL_CLIENT_CERT_FILE, SSL_CLIENT_KEY_FILE))
            reply, log = self._proxy_request (backend, "127.0.0.1", client_keys)
            if reply is None or b" 200 " not in reply.split (b"\r\n", 1)[0]:
                return -1
        finally:
            backend.stop ()

        # 5. tls_verify = 0 accepts a self-signed backend without a CA.
        backend = TLSBackend (SSL_CERT2_FILE, SSL_CERT2_KEY_FILE); backend.start ()
        try:
            reply, log = self._proxy_request (backend, "127.0.0.1",
                                              "source!1!tls_verify = 0\n")
            if reply is None or b" 200 " not in reply.split (b"\r\n", 1)[0]:
                return -1
        finally:
            backend.stop ()

        # 6. Configuration errors abort startup.
        bad_configs = (
            # TLS source without a configured TLS backend
            ("source!1!type = host\nsource!1!host = 127.0.0.1:9\nsource!1!tls = 1\n", False),
            # CA file that does not exist
            ("source!1!type = host\nsource!1!host = 127.0.0.1:9\n"
             "source!1!tls = 1\nsource!1!tls_ca_file = ssl-keys/no-such-ca-340.pem\n", True),
            # client certificate without its key
            ("source!1!type = host\nsource!1!host = 127.0.0.1:9\n"
             "source!1!tls = 1\nsource!1!tls_client_cert = %s\n" % SSL_CLIENT_CERT_FILE, True),
        )
        for server, tls_server in bad_configs:
            rc, _out = LocalServer (extra_server=server, tls=tls_server).expect_failure ()
            if (rc is None) or (rc == 0):
                return -1

        return 0
