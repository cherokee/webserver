from base import *

MAGIC       = "Digest351 protected content"
ALIVE_MAGIC = "Digest351 worker alive"
REALM       = "Digest351 realm"
USER        = "351user"
PASSWD      = "351password"

CONF = """
vserver!1!rule!3510!match = directory
vserver!1!rule!3510!match!directory = /351_digest
vserver!1!rule!3510!match!final = 0
vserver!1!rule!3510!auth = plain
vserver!1!rule!3510!auth!methods = digest
vserver!1!rule!3510!auth!realm = %s
vserver!1!rule!3510!auth!passwdfile = %s
"""

def read_all(sock, limit=65536):
    chunks = []
    total = 0
    try:
        while total < limit:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
            total += len(data)
    except Exception:
        # Timeout or reset: the assertions below reject incomplete replies.
        pass
    return b"".join(chunks)

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name            = "Digest - malformed header termination"
        self.proxy_suitable  = False

    def Prepare (self, www):
        tdir = self.Mkdir (www, "351_digest")
        self.WriteFile (tdir, "file", 0o444, MAGIC)
        passline = "%s:%s\n" % (USER, PASSWD)
        passfile = self.WriteFile (tdir, ".passwd", 0o444, passline)
        self.WriteFile (www, "351_alive.txt", 0o444, ALIVE_MAGIC)

        self.conf = CONF % (REALM, passfile)

    def Run (self, host, port):
        user = USER.encode()
        malformed = [
            # Known key without '=' followed by another entry: the parser
            # used to restore the comma and retry the same entry forever.
            b'nc, username="' + user + b'"',
            # Unknown key at the end without a trailing comma.
            b'username="' + user + b'", unknown="value"',
            # Known key with a value at the end without a trailing comma.
            b'username="' + user + b'", nonce="351nonce"',
            # Known key without '=' as the last entry.
            b'nonce',
        ]

        for value in malformed:
            request  = b"GET /351_digest/file HTTP/1.0\r\n"
            request += b"Host: localhost\r\n"
            request += b"Authorization: Digest " + value + b"\r\n\r\n"

            s = self.OpenSocket (host, port, 5)
            try:
                s.sendall (request)
                reply = read_all (s)
            finally:
                s.close()

            status = reply.split(b"\r\n", 1)[0]
            if b" 401 " not in status:
                return -1
            if b"WWW-Authenticate: Digest" not in reply:
                return -1
            if MAGIC.encode() in reply:
                return -1

        # The worker must still serve requests after the malformed headers.
        s = self.OpenSocket (host, port, 5)
        try:
            request = (b"GET /351_alive.txt HTTP/1.0\r\n"
                       b"Host: localhost\r\n\r\n")
            s.sendall (request)
            reply = read_all (s)
        finally:
            s.close()

        status = reply.split(b"\r\n", 1)[0]
        if b" 200 " not in status:
            return -1
        if ALIVE_MAGIC.encode() not in reply:
            return -1
        return 0
