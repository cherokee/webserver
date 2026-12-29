from base import *

from io import BytesIO
from gzip import GzipFile

DIR    = "slow_cgi369"
SCRIPT = "slow.cgi"
PART1  = ("first compressed chunk before sleep\n" * 16).encode("utf-8")
PART2  = ("second compressed chunk after sleep\n" * 64).encode("utf-8")
PAYLOAD = PART1 + PART2

CONF = """
vserver!1!rule!3690!match = directory
vserver!1!rule!3690!match!directory = /%(DIR)s
vserver!1!rule!3690!handler = cgi
vserver!1!rule!3690!encoder!gzip = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "GZip slow CGI sync flush"
        self.conf               = CONF
        self.proxy_suitable     = False
        self.wrapper_sensitive  = True
        self.expected_error     = 200

    def Precondition (self):
        return HAVE_ZLIB and not self.is_ssl

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        tail_path = os.path.join (d, "tail.bin")
        with open (tail_path, "wb") as fh:
            fh.write (PART2)
        os.chmod (tail_path, 0o444)
        script = ("#!/bin/sh\n"
                  "echo 'Content-Type: text/plain'\n"
                  "echo\n"
                  "printf '%%s' '%s'\n"
                  "sleep 1\n"
                  "cat '%s'\n" % (PART1.decode ("ascii"), tail_path))
        self.WriteFile (d, SCRIPT, 0o755, script)

    @staticmethod
    def _parse_chunks (raw):
        """Parse complete chunked bytes; return (payload, consumed, done)."""
        payload = bytearray ()
        pos = 0
        first = None
        while True:
            line_end = raw.find (b"\r\n", pos)
            if line_end < 0:
                return payload, pos, False, first
            size_text = raw[pos:line_end].split (b";", 1)[0].strip ()
            try:
                size = int (size_text, 16)
            except ValueError:
                raise RuntimeError ("bad chunk size: %r" % size_text)
            if len (raw) < line_end + 2 + size + 2:
                return payload, pos, False, first
            if size == 0:
                return payload, line_end + 2 + 2, True, first
            if first is None:
                first = len (raw)
            payload.extend (raw[line_end + 2:line_end + 2 + size])
            pos = line_end + 2 + size + 2

    def Run (self, host, port):
        sock = self.OpenSocket (host, port, timeout = 5)
        try:
            sock.sendall (
                ("GET /%s/%s HTTP/1.1\r\n" % (DIR, SCRIPT)).encode ("ascii") +
                b"Host: localhost\r\n"
                b"Connection: keep-alive\r\n"
                b"Accept-Encoding: gzip\r\n\r\n")
            began = time.time ()
            raw = b""
            while b"\r\n\r\n" not in raw:
                chunk = sock.recv (4096)
                if not chunk:
                    return -1
                raw += chunk
            header, rest = raw.split (b"\r\n\r\n", 1)
            header_text = header.decode ("latin1")
            if "200 OK" not in header_text.splitlines ()[0]:
                return -1
            if "Content-Encoding: gzip" not in header_text:
                return -1
            if "Transfer-Encoding: chunked" not in header_text:
                return -1

            raw = rest
            first_data = None
            done = False
            block = bytearray ()
            deadline = time.time () + 10.0
            while not done:
                block, consumed, done, first_offset = self._parse_chunks (raw)
                if first_data is None and len (block) > 0:
                    first_data = time.time ()
                if done:
                    break
                if time.time () > deadline:
                    return -1
                chunk = sock.recv (4096)
                if not chunk:
                    return -1
                raw += chunk
            finished = time.time ()
        finally:
            sock.close ()

        if first_data is None:
            return -1
        # The first compressed bytes must arrive while the CGI sleeps,
        # well before the response completes.
        if first_data > finished - 0.5:
            return -1
        try:
            body = GzipFile (fileobj = BytesIO (bytes (block)), mode = "r").read ()
        except Exception:
            return -1
        if body != PAYLOAD:
            return -1
        return 0
