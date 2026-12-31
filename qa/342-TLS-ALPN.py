from base import *

from tls_helpers import connect, http_get
import ssl

TLS_CASES = (
    ({}, "TLSv1.3"),
    ({"max_version": ssl.TLSVersion.TLSv1_2}, "TLSv1.2"),
)


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS ALPN negotiation"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def _negotiated (self, host, port, alpn, **kwargs):
        """Return (TLS version, selected ALPN protocol) for a connection."""
        sock = connect (host, port, alpn=alpn, **kwargs)
        try:
            return sock.version (), sock.selected_alpn_protocol ()
        finally:
            sock.close ()

    def Run (self, host, port):
        # Clients that send no ALPN extension are served as before and
        # get no protocol selected.
        sock = connect (host, port)
        try:
            if sock.selected_alpn_protocol () is not None:
                return -1
            reply = http_get (sock, "localhost")
        finally:
            sock.close ()
        if not reply.startswith (b"HTTP/"):
            return -1

        # Offering HTTP/1.1 selects it, over TLS 1.3 and TLS 1.2.
        for kwargs, version in TLS_CASES:
            if self._negotiated (host, port, ["http/1.1"], **kwargs) != (version, "http/1.1"):
                return -1

        # HTTP/1.1 is selected even when the client prefers HTTP/2,
        # which the server does not implement.
        for kwargs, version in TLS_CASES:
            if self._negotiated (host, port, ["h2", "http/1.1"], **kwargs) != (version, "http/1.1"):
                return -1

        # An ALPN offer without HTTP/1.1 is refused with a
        # no_application_protocol alert instead of being answered in a
        # protocol the client did not offer.
        for kwargs, _version in TLS_CASES:
            try:
                sock = connect (host, port, alpn=["h2"], **kwargs)
                sock.close ()
                return -1
            except ssl.SSLError as exc:
                # Python 3.10 with OpenSSL 3.0 cannot name the alert
                # and reports "unknown error" without a reason
                text = str (exc).lower ()
                if "application protocol" not in text and \
                   not (exc.reason is None and "unknown error" in text):
                    return -1

        # A connection that negotiated ALPN still speaks HTTP.
        sock = connect (host, port, alpn=["h2", "http/1.1"])
        try:
            if sock.selected_alpn_protocol () != "http/1.1":
                return -1
            reply = http_get (sock, "localhost")
        finally:
            sock.close ()
        if not reply.startswith (b"HTTP/"):
            return -1

        return 0
