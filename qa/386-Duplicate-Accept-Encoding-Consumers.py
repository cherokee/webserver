from base import *

DIR  = "ae386"
FILE = "echo.cgi"

CONF = """
vserver!1!rule!3860!match = directory
vserver!1!rule!3860!match!directory = /%(DIR)s
vserver!1!rule!3860!handler = cgi

vserver!1!rule!3861!match = header
vserver!1!rule!3861!match!header = Accept-Encoding
vserver!1!rule!3861!match!match = ^x-match;q=0, y-match$
vserver!1!rule!3861!handler = custom_error
vserver!1!rule!3861!handler!error = 422
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, name, request, error = 200,
                  expected = None, forbidden = None):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = error
        self.expected_content  = expected
        self.forbidden_content = forbidden


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Duplicate Accept-Encoding consumers"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def _add_tests (self):
        path = "/%s/%s" % (DIR, FILE)
        self.Add (TestEntry (
            "CGI HTTP_ACCEPT_ENCODING combines duplicate lines",
            "GET %s HTTP/1.0\r\n" % path +
            "Accept-Encoding: gzip;q=0\r\n" +
            "Accept-Encoding: deflate\r\n",
            expected = ["gzip;q=0, deflate"]))
        self.Add (TestEntry (
            "header rule matches the combined Accept-Encoding value",
            "GET %s HTTP/1.0\r\n" % path +
            "Accept-Encoding: x-match;q=0\r\n" +
            "Accept-Encoding: y-match\r\n",
            error = 422,
            forbidden = "HTTP_ACCEPT_ENCODING"))

    def JustBefore (self, www):
        self.Empty ()
        self._add_tests ()

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        script = ("#!/bin/sh\n"
                  "echo 'Content-Type: text/plain'\n"
                  "echo\n"
                  "printf '%s' \"$HTTP_ACCEPT_ENCODING\"\n")
        self.WriteFile (d, FILE, 0o755, script)
