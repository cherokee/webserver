from base import *

from ocsp_helpers import (OCSPFixture, has_staple, no_staple,
                          staple_output)
from tls_helpers import (LocalServer, connect, http_get, s_client)
import wrappers

import socket
import time


def ocsp_conf (fixture, extra="", responder=None):
    conf = ("vserver!1!ssl_certificate_file = %s\n"
            "vserver!1!ssl_certificate_key_file = %s\n"
            "vserver!1!ssl_ocsp_stapling = 1\n"
            % (fixture.cert_file, fixture.key_file))
    if responder is not None:
        conf += "vserver!1!ssl_ocsp_responder = %s\n" % responder
    return conf + extra


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS OCSP stapling failures"
        self.proxy_suitable = False
        self.private_server = True
        self.wrapper_sensitive = True

    def Precondition (self):
        return self.is_ssl

    def _status (self, port):
        rc, out = s_client ("127.0.0.1", port,
                            args=["-tls1_2", "-status",
                                  "-servername", "localhost"])
        return out

    def _wait_log (self, srv, needle, timeout=4.0):
        needle = " ".join (needle.split ())
        deadline = time.time () + wrappers.scale_timeout (timeout)
        while time.time () < deadline:
            if needle in " ".join (srv.output ().split ()):
                return True
            time.sleep (0.05)
        return needle in " ".join (srv.output ().split ())

    def Run (self, host, port):
        # 1. A responder that is down fails open, logs the failure, and
        # the retry picks it up once it starts listening.
        fixture = OCSPFixture ()
        try:
            with LocalServer (extra_vserver=ocsp_conf (fixture)) as srv:
                if not srv.wait_tls ():
                    return -1
                if not self._wait_log (srv, "OCSP stapling refresh failed"):
                    return -1
                if not no_staple (self._status (srv.port)):
                    return -1

                sock = connect ("127.0.0.1", srv.port, sni="localhost")
                try:
                    if not http_get (sock, "localhost").startswith (b"HTTP/"):
                        return -1
                finally:
                    sock.close ()

                fixture.start_responder ()
                if not has_staple (staple_output (srv.port, timeout=15.0)):
                    return -1
        finally:
            fixture.close ()

        # 2. A hung responder must not hold up other connections, and the
        # fetch gives up at ssl_ocsp_stapling_timeout.
        fixture  = OCSPFixture ()
        listener = socket.socket ()
        try:
            listener.setsockopt (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind (("127.0.0.1", fixture.port))
            listener.listen (8)

            extra = ocsp_conf (fixture,
                               extra="vserver!1!ssl_ocsp_stapling_timeout = 2\n")
            with LocalServer (extra_vserver=extra) as srv:
                if not srv.wait_tls ():
                    return -1

                # Let the fetch start, then serve two requests while it
                # is stuck waiting for the responder.
                time.sleep (0.3)
                started = time.time ()
                for _ in range (2):
                    sock = connect ("127.0.0.1", srv.port, sni="localhost")
                    try:
                        if not http_get (sock, "localhost").startswith (b"HTTP/"):
                            return -1
                    finally:
                        sock.close ()
                if time.time () - started > 1.0:
                    return -1

                if not self._wait_log (srv, "request timed out", timeout=5.0):
                    return -1
                if not no_staple (self._status (srv.port)):
                    return -1
        finally:
            listener.close ()
            fixture.close ()

        # 3. A response signed by an unrelated certificate is rejected.
        fixture = OCSPFixture ()
        try:
            fixture.start_responder (signer="other")
            with LocalServer (extra_vserver=ocsp_conf (fixture)) as srv:
                if not srv.wait_tls ():
                    return -1
                if not self._wait_log (srv, "signature could not be verified"):
                    return -1
                if not no_staple (self._status (srv.port)):
                    return -1
        finally:
            fixture.close ()

        # 4. An unsupported responder URL disables stapling but leaves the
        # virtual server serving TLS.
        fixture = OCSPFixture ()
        try:
            conf = ocsp_conf (fixture, responder="https://127.0.0.1:9/ocsp")
            with LocalServer (extra_vserver=conf) as srv:
                if not srv.wait_tls ():
                    return -1
                if not self._wait_log (srv, "https OCSP responders are not supported"):
                    return -1
                if not no_staple (self._status (srv.port)):
                    return -1

                sock = connect ("127.0.0.1", srv.port, sni="localhost")
                try:
                    if not http_get (sock, "localhost").startswith (b"HTTP/"):
                        return -1
                finally:
                    sock.close ()
        finally:
            fixture.close ()

        return 0
