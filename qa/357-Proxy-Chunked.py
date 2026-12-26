import socket
import time

from contextlib import contextmanager

from base import *
from http_backend import HTTPBackend
from tls_helpers import LocalServer
import wrappers

MARKER         = b"BACKEND-357-OK"
FRAGMENT_DELAY = 0.1

SERVER_CONF = """
source!1!type = host
source!1!host = 127.0.0.1:%d
"""

VSERVER_CONF = """
vserver!1!rule!3570!match = default
vserver!1!rule!3570!handler = proxy
vserver!1!rule!3570!handler!balancer = round_robin
vserver!1!rule!3570!handler!balancer!source!1 = 1
"""

CHUNKED_HEAD = (
    b"POST /upload HTTP/1.1\r\n"
    b"Host: localhost\r\n"
    b"Transfer-Encoding: chunked\r\n"
)
CLOSE_HEAD     = CHUNKED_HEAD + b"Connection: Close\r\n\r\n"
KEEPALIVE_HEAD = CHUNKED_HEAD + b"Connection: keep-alive\r\n\r\n"

# A client Content-Length next to Transfer-Encoding must be ignored and
# not forwarded; the chunked body is the valid empty body.
EMPTY_HEAD = (
    b"POST /empty HTTP/1.1\r\n"
    b"Host: localhost\r\n"
    b"Transfer-Encoding: chunked\r\n"
    b"Content-Length: 999\r\n"
    b"Connection: keep-alive\r\n"
    b"\r\n"
)

# Split inside a chunk-size line, inside chunk data and inside the final
# terminator so the proxy parser sees incomplete framing across reads.
PARTS = [
    b"5",
    b"\r\nhe",
    b"llo\r\n6\r\n",
    b" world\r\n0\r\n",
    b"\r\n",
]
CHUNKED_BODY    = b"".join (PARTS)
CHUNKED_PAYLOAD = b"hello world"

REGULAR_BODY = b"plain-body"
REGULAR_REQUEST = (
    b"POST /regular HTTP/1.1\r\n"
    b"Host: localhost\r\n"
    b"Content-Length: %d\r\n"
    b"Connection: Close\r\n"
    b"\r\n" % len (REGULAR_BODY)
) + REGULAR_BODY

GET_REQUEST = (
    b"GET /after HTTP/1.1\r\n"
    b"Host: localhost\r\n"
    b"Connection: Close\r\n"
    b"\r\n"
)


def open_client (port):
    timeout = wrappers.scale_timeout (5)
    sock = socket.create_connection (("127.0.0.1", port), timeout)
    sock.settimeout (timeout)
    return sock


def send_parts (sock, parts, delay=FRAGMENT_DELAY):
    for index, part in enumerate (parts):
        sock.sendall (part)
        if (index + 1) < len (parts):
            time.sleep (delay)


def read_all (sock):
    chunks = []
    try:
        while True:
            data = sock.recv (4096)
            if not data:
                break
            chunks.append (data)
    except (socket.timeout, ConnectionResetError):
        pass
    return b"".join (chunks)


def read_response (sock):
    buf = b""
    try:
        while b"\r\n\r\n" not in buf:
            data = sock.recv (4096)
            if not data:
                return b""
            buf += data

        head, rest = buf.split (b"\r\n\r\n", 1)
        length = None
        for line in head.split (b"\r\n")[1:]:
            if line.lower ().startswith (b"content-length:"):
                length = int (line.split (b":", 1)[1])
                break
        if length is None:
            return b""

        while len (rest) < length:
            data = sock.recv (4096)
            if not data:
                break
            rest += data
        return head + b"\r\n\r\n" + rest[:length]
    except (OSError, ValueError):
        return b""


def exchange (port, parts, delay=FRAGMENT_DELAY):
    sock = open_client (port)
    try:
        send_parts (sock, parts, delay)
        return read_all (sock)
    finally:
        sock.close ()


def is_ok (reply):
    line = reply.split (b"\r\n", 1)[0]
    return b" 200 " in line


def alive (srv):
    return (srv.proc is not None) and (srv.proc.poll () is None)


@contextmanager
def running_proxy (backend, extra_vserver=""):
    server  = SERVER_CONF % (backend.port)
    vserver = VSERVER_CONF + extra_vserver
    with LocalServer (extra_server=server, extra_vserver=vserver,
                      tls=False) as srv:
        if srv.wait_ready ():
            yield srv
        else:
            yield None


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Reverse proxy: forward chunked request body"
        self.proxy_suitable = False
        self.private_server = True

    def _check_chunked (self, req, target, body=CHUNKED_BODY,
                        payload=CHUNKED_PAYLOAD):
        if (req.method != "POST") or (req.target != target):
            return False
        if not req.chunked:
            return False
        te_values = req.header_values ("Transfer-Encoding")
        if (len (te_values) != 1) or (te_values[0].lower () != "chunked"):
            return False
        if req.has_header ("Content-Length"):
            return False
        if req.body != body:
            return False
        if req.decoded_body != payload:
            return False
        return True

    def _check_regular (self, req):
        if (req.method != "POST") or (req.target != "/regular"):
            return False
        if req.chunked:
            return False
        if req.has_header ("Transfer-Encoding"):
            return False
        cl_values = req.header_values ("Content-Length")
        if (len (cl_values) != 1) or (cl_values[0] != str (len (REGULAR_BODY))):
            return False
        if req.body != REGULAR_BODY:
            return False
        return True

    def _check_forwarding (self):
        backend = HTTPBackend (body=MARKER, keepalive=True)
        backend.start ()
        try:
            with running_proxy (backend) as srv:
                if srv is None:
                    return -1

                # Three requests on one keep-alive client connection must
                # reuse one upstream connection without desynchronizing it.
                sock = open_client (srv.port)
                try:
                    send_parts (sock, [KEEPALIVE_HEAD] + PARTS)
                    reply = read_response (sock)
                    if (not is_ok (reply)) or (MARKER not in reply):
                        return -1

                    send_parts (sock, [EMPTY_HEAD, b"0\r\n", b"\r\n"])
                    reply = read_response (sock)
                    if (not is_ok (reply)) or (MARKER not in reply):
                        return -1

                    send_parts (sock, [REGULAR_REQUEST], delay=0)
                    reply = read_all (sock)
                    if (not is_ok (reply)) or (MARKER not in reply):
                        return -1
                finally:
                    sock.close ()

                if backend.connections != 1:
                    return -1
                if len (backend.requests) != 3:
                    return -1
                if not self._check_chunked (backend.requests[0], "/upload"):
                    return -1
                if not self._check_chunked (backend.requests[1], "/empty",
                                            b"0\r\n\r\n", b""):
                    return -1
                if not self._check_regular (backend.requests[2]):
                    return -1

                # The worker must still be serving requests afterwards.
                reply = exchange (srv.port, [GET_REQUEST])
                if (not is_ok (reply)) or (MARKER not in reply):
                    return -1
                if backend.connections != 2:
                    return -1
                if backend.requests[3].method != "GET":
                    return -1
                if not alive (srv):
                    return -1
        finally:
            backend.stop ()
        return 0

    def _check_retry (self):
        backend = HTTPBackend (body=MARKER, drop_connections=1)
        backend.start ()
        try:
            with running_proxy (backend) as srv:
                if srv is None:
                    return -1

                # A small buffered chunked body must be resent
                # byte-for-byte when the first upstream attempt drops.
                reply = exchange (srv.port, [CLOSE_HEAD] + PARTS)
                if (not is_ok (reply)) or (MARKER not in reply):
                    return -1
                if backend.connections != 2:
                    return -1
                if len (backend.requests) != 2:
                    return -1
                for req in backend.requests:
                    if not self._check_chunked (req, "/upload"):
                        return -1
                if not alive (srv):
                    return -1
        finally:
            backend.stop ()
        return 0

    def _check_limit (self):
        backend = HTTPBackend (body=MARKER)
        backend.start ()
        try:
            extra = "vserver!1!post_max_len = 5\n"
            with running_proxy (backend, extra) as srv:
                if srv is None:
                    return -1

                # Declaring an over-limit chunk in the size line makes
                # the proxy reject the body without waiting for payload.
                reply = exchange (srv.port, [CLOSE_HEAD + b"6\r\n"])
                if b" 413 " not in reply.split (b"\r\n", 1)[0]:
                    return -1

                deadline = time.time () + wrappers.scale_timeout (2)
                while (backend.connections < 1) and (time.time () < deadline):
                    time.sleep (0.01)
                time.sleep (wrappers.scale_timeout (0.05))
                if backend.connections != 1:
                    return -1
                if backend.requests:
                    return -1
                if not alive (srv):
                    return -1
        finally:
            backend.stop ()
        return 0

    def Run (self, host, port):
        for check in (self._check_forwarding,
                      self._check_retry,
                      self._check_limit):
            if check () != 0:
                return -1
        return 0
