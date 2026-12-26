"""Small recording plaintext HTTP backends for QA tests.

A backend listens on 127.0.0.1 on an ephemeral port in a daemon thread,
reads complete HTTP requests, records each header block and body
byte-exactly, and answers with a fixed response body.  A connection is
closed after one response by default; `keepalive=True` serves HTTP/1.1
responses and reads further requests on the same connection so tests can
inspect upstream keep-alive reuse.  It is the plaintext counterpart to
`tls_backend.py` for proxy tests that need to inspect what Cherokee
wrote upstream, including hop-by-hop headers and chunked body framing.
"""

import socket
import threading


def _parse_headers (head):
    headers = []
    for line in head.split (b"\r\n")[1:]:
        if b":" not in line:
            continue
        name, value = line.split (b":", 1)
        headers.append ((name.decode ("latin-1").strip (),
                         value.decode ("latin-1").strip ()))
    return headers


def _parse_chunked (data):
    """Return (consumed_length, decoded_body) or (None, None) if incomplete.

    Raises ValueError when a complete prefix shows malformed framing.
    """
    pos     = 0
    decoded = bytearray ()

    while True:
        line_end = data.find (b"\r\n", pos)
        if line_end < 0:
            return None, None
        field = data[pos:line_end].split (b";", 1)[0].strip ()
        if not field:
            raise ValueError ("empty chunk size")
        try:
            size = int (field, 16)
        except ValueError:
            raise ValueError ("invalid chunk size")
        if size < 0:
            raise ValueError ("negative chunk size")
        pos = line_end + 2

        if size == 0:
            # The final chunk is followed by optional trailer fields and
            # an empty line.  Wait for the complete terminator.
            while True:
                trailer_end = data.find (b"\r\n", pos)
                if trailer_end < 0:
                    return None, None
                if trailer_end == pos:
                    return pos + 2, bytes (decoded)
                pos = trailer_end + 2

        if len (data) < pos + size + 2:
            return None, None
        if data[pos + size:pos + size + 2] != b"\r\n":
            raise ValueError ("chunk data not followed by CRLF")
        decoded.extend (data[pos:pos + size])
        pos += size + 2


class HTTPRequest:
    """One request recorded by the backend."""

    def __init__ (self, head, body, chunked, decoded_body):
        self.head         = head
        self.body         = body
        self.chunked      = chunked
        self.decoded_body = decoded_body

        lines             = head.split (b"\r\n")
        self.request_line = lines[0].decode ("latin-1") if lines else ""
        parts             = self.request_line.split (" ")
        self.method       = parts[0] if len (parts) > 0 else ""
        self.target       = parts[1] if len (parts) > 1 else ""
        self.version      = parts[2] if len (parts) > 2 else ""
        self.header_lines = [line.decode ("latin-1") for line in lines[1:]]
        self.headers      = _parse_headers (head)

    def header_values (self, name):
        wanted = name.lower ()
        return [value for header, value in self.headers
                if header.lower () == wanted]

    def header (self, name):
        values = self.header_values (name)
        return values[0] if values else None

    def has_header (self, name):
        return bool (self.header_values (name))


class HTTPBackend:
    """Threaded plaintext HTTP back end that records each request.

    `drop_connections` accepts that many connections, reads and records
    their requests, then closes without replying, which exercises the
    proxy retry path.  With `keepalive=True` the backend replies with
    HTTP/1.1 and keeps reading requests from the same connection.
    """

    def __init__ (self, body=b"BACKEND-OK", drop_connections=0,
                  keepalive=False):
        self.body             = body
        self.drop_connections = drop_connections
        self.keepalive        = keepalive
        self.port             = None
        self.requests         = []
        self.connections      = 0

        self._lock    = threading.Lock ()
        self._sock    = None
        self._thread  = None
        self._clients = set ()
        self._stopped = False

    def start (self):
        self._sock = socket.socket ()
        self._sock.setsockopt (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind (("127.0.0.1", 0))
        self._sock.listen (16)
        self._sock.settimeout (0.2)
        self.port = self._sock.getsockname ()[1]

        self._thread = threading.Thread (target=self._serve, daemon=True)
        self._thread.start ()
        return self.port

    def stop (self):
        self._stopped = True
        sock          = self._sock
        self._sock    = None
        if sock is not None:
            try:
                sock.close ()
            except OSError:
                pass

        with self._lock:
            clients = list (self._clients)
        for conn in clients:
            try:
                conn.shutdown (socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close ()
            except OSError:
                pass

        if self._thread is not None:
            self._thread.join (timeout=2)
            self._thread = None

    def _serve (self):
        while not self._stopped:
            sock = self._sock
            if sock is None:
                return
            try:
                raw, _addr = sock.accept ()
            except socket.timeout:
                continue
            except OSError:
                return

            with self._lock:
                if self._stopped:
                    try:
                        raw.close ()
                    except OSError:
                        pass
                    return
                self._clients.add (raw)

            worker = threading.Thread (target=self._connection,
                                       args=(raw,), daemon=True)
            worker.start ()

    def _connection (self, conn):
        try:
            with self._lock:
                self.connections += 1
                connection_number = self.connections

            conn.settimeout (10.0)
            buf = b""
            while True:
                while b"\r\n\r\n" not in buf:
                    data = conn.recv (4096)
                    if not data:
                        return
                    buf += data

                head, rest = buf.split (b"\r\n\r\n", 1)
                headers    = [(name.lower (), value)
                              for name, value in _parse_headers (head)]

                transfer_tokens = []
                connection_tokens = []
                for name, value in headers:
                    if name == "transfer-encoding":
                        transfer_tokens.extend (
                            token.strip ().lower ()
                            for token in value.split (",") if token.strip ())
                    elif name == "connection":
                        connection_tokens.extend (
                            token.strip ().lower ()
                            for token in value.split (",") if token.strip ())
                chunked = "chunked" in transfer_tokens

                content_length = None
                for name, value in headers:
                    if name == "content-length":
                        content_length = int (value)
                        break

                if chunked:
                    while True:
                        try:
                            needed, decoded = _parse_chunked (rest)
                        except ValueError:
                            return
                        if needed is not None:
                            break
                        data = conn.recv (4096)
                        if not data:
                            return
                        rest += data
                    body = rest[:needed]
                    rest = rest[needed:]
                elif content_length is not None:
                    if content_length < 0:
                        return
                    while len (rest) < content_length:
                        data = conn.recv (4096)
                        if not data:
                            return
                        rest += data
                    body    = rest[:content_length]
                    decoded = body
                    rest    = rest[content_length:]
                else:
                    body    = b""
                    decoded = b""

                request = HTTPRequest (head, body, chunked, decoded)
                with self._lock:
                    self.requests.append (request)

                if connection_number <= self.drop_connections:
                    return

                if self.keepalive:
                    conn.sendall (
                        b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s"
                        % (len (self.body), self.body))
                    if "close" in connection_tokens:
                        return
                    buf = rest
                    continue

                conn.sendall (
                    b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n%s"
                    % (len (self.body), self.body))
                return
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                self._clients.discard (conn)
            try:
                conn.close ()
            except OSError:
                pass
