import socket

from base import *

MAGIC = "Chunked_eof_alive"

CONF = """
vserver!1!rule!3170!match = directory
vserver!1!rule!3170!match!directory = /cgi-bin317
vserver!1!rule!3170!handler = cgi
"""

CGI_BASE = """#!/bin/sh
echo "Content-Type: text/plain"
echo
echo "%s"
""" % (MAGIC)

REQUEST = (
    b"POST /cgi-bin317/test HTTP/1.0\r\n"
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

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "POST Chunked: client closes mid-chunk"
        self.conf = CONF

    def Precondition (self):
        # Raw half-close/EOF checks are only meaningful on a plain socket.
        return not self.is_ssl

    def Prepare (self, www):
        self.Mkdir (www, "cgi-bin317")
        self.WriteFile (www, "cgi-bin317/test", 0o755, CGI_BASE)

    def Run (self, host, port):
        # A client that closes before completing the chunked body must
        # not hang or take the worker down.
        for body in (b"5\r\nhel", b"5", b""):
            s = self.OpenSocket(host, port, 5)
            s.sendall(REQUEST + body)
            try:
                s.shutdown(socket.SHUT_WR)
            except Exception:
                pass
            read_all(s)
            s.close()

        # The worker must still be serving requests.
        s = self.OpenSocket(host, port, 5)
        s.sendall(b"GET /cgi-bin317/test HTTP/1.0\r\nHost: localhost\r\n\r\n")
        reply = read_all(s)
        s.close()

        if MAGIC.encode() in reply:
            return 0
        return -1
