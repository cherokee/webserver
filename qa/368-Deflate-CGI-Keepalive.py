from base import *

import http.client
import zlib

DIR     = "cgi_deflate368"
SCRIPT  = "echo.cgi"
PAYLOAD = ("Deflate chunked CGI payload line\n" * 4096).encode("utf-8")

CONF = """
vserver!1!rule!3680!match = directory
vserver!1!rule!3680!match!directory = /%(DIR)s
vserver!1!rule!3680!handler = cgi
vserver!1!rule!3680!encoder!deflate = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Deflate chunked CGI keep-alive"
        self.conf              = CONF
        self.proxy_suitable    = False
        self.private_server    = False
        self.expected_error    = 200

    def Precondition (self):
        return HAVE_ZLIB and not self.is_ssl

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, SCRIPT)
        script = ("#!/bin/sh\n"
                  "echo 'Content-Type: text/plain'\n"
                  "echo\n"
                  "cat '%s'\n" % os.path.join (d, "payload.bin"))
        self.WriteFile (d, SCRIPT, 0o755, script)
        with open (os.path.join (d, "payload.bin"), "wb") as fh:
            fh.write (PAYLOAD)
        os.chmod (os.path.join (d, "payload.bin"), 0o444)

    def Run (self, host, port):
        conn = http.client.HTTPConnection (host, port,
                                           timeout = wrappers.scale_timeout (10))
        try:
            path = "/%s/%s" % (DIR, SCRIPT)
            conn.request ("GET", path, headers = {
                "Host": "localhost",
                "Connection": "keep-alive",
                "Accept-Encoding": "deflate",
            })
            resp = conn.getresponse ()
            if resp.status != 200:
                return -1
            if resp.getheader ("Content-Encoding") != "deflate":
                return -1
            if resp.getheader ("Transfer-Encoding") != "chunked":
                return -1
            body_gz = resp.read ()
            try:
                body = zlib.decompress (body_gz, -zlib.MAX_WBITS)
            except zlib.error:
                return -1
            if body != PAYLOAD:
                return -1

            # Follow-up request on the same keep-alive connection,
            # without Accept-Encoding: identity and no stale encoder.
            conn.request ("GET", path, headers = {
                "Host": "localhost",
                "Connection": "close",
            })
            resp2 = conn.getresponse ()
            if resp2.status != 200:
                return -1
            if resp2.getheader ("Content-Encoding") is not None:
                return -1
            if resp2.read () != PAYLOAD:
                return -1
        finally:
            conn.close ()
        return 0
