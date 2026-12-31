import os

from base import *
from conf import (SSL_CA_FILE, SSL_CHAIN_CERT_FULL_FILE,
                  SSL_CHAIN_CERT_KEY_FILE)
from fcgi_backend import read_response, status_code, run_fcgi
from tls_helpers import connect

DIR = "/fcgi406"


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI over verified upstream TLS"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def Run (self, host, port):
        ca = os.path.abspath (SSL_CA_FILE)
        extra_source = ("source!1!tls = 1\n"
                        "source!1!tls_ca_file = %s\n" % ca)
        payload = (b"tls-fastcgi-" * (24 * 1024))

        with run_fcgi ("ok", directory=DIR, check_file=0,
                       extra_source=extra_source,
                       tls_cert=SSL_CHAIN_CERT_FULL_FILE,
                       tls_key=SSL_CHAIN_CERT_KEY_FILE,
                       read_delay=0.5, recv_buffer=4096,
                       server_tls=True, timeout=20) as (srv, backend):
            sock = connect ("127.0.0.1", srv.port, sni="localhost",
                            timeout=15.0)
            try:
                chunk = (b"%x\r\n" % len (payload) + payload +
                         b"\r\n0\r\n\r\n")
                head = (b"POST %s/tls HTTP/1.1\r\nHost: localhost\r\n"
                        b"Transfer-Encoding: chunked\r\n"
                        b"Connection: close\r\n\r\n" % DIR.encode ())
                sock.sendall (head + chunk)
                reply_head, reply_body = read_response (sock)
                assert status_code (reply_head) == 200, \
                    (reply_head, reply_body)
                assert reply_body == b"FCGI-BACKEND-OK", reply_body
            finally:
                sock.close ()

            req = backend.recorded ()[-1]
            assert req.params_valid, req.records
            assert not req.bad_records (), req.records
            assert req.stdin == payload, (len (req.stdin), len (payload))
            empty = [rec for rec in req.stdin_records
                     if rec.content_length == 0]
            assert len (empty) == 1, req.stdin_records
            assert req.stdin_records[-1].content_length == 0

        return 0
