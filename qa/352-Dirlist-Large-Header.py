from base import *

HEADER_MARKER = "Dirlist352 header marker"
ENTRY_NAME    = "352_entry.txt"
FOOTER_MARKER = "<!-- ENDOF main-->"
ALIVE_MARKER  = "Dirlist352 worker alive"

CONF = """
vserver!1!rule!3520!match = directory
vserver!1!rule!3520!match!directory = /352_dirlist
vserver!1!rule!3520!handler = dirlist
vserver!1!rule!3520!handler!notice_files = 352_header.txt
"""


def read_reply(sock, limit=131072):
    chunks = []
    total = 0
    while total < limit:
        try:
            data = sock.recv(4096)
        except OSError:
            # Timeout, reset or TLS truncation: the reply is incomplete.
            return b"".join(chunks), False
        if not data:
            return b"".join(chunks), True
        chunks.append(data)
        total += len(data)
    return b"".join(chunks), False


def request(test, host, port, target):
    s = test.OpenSocket(host, port, 5)
    try:
        s.sendall(b"GET " + target + b" HTTP/1.0\r\n"
                  b"Host: localhost\r\n\r\n")
        return read_reply(s)
    finally:
        s.close()


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Dirlist - large rendered header"
        self.proxy_suitable = False
        self.conf           = CONF

    def Prepare (self, www):
        d = self.Mkdir (www, "352_dirlist")
        header = HEADER_MARKER + "\n" + ("h" * (20 * 1024)) + "\n"
        self.WriteFile (d, "352_header.txt", 0o444, header)
        self.WriteFile (d, ENTRY_NAME, 0o444, "entry")
        self.WriteFile (www, "352_alive.txt", 0o444, ALIVE_MARKER)

    def Run (self, host, port):
        reply, closed = request (self, host, port, b"/352_dirlist/")
        if not closed:
            return -1

        status = reply.split(b"\r\n", 1)[0]
        if b" 200 " not in status:
            return -1
        if reply.count(HEADER_MARKER.encode()) != 1:
            return -1
        if ENTRY_NAME.encode() not in reply:
            return -1
        if FOOTER_MARKER.encode() not in reply:
            return -1

        # The worker must still serve requests after the large listing.
        reply, closed = request (self, host, port, b"/352_alive.txt")
        if not closed:
            return -1

        status = reply.split(b"\r\n", 1)[0]
        if b" 200 " not in status:
            return -1
        if ALIVE_MARKER.encode() not in reply:
            return -1
        return 0
