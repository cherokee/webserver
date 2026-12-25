"""Small TLS backends for the upstream TLS tests.

A backend listens on 127.0.0.1 on an ephemeral port in a daemon thread,
wraps every accepted connection in TLS and answers either HTTP or SCGI
requests.  It records the SNI names it saw, the ALPN protocol that was
selected, whether the TLS session was resumed and the request headers,
so tests can assert on what Cherokee negotiated with the backend.
"""

import socket
import ssl
import threading


class TLSBackend:
    def __init__ (self, cert, key, ca=None, require_client=False,
                  min_version=None, max_version=None,
                  protocol="http", body=b"BACKEND-OK"):
        self.cert          = cert
        self.key           = key
        self.ca            = ca
        self.require_client = require_client
        self.min_version   = min_version
        self.max_version   = max_version
        self.protocol      = protocol
        self.body          = body

        self.port    = None
        self.sni     = []
        self.alpn    = []
        self.resumed = []
        self.requests = []

        self._ctx     = None
        self._sock    = None
        self._thread  = None
        self._stopped = False

    def _make_context (self):
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain (self.cert, self.key)

        if self.ca is not None:
            ctx.load_verify_locations (self.ca)
        if self.require_client:
            ctx.verify_mode = ssl.CERT_REQUIRED
        if self.min_version is not None:
            ctx.minimum_version = self.min_version
        if self.max_version is not None:
            ctx.maximum_version = self.max_version

        ctx.set_servername_callback (lambda sock, name, context: self.sni.append (name))
        # Prefer h2 so a client that wrongly advertises it is caught.
        ctx.set_alpn_protocols (["h2", "http/1.1"])
        return ctx

    def start (self):
        self._ctx = self._make_context ()
        self._sock = socket.socket ()
        self._sock.setsockopt (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind (("127.0.0.1", 0))
        self._sock.listen (16)
        self.port = self._sock.getsockname ()[1]

        self._thread = threading.Thread (target=self._serve, daemon=True)
        self._thread.start ()
        return self.port

    def stop (self):
        self._stopped = True
        if self._sock is not None:
            try:
                self._sock.close ()
            except OSError:
                pass
            self._sock = None

    def _serve (self):
        while not self._stopped:
            try:
                raw, _addr = self._sock.accept ()
            except OSError:
                return
            worker = threading.Thread (target=self._connection, args=(raw,), daemon=True)
            worker.start ()

    def _connection (self, raw):
        try:
            conn = self._ctx.wrap_socket (raw, server_side=True)
        except (ssl.SSLError, OSError):
            raw.close ()
            return

        try:
            self.alpn.append (conn.selected_alpn_protocol ())
            self.resumed.append (conn.session_reused)
            if self.protocol == "http":
                self._serve_http (conn)
            else:
                self._serve_scgi (conn)
        except (ssl.SSLError, OSError):
            pass
        finally:
            try:
                conn.close ()
            except OSError:
                pass

    def _serve_http (self, conn):
        buf = b""
        while True:
            while b"\r\n\r\n" not in buf:
                data = conn.recv (4096)
                if not data:
                    return
                buf += data

            head, buf = buf.split (b"\r\n\r\n", 1)
            self.requests.append (head.decode ("latin-1"))

            length = 0
            for line in head.split (b"\r\n"):
                if line.lower ().startswith (b"content-length:"):
                    length = int (line.split (b":", 1)[1])

            while len (buf) < length:
                data = conn.recv (4096)
                if not data:
                    return
                buf += data
            buf = buf[length:]

            conn.sendall (b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n%s"
                          % (len (self.body), self.body))

    def _serve_scgi (self, conn):
        head = b""
        while b":" not in head:
            data = conn.recv (1)
            if not data:
                return
            head += data

        length = int (head[:-1])
        payload = b""
        while len (payload) < length + 1:          # trailing comma
            data = conn.recv (length + 1 - len (payload))
            if not data:
                return
            payload += data

        self.requests.append (payload[:length])
        conn.sendall (b"Status: 200 OK\r\nContent-Type: text/plain\r\n\r\n" + self.body)
