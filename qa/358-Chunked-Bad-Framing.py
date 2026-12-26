import socket
import time

from base import *

PAYLOAD = b"q358payload"

CONF = """
vserver!1!rule!3580!match = directory
vserver!1!rule!3580!match!directory = /cgi-bin358
vserver!1!rule!3580!handler = cgi
"""

CGI_BASE = """#!/bin/sh
echo "Content-Type: text/plain"
echo
printf "got:"
cat
"""

REQUEST = (
    b"POST /cgi-bin358/test HTTP/1.0\r\n"
    b"Host: localhost\r\n"
    b"Transfer-Encoding: chunked\r\n"
    b"\r\n"
)

def read_all(sock):
    chunks = []
    try:
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
    except Exception:
        pass
    return b"".join(chunks)

def send_chunked(test, host, port, parts, delay=0.2):
    s = test.OpenSocket(host, port, 5)
    try:
        for i, part in enumerate(parts):
            s.sendall(REQUEST + part if i == 0 else part)
            if (i + 1) < len(parts):
                time.sleep(delay)
        try:
            s.shutdown(socket.SHUT_WR)
        except Exception:
            pass
        return read_all(s)
    finally:
        s.close()

def is_ok(reply):
    line = reply.split(b"\r\n", 1)[0]
    return (b" 200 " in line)

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "POST Chunked: chunk data and final terminator framing"
        self.proxy_suitable = False
        self.conf = CONF

    def Precondition (self):
        # Raw half-close/EOF checks are only meaningful on a plain socket.
        return not self.is_ssl

    def Prepare (self, www):
        self.Mkdir (www, "cgi-bin358")
        self.WriteFile (www, "cgi-bin358/test", 0o755, CGI_BASE)

    def Run (self, host, port):
        size = b"%x" % len(PAYLOAD)
        valid = size + b"\r\n" + PAYLOAD + b"\r\n0\r\n\r\n"

        # A complete chunked body must still work, including an empty one.
        reply = send_chunked(self, host, port, [valid])
        if (not is_ok(reply)) or (b"got:" + PAYLOAD not in reply):
            return -1

        reply = send_chunked(self, host, port, [b"0\r\n\r\n"])
        if (not is_ok(reply)) or (b"got:" not in reply):
            return -1

        # The CR and LF that terminate chunk data may arrive in separate reads.
        split = size + b"\r\n" + PAYLOAD + b"\r"
        reply = send_chunked(self, host, port, [split, b"\n0\r\n\r\n"])
        if (not is_ok(reply)) or (b"got:" + PAYLOAD not in reply):
            return -1

        # Chunk data not followed by CRLF must be rejected, not accepted.
        malformed = [
            size + b"\r\n" + PAYLOAD + b"\rX" + b"0\r\n\r\n",
            size + b"\r\n" + PAYLOAD + b"X\n" + b"0\r\n\r\n",
            # An empty chunk-size line is not a valid terminal chunk,
            # even though its size would parse as zero.
            b"\r\n\r\n",
            size + b"\r\n" + PAYLOAD + b"\r\n\r\n\r\n",
        ]
        for body in malformed:
            reply = send_chunked(self, host, port, [body])
            if is_ok(reply):
                return -1
            if (b"got:" in reply) or (PAYLOAD in reply):
                return -1

        # The final zero-size chunk must be followed by CRLF as well.
        final_malformed = [
            size + b"\r\n" + PAYLOAD + b"\r\n0\r\nXX",
            size + b"\r\n" + PAYLOAD + b"\r\n0\r\n\rX",
            size + b"\r\n" + PAYLOAD + b"\r\n0\r\nX\n",
            b"0\r\nXX",
            size + b"\r\n" + PAYLOAD + b"\r\n0\r\n",
            size + b"\r\n" + PAYLOAD + b"\r\n0\r\n\r",
        ]
        for body in final_malformed:
            reply = send_chunked(self, host, port, [body])
            if is_ok(reply):
                return -1
            if (b"got:" in reply) or (PAYLOAD in reply):
                return -1

        # A valid final CRLF split across writes must wait for both bytes.
        split_final = [
            (size + b"\r\n" + PAYLOAD + b"\r\n0\r\n\r", b"\n"),
            (size + b"\r\n" + PAYLOAD + b"\r\n0\r\n", b"\r\n"),
        ]
        for head, tail in split_final:
            reply = send_chunked(self, host, port, [head, tail])
            if (not is_ok(reply)) or (b"got:" + PAYLOAD not in reply):
                return -1

        # The worker must still be serving requests afterwards.
        s = self.OpenSocket(host, port, 5)
        try:
            s.sendall(b"GET /cgi-bin358/test HTTP/1.0\r\nHost: localhost\r\n\r\n")
            reply = read_all(s)
        finally:
            s.close()

        if (not is_ok(reply)) or (b"got:" not in reply):
            return -1

        return 0
