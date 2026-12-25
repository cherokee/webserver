import socket
import time

from base import *

CONF = """
vserver!1!rule!3160!match = directory
vserver!1!rule!3160!match!directory = /cgi-bin316
vserver!1!rule!3160!handler = cgi
"""

CGI_BASE = """#!/bin/sh
echo "Content-Type: text/plain"
echo
printf "got:"
cat
"""

REQUEST = (
    b"POST /cgi-bin316/test HTTP/1.0\r\n"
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

def send_fragments(test, host, port, parts, delay=0.2):
    s = test.OpenSocket(host, port, 5)
    for i, part in enumerate(parts):
        s.sendall(REQUEST + part if i == 0 else part)
        if i + 1 < len(parts):
            time.sleep(delay)
    try:
        s.shutdown(socket.SHUT_WR)
    except Exception:
        pass
    reply = read_all(s)
    s.close()
    return reply

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "POST Chunked: fragmented chunk header and data"
        self.conf = CONF

    def Precondition (self):
        # Raw half-close/EOF checks are only meaningful on a plain socket.
        return not self.is_ssl

    def Prepare (self, www):
        self.Mkdir (www, "cgi-bin316")
        self.WriteFile (www, "cgi-bin316/test", 0o755, CGI_BASE)

    def Run (self, host, port):
        cases = [
            # Chunk-size line split across reads
            ([b"5", b"\r\nhello\r\n0\r\n\r\n"], b"got:hello"),
            # Complete chunk followed by a split next chunk-size line
            ([b"5\r\nhello\r\n6", b"\r\n world\r\n0\r\n\r\n"], b"got:hello world"),
            # Chunk data split across reads
            ([b"b\r\nhello", b" world\r\n0\r\n\r\n"], b"got:hello world"),
        ]

        for parts, expected in cases:
            reply = send_fragments(self, host, port, parts)
            if (b"HTTP/1.0 200" not in reply) or (expected not in reply):
                return -1

        return 0
