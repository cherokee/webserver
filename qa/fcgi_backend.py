"""Small recording raw FastCGI backends for QA tests.

The backend listens on 127.0.0.1 on an ephemeral port in a daemon thread,
parses every FastCGI record the server writes, records request params and
STDIN bytes, and replies with a scripted response selected by `mode`.
It is the FastCGI counterpart to `http_backend.py`: tests inspect the
exact record framing Cherokee produced and control the response framing
to exercise the handler's error paths.
"""

import socket
import ssl
import struct
import threading
import time

from contextlib import contextmanager

from tls_helpers import LocalServer
import wrappers

FCGI_VERSION_1 = 1
FCGI_BEGIN_REQUEST = 1
FCGI_ABORT_REQUEST = 2
FCGI_END_REQUEST = 3
FCGI_PARAMS = 4
FCGI_STDIN = 5
FCGI_STDOUT = 6
FCGI_STDERR = 7
FCGI_DATA = 8
FCGI_GET_VALUES = 9
FCGI_GET_VALUES_RESULT = 10
FCGI_UNKNOWN_TYPE = 11

FCGI_REQUEST_COMPLETE = 0
FCGI_OVERLOADED = 2

FCGI_HEADER_LEN = 8
FCGI_HEADER_FMT = "!BBHHBB"


class FCGIRecord:
    """One FastCGI record read from a client connection."""

    def __init__ (self, raw_header):
        (self.version, self.type, self.request_id, self.content_length,
         self.padding_length, self.reserved) = struct.unpack (
             FCGI_HEADER_FMT, raw_header)
        self.raw_header = raw_header
        self.content = b""
        self.padding = b""

    @property
    def is_valid (self):
        return self.version == FCGI_VERSION_1

    def __repr__ (self):
        return ("FCGIRecord(version=%d, type=%d, request_id=%d, "
                "content_length=%d, padding_length=%d)"
                % (self.version, self.type, self.request_id,
                   self.content_length, self.padding_length))


class FCGIRequest:
    """A complete FastCGI request as recorded by the backend."""

    def __init__ (self, records):
        self.records = records

        self.params = {}
        self.params_valid = True
        param_data = b"".join (rec.content for rec in records
                               if rec.type == FCGI_PARAMS and rec.content)
        self._decode_params (param_data)

        self.stdin_records = [rec for rec in records if rec.type == FCGI_STDIN]
        self.stdin = b"".join (rec.content for rec in self.stdin_records
                               if rec.content)

    def _decode_params (self, data):
        pos = 0
        while pos < len (data):
            name, pos = self._read_param_len (data, pos)
            if name is None:
                self.params_valid = False
                return
            value, pos = self._read_param_len (data, pos)
            if value is None:
                self.params_valid = False
                return
            if (pos + name + value) > len (data):
                self.params_valid = False
                return
            name_bytes = data[pos:pos + name]
            pos += name
            value_bytes = data[pos:pos + value]
            pos += value
            key = name_bytes.decode ("latin-1")
            self.params[key] = value_bytes.decode ("latin-1")

    @staticmethod
    def _read_param_len (data, pos):
        if pos >= len (data):
            return None, pos
        first = data[pos]
        if first < 128:
            return first, pos + 1
        if (pos + 4) > len (data):
            return None, pos
        value = struct.unpack ("!L", data[pos:pos + 4])[0] & 0x7fffffff
        return value, pos + 4

    def header_values (self, name):
        return [rec for rec in self.records
                if rec.type == FCGI_STDIN and rec.version != FCGI_VERSION_1]

    def bad_records (self):
        return [rec for rec in self.records
                if rec.version != FCGI_VERSION_1 or
                rec.type not in (FCGI_BEGIN_REQUEST, FCGI_PARAMS,
                                 FCGI_STDIN)]


def pack_record (type, request_id=1, content=b"", version=FCGI_VERSION_1,
                 padding=None):
    if padding is None:
        padding = (-len (content)) % 8
    header = struct.pack (FCGI_HEADER_FMT, version, type, request_id,
                          len (content), padding, 0)
    return header + content + (b"\x00" * padding)


def _recv_exact (conn, length):
    chunks = []
    remaining = length
    while remaining > 0:
        try:
            data = conn.recv (remaining)
        except OSError:
            return None
        if not data:
            return None
        chunks.append (data)
        remaining -= len (data)
    return b"".join (chunks)


def _read_record (conn):
    header = _recv_exact (conn, FCGI_HEADER_LEN)
    if header is None:
        return None
    record = FCGIRecord (header)
    if record.content_length:
        content = _recv_exact (conn, record.content_length)
        if content is None:
            return None
        record.content = content
    if record.padding_length:
        padding = _recv_exact (conn, record.padding_length)
        if padding is None:
            return None
        record.padding = padding
    return record


def _read_request (conn):
    records = []
    while True:
        record = _read_record (conn)
        if record is None:
            return FCGIRequest (records) if records else None
        records.append (record)
        # Every completed request ends with a zero-length STDIN record;
        # GET and empty POST requests include it in the initial block.
        if (record.type == FCGI_STDIN and
            record.version == FCGI_VERSION_1 and
            record.content_length == 0):
            return FCGIRequest (records)


class FCGIBackend:
    """Threaded raw FastCGI back end with scripted response modes."""

    def __init__ (self, mode="ok", body=b"FCGI-BACKEND-OK",
                  status="200 OK", sleep_after=0.0, read_delay=0.0,
                  recv_buffer=None, tls_cert=None, tls_key=None):
        self.mode         = mode
        self.body         = body
        self.status       = status
        self.sleep_after  = sleep_after
        self.read_delay   = read_delay
        self.recv_buffer  = recv_buffer
        self.tls_cert     = tls_cert
        self.tls_key      = tls_key
        self._tls_ctx     = None
        self.port         = None
        self.requests     = []
        self.connections  = 0
        self.errors       = []

        self._lock    = threading.Lock ()
        self._sock    = None
        self._thread  = None
        self._clients = set ()
        self._stopped = False

    def start (self):
        if self.tls_cert is not None:
            ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain (self.tls_cert, self.tls_key)
            self._tls_ctx = ctx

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

    def recorded (self):
        with self._lock:
            return list (self.requests)

    def reset (self):
        with self._lock:
            self.requests = []
            self.errors   = []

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

    def _connection (self, raw):
        conn = raw
        try:
            with self._lock:
                self.connections += 1

            if self._tls_ctx is not None:
                conn = self._tls_ctx.wrap_socket (raw, server_side=True)

            conn.settimeout (10.0)
            if self.recv_buffer is not None:
                conn.setsockopt (socket.SOL_SOCKET, socket.SO_RCVBUF,
                                 self.recv_buffer)
            if self.read_delay:
                time.sleep (self.read_delay)
            request = _read_request (conn)
            if request is None:
                return

            with self._lock:
                self.requests.append (request)

            self._respond (conn, request)
        except (OSError, ValueError, ssl.SSLError) as exc:
            with self._lock:
                self.errors.append (repr (exc))
        finally:
            with self._lock:
                self._clients.discard (raw)
            try:
                conn.close ()
            except OSError:
                pass

    # Response helpers

    def _send_stdout (self, conn, content, request_id=1,
                      version=FCGI_VERSION_1):
        conn.sendall (pack_record (FCGI_STDOUT, request_id, content,
                                   version=version))

    def _send_stderr (self, conn, content, request_id=1):
        conn.sendall (pack_record (FCGI_STDERR, request_id, content))

    def _send_end (self, conn, request_id=1, app_status=0,
                   protocol_status=FCGI_REQUEST_COMPLETE, length=None):
        body = struct.pack (">IB3x", app_status, protocol_status)
        if length is not None:
            body = body[:length]
        conn.sendall (pack_record (FCGI_END_REQUEST, request_id, body))

    def _response_head (self, content_length=None):
        if content_length is None:
            content_length = len (self.body)
        return ("Status: %s\r\nContent-Type: text/plain\r\n"
                "Content-Length: %d\r\n\r\n"
                % (self.status, content_length)).encode ("latin-1")

    def _echo_body (self, request):
        lines = []
        for key in sorted (request.params):
            lines.append ("%s=%s" % (key, request.params[key]))
        return ("\n".join (lines) + "\n").encode ("latin-1")

    def _respond (self, conn, request):
        mode = self.mode

        if mode == "ok":
            self._send_stdout (conn, self._response_head () + self.body)
            self._send_end (conn)

        elif mode == "echo_params":
            body = self._echo_body (request)
            self.body = body
            self._send_stdout (conn, self._response_head () + body)
            self._send_end (conn)

        elif mode == "bodyless_sleep":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 0\r\n\r\n")
            self._send_end (conn)
            time.sleep (self.sleep_after or 3.0)

        elif mode == "eof_no_end":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 10\r\n\r\nabc")
            return

        elif mode == "close_empty":
            return

        elif mode == "short_body":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 10\r\n\r\nabc")
            self._send_end (conn)

        elif mode == "long_body":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 3\r\n\r\nabcdefghij")
            self._send_end (conn)

        elif mode == "bad_end_request_id":
            end = struct.pack (FCGI_HEADER_FMT, 1, FCGI_END_REQUEST, 0,
                               8, 0, 0) + struct.pack (">IB3x", 0, 0)
            out = (pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") + end)
            conn.sendall (out)

        elif mode == "bad_stdout_id":
            end = struct.pack (FCGI_HEADER_FMT, 1, FCGI_END_REQUEST, 1,
                               8, 0, 0) + struct.pack (">IB3x", 0, 0)
            out = (pack_record (FCGI_STDOUT, 0,
                                self._response_head (3) + b"abc") + end)
            conn.sendall (out)

        elif mode == "bad_protocol_status":
            end = struct.pack (FCGI_HEADER_FMT, 1, FCGI_END_REQUEST, 1,
                               8, 0, 0) + struct.pack (">IB3x", 0,
                                                       FCGI_OVERLOADED)
            out = (pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") + end)
            conn.sendall (out)

        elif mode == "short_end_request":
            end = struct.pack (FCGI_HEADER_FMT, 1, FCGI_END_REQUEST, 1,
                               7, 1, 0) + struct.pack (">IB3x", 0, 0)[:7] \
                + b"\x00"
            out = (pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") + end)
            conn.sendall (out)

        elif mode == "app_status":
            self._send_stdout (conn, self._response_head (3) + b"abc")
            self._send_end (conn, app_status=7)

        elif mode == "stderr":
            self._send_stdout (conn, self._response_head (2) + b"ok")
            self._send_stderr (conn, b"line one\nline two\x01\x02")
            self._send_end (conn)

        elif mode == "trailing_stdout":
            out = (pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)) +
                   pack_record (FCGI_STDOUT, 1, b"EXTRA-AFTER-END") +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)))
            conn.sendall (out)

        elif mode == "malformed_status":
            self._send_stdout (conn, b"HTTP/\r\n\r\n")
            self._send_end (conn)

        elif mode == "short_status":
            self._send_stdout (conn, b"Status: 2\r\n\r\n")
            self._send_end (conn)

        elif mode == "malformed_headers_with_location":
            out = (pack_record (FCGI_STDOUT, 1,
                                b"Location: /evil\r\nX-Backend: leaked\r\n"
                                b"Status: 2\r\n\r\n") +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)))
            conn.sendall (out)

        elif mode == "junk_content_length":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: nope\r\n\r\n")
            self._send_end (conn)

        elif mode == "negative_content_length":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: -5\r\n\r\n")
            self._send_end (conn)

        elif mode == "duplicate_content_length":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 3\r\n"
                b"Content-Length: 4\r\n\r\nabcd")
            self._send_end (conn)

        elif mode == "duplicate_same_content_length":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 3\r\n"
                b"Content-Length: 3\r\n\r\nabc")
            self._send_end (conn)

        elif mode == "oversized_headers":
            content = (b"Status: 200 OK\r\nX-Pad: " +
                       (b"A" * 9000) + b"\r\n")
            self._send_stdout (conn, content)
            self._send_end (conn)

        elif mode == "content_length_zero_extra":
            self._send_stdout (conn,
                b"Status: 200 OK\r\nContent-Length: 0\r\n\r\nEXTRA")
            self._send_end (conn)

        elif mode == "bad_version":
            out = (pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc",
                                version=0) +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)))
            conn.sendall (out)

        elif mode == "unknown_type":
            out = (pack_record (FCGI_GET_VALUES_RESULT, 1, b"\x00") +
                   pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)))
            conn.sendall (out)

        elif mode == "bad_type":
            out = (pack_record (FCGI_PARAMS, 1, b"\x00") +
                   pack_record (FCGI_STDOUT, 1,
                                self._response_head (3) + b"abc") +
                   pack_record (FCGI_END_REQUEST, 1,
                                struct.pack (">IB3x", 0, 0)))
            conn.sendall (out)

        else:
            with self._lock:
                self.errors.append ("unknown mode %r" % (mode,))
            self._send_stdout (conn, self._response_head () + self.body)
            self._send_end (conn)

        if self.sleep_after:
            time.sleep (self.sleep_after)


def connect (port, timeout=5.0):
    timeout = wrappers.scale_timeout (timeout)
    sock = socket.create_connection (("127.0.0.1", port), timeout)
    sock.settimeout (timeout)
    return sock


def read_response (sock):
    """Read one HTTP response with a Content-Length body."""
    buf = b""
    while b"\r\n\r\n" not in buf:
        data = sock.recv (4096)
        if not data:
            return buf, b""
        buf += data

    head, rest = buf.split (b"\r\n\r\n", 1)
    length = None
    for line in head.split (b"\r\n")[1:]:
        if line.lower ().startswith (b"content-length:"):
            try:
                length = int (line.split (b":", 1)[1].strip ())
            except ValueError:
                length = None
            break

    if length is None:
        while True:
            try:
                data = sock.recv (4096)
            except (socket.timeout, TimeoutError):
                break
            if not data:
                break
            rest += data
        return head, rest

    while len (rest) < length:
        data = sock.recv (4096)
        if not data:
            break
        rest += data
    return head, rest[:length]


def status_code (head):
    try:
        line = head.split (b"\r\n", 1)[0]
        return int (line.split (b" ", 2)[1])
    except (IndexError, ValueError):
        return None


@contextmanager
def run_fcgi (mode="ok", directory="/fcgi401", check_file=0,
              extra_conf="", extra_source="", timeout=8,
              tls_cert=None, tls_key=None, server_tls=False,
              **backend_args):
    """Run a private worker with one directory FastCGI rule."""
    backend = FCGIBackend (mode=mode, tls_cert=tls_cert, tls_key=tls_key,
                           **backend_args)
    backend.start ()
    server_conf = (
        "source!1!type = host\n"
        "source!1!host = 127.0.0.1:%d\n" % backend.port)
    if extra_source:
        server_conf += extra_source
        if not extra_source.endswith ("\n"):
            server_conf += "\n"
    vserver_conf = (
        "vserver!1!rule!2!match = directory\n"
        "vserver!1!rule!2!match!directory = %s\n"
        "vserver!1!rule!2!handler = fcgi\n"
        "vserver!1!rule!2!handler!check_file = %d\n"
        "vserver!1!rule!2!handler!balancer = round_robin\n"
        "vserver!1!rule!2!handler!balancer!source!1 = 1\n"
        "%s\n" % (directory, check_file, extra_conf))
    try:
        with LocalServer (extra_server=server_conf,
                          extra_vserver=vserver_conf,
                          tls=server_tls, timeout=timeout) as srv:
            ready = srv.wait_tls () if server_tls else srv.wait_ready ()
            if not ready:
                raise RuntimeError ("worker did not start: %s" %
                                    (srv.output () or ""))
            yield srv, backend
    finally:
        backend.stop ()
