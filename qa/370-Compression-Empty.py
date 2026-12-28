from base import *

from io import BytesIO
from gzip import GzipFile

DIR     = "empty370"
SCRIPT  = "empty.cgi"

CONF = """
vserver!1!rule!3700!match = directory
vserver!1!rule!3700!match!directory = /%(DIR)s
vserver!1!rule!3700!handler = cgi
vserver!1!rule!3700!encoder!gzip = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "GZip empty body"
        self.request = ("GET /%s/%s HTTP/1.0\r\n" % (DIR, SCRIPT) +
                        "Accept-Encoding: gzip\r\n")
        self.conf              = CONF
        self.expected_error    = 200
        self.expected_content  = ["Content-Encoding: gzip"]

    def Precondition (self):
        return HAVE_ZLIB

    def CustomTest (self):
        body_gz = self.reply[self.reply.find(b"\r\n\r\n") + 4:]
        if len (body_gz) < 18:
            return -1
        try:
            body = GzipFile (fileobj = BytesIO (body_gz), mode = "r").read ()
        except Exception:
            return -1
        if body != b"":
            return -1
        return 0

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        script = ("#!/bin/sh\n"
                  "echo 'Content-Type: text/plain'\n"
                  "echo\n")
        self.WriteFile (d, SCRIPT, 0o755, script)
