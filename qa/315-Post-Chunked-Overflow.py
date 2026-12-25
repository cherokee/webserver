import socket

from base import *

MAGIC = "Chunked_overflow_alive"

CONF = """
vserver!1!rule!3150!match = directory
vserver!1!rule!3150!match!directory = /cgi-bin315
vserver!1!rule!3150!handler = cgi
"""

CGI_BASE = """#!/bin/sh
echo "Content-Type: text/plain"
echo
echo "%s"
""" % (MAGIC)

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
        self.name = "POST Chunked: oversized chunk size"
        self.conf = CONF

    def Precondition (self):
        # Raw half-close/EOF checks are only meaningful on a plain socket.
        return not self.is_ssl

    def Prepare (self, www):
        self.Mkdir (www, "cgi-bin315")
        self.WriteFile (www, "cgi-bin315/test", 0o755, CGI_BASE)

    def Run (self, host, port):
        # Oversized chunk sizes must be rejected without taking the
        # worker down.
        for size in (b"7fffffff", b"ffffffff"):
            req  = b"POST /cgi-bin315/test HTTP/1.0\r\n"
            req += b"Host: localhost\r\n"
            req += b"Transfer-Encoding: chunked\r\n\r\n"
            req += size + b"\r\nAAAA"

            s = self.OpenSocket(host, port, 5)
            s.sendall(req)
            try:
                s.shutdown(socket.SHUT_WR)
            except Exception:
                pass
            read_all(s)
            s.close()

        # The worker must still be serving requests afterwards.
        s = self.OpenSocket(host, port, 5)
        s.sendall(b"GET /cgi-bin315/test HTTP/1.0\r\nHost: localhost\r\n\r\n")
        reply = read_all(s)
        s.close()

        if MAGIC.encode() in reply:
            return 0
        return -1
