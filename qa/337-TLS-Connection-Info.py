from base import *

from tls_helpers import LocalServer, connect, http_get
import wrappers
import time

VSERVER = """
vserver!1!rule!2!match = directory
vserver!1!rule!2!match!directory = /server_info
vserver!1!rule!2!handler = server_info
vserver!1!rule!2!handler!type = connection_details
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS details in the server info connection list"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _server_info (self, port):
        sock = connect ("127.0.0.1", port, sni="localhost", timeout=4)
        try:
            reply = http_get (sock, "localhost", "/server_info/info/js")
        finally:
            sock.close ()
        if b" 200 " not in reply.split (b"\r\n", 1)[0]:
            return b""
        return reply.split (b"\r\n\r\n", 1)[1]

    def Run (self, host, port):
        with LocalServer (extra_vserver=VSERVER) as srv:
            if not srv.wait_tls ():
                return -1

            # A TLS connection left waiting for the rest of its request.
            held = connect ("127.0.0.1", srv.port, sni="localhost", timeout=4)
            held.sendall (b"GET /index.html HTTP/1.1\r\nHost: localhost\r\n")
            try:
                # Wait until both this connection and the one asking for the
                # list show up in it.
                deadline = time.time () + wrappers.scale_timeout (3.0)
                body = b""
                while True:
                    body = self._server_info (srv.port)
                    if (body.count (b'"tls_protocol"') >= 2) or (time.time () > deadline):
                        break
                    time.sleep (0.05)
            finally:
                held.close ()

        if not body:
            return -1

        for expected in (b'"tls_protocol": "TLSv',
                         b'"tls_cipher": "',
                         b'"tls_group": "',
                         b'"tls_session_reused": "no"',
                         b'"tls_client_verify": "NONE"',
                         b'"tls_sni": "localhost"'):
            if expected not in body:
                return -1

        if body.count (b'"tls_protocol"') < 2:
            return -1

        return 0
