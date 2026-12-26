from base import *

from tls_helpers import LocalServer, raw_exchange
import os

DEFAULT_MARKER = b"EVHost356 default document root"
EVHOST_MARKER  = b"EVHost356 host document root"
DOMAIN         = b"356-qa.example.com"

VSERVER = """
vserver!1!document_root = %(droot)s
vserver!1!evhost = evhost
vserver!1!evhost!tpl_document_root = %(evroot)s/${root_domain}
"""


def exchange(srv, payload):
    try:
        return raw_exchange("127.0.0.1", srv.port, payload, timeout=4)
    except OSError:
        return b""


def is_status(reply, code):
    return reply.split(b"\r\n", 1)[0].find(b" %d " % code) != -1


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "EVHost: request without a Host header"
        self.proxy_suitable = False
        self.private_server = True

    def Prepare (self, www):
        droot   = self.Mkdir (www, "356_default_root")
        evroot  = self.Mkdir (www, "356_evhost")
        # ${root_domain} of 356-qa.example.com is "example".
        hostdir = self.Mkdir (evroot, "example")
        self.WriteFile (droot,   "index.html", 0o444, DEFAULT_MARKER)
        self.WriteFile (hostdir, "index.html", 0o444, EVHOST_MARKER)
        self.droot  = os.path.abspath (droot)
        self.evroot = os.path.abspath (evroot)

    def _alive (self, srv):
        return (srv.proc is not None) and (srv.proc.poll () is None)

    def Run (self, host, port):
        vserver = VSERVER % {"droot": self.droot, "evroot": self.evroot}

        with LocalServer (extra_vserver=vserver, tls=False) as srv:
            if not srv.wait_ready ():
                return -1

            # A regular HTTP/1.1 request still maps to the EVHost root.
            reply = exchange (srv, b"GET /index.html HTTP/1.1\r\n"
                                   b"Host: " + DOMAIN + b"\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if not is_status (reply, 200):
                return -1
            if EVHOST_MARKER not in reply:
                return -1
            if DEFAULT_MARKER in reply:
                return -1

            # HTTP/1.0 without a Host header: no host scan, default root.
            reply = exchange (srv, b"GET /index.html HTTP/1.0\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if not is_status (reply, 200):
                return -1
            if DEFAULT_MARKER not in reply:
                return -1
            if EVHOST_MARKER in reply:
                return -1

            # HTTP/1.0 with an empty Host header: same fallback.
            reply = exchange (srv, b"GET /index.html HTTP/1.0\r\n"
                                   b"Host:\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if not is_status (reply, 200):
                return -1
            if DEFAULT_MARKER not in reply:
                return -1
            if EVHOST_MARKER in reply:
                return -1

            # HTTP/1.1 with an empty Host header is still a bad request.
            reply = exchange (srv, b"GET /index.html HTTP/1.1\r\n"
                                   b"Host:\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if not is_status (reply, 400):
                return -1

            # A keep-alive connection also clears the host buffer; the
            # following HTTP/1.0 request must still use the default root.
            reply = exchange (srv, b"GET /index.html HTTP/1.1\r\n"
                                   b"Host: " + DOMAIN + b"\r\n"
                                   b"Connection: keep-alive\r\n\r\n"
                                   b"GET /index.html HTTP/1.0\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if reply.count (EVHOST_MARKER) != 1:
                return -1
            if reply.count (DEFAULT_MARKER) != 1:
                return -1
            if (reply.find (EVHOST_MARKER) >=
                reply.find (DEFAULT_MARKER)):
                return -1

            # The worker stays responsive after the empty-host requests.
            reply = exchange (srv, b"GET /index.html HTTP/1.1\r\n"
                                   b"Host: " + DOMAIN + b"\r\n"
                                   b"Connection: Close\r\n\r\n")
            if not self._alive (srv):
                return -1
            if not is_status (reply, 200):
                return -1
            if EVHOST_MARKER not in reply:
                return -1

        return 0
