from base import *

DIR      = "vary373"
DIR_NONE = "vary_none373"
DIR_CGI  = "vary_cgi373"
DIR_ERR  = "vary_err373"
BODY     = "VARY373 FILE BODY\n"
CGI_BODY = "VARY373 CGI BODY\n"

CONF = """
vserver!1!rule!3730!match = directory
vserver!1!rule!3730!match!directory = /%(DIR)s
vserver!1!rule!3730!handler = file
vserver!1!rule!3730!encoder!gzip = 1

vserver!1!rule!3731!match = directory
vserver!1!rule!3731!match!directory = /%(DIR_NONE)s
vserver!1!rule!3731!handler = file

vserver!1!rule!3732!match = directory
vserver!1!rule!3732!match!directory = /%(DIR_CGI)s
vserver!1!rule!3732!handler = cgi
vserver!1!rule!3732!encoder!gzip = 1

vserver!1!rule!3733!match = directory
vserver!1!rule!3733!match!directory = /%(DIR_ERR)s
vserver!1!rule!3733!handler = file
vserver!1!rule!3733!encoder!gzip = 1
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, name, request, error = 200,
                  expected = None, forbidden = None, check = None):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = error
        self.expected_content  = expected
        self.forbidden_content = forbidden
        self._check            = check

    def CustomTest (self):
        if self._check is not None:
            return self._check (self.reply)
        return 0


def _exactly_one_accept_encoding (reply):
    return 0 if reply.lower ().count (b"vary: accept-encoding") == 1 else -1


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Vary: Accept-Encoding matrix"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def _add_tests (self):
        path      = "/%s/file.txt" % DIR
        path_none = "/%s/file.txt" % DIR_NONE

        self.Add (TestEntry (
            "identity response carries Vary",
            "GET %s HTTP/1.0\r\n" % path,
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "encoded response carries Vary once",
            "GET %s HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % path,
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding"],
            forbidden = BODY,
            check = _exactly_one_accept_encoding))
        self.Add (TestEntry (
            "HEAD carries the same Vary and Content-Encoding",
            "HEAD %s HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % path,
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding"],
            forbidden = BODY))
        self.Add (TestEntry (
            "304 carries Vary without Content-Encoding",
            "GET %s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n"
            "If-Modified-Since: Tue, 14 Nov 2023 22:13:20 GMT\r\n" % path,
            error = 304,
            expected = "Vary: Accept-Encoding",
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "rule without encoders has no Vary",
            "GET %s HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % path_none,
            expected = BODY,
            forbidden = ["Content-Encoding", "Vary: Accept-Encoding"]))
        self.Add (TestEntry (
            "error response has no Vary",
            "GET /%s/missing.txt HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % DIR_ERR,
            error = 404,
            forbidden = ["Content-Encoding", "Vary: Accept-Encoding"]))
        self.Add (TestEntry (
            "existing Vary merged without duplicate",
            "GET /%s/cookie.cgi HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % DIR_CGI,
            expected = ["Content-Encoding: gzip", "Vary: Cookie",
                        "Vary: Accept-Encoding"],
            forbidden = CGI_BODY,
            check = _exactly_one_accept_encoding))
        self.Add (TestEntry (
            "Vary: * left unchanged",
            "GET /%s/star.cgi HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % DIR_CGI,
            expected = ["Content-Encoding: gzip", "Vary: *"],
            forbidden = ["Vary: Accept-Encoding", CGI_BODY]))
        self.Add (TestEntry (
            "upstream Vary: Accept-Encoding not duplicated",
            "GET /%s/ae.cgi HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % DIR_CGI,
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding"],
            forbidden = CGI_BODY,
            check = _exactly_one_accept_encoding))
        self.Add (TestEntry (
            "non-cacheable 2xx still carries Vary",
            "GET /%s/nocache.cgi HTTP/1.0\r\nAccept-Encoding: gzip\r\n" % DIR_CGI,
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding",
                        "Cache-Control: no-store"],
            forbidden = CGI_BODY))

    def JustBefore (self, www):
        self.Empty ()
        self._add_tests ()

    def Precondition (self):
        return HAVE_ZLIB

    def Prepare (self, www):
        for name in (DIR, DIR_NONE, DIR_ERR):
            d = self.Mkdir (www, name)
            if name != DIR_ERR:
                path = self.WriteFile (d, "file.txt", 0o444, BODY)
                if name == DIR:
                    os.utime (path, (1700000000, 1700000000))

        d = self.Mkdir (www, DIR_CGI)
        def write_cgi (name, extra_headers):
            script = ("#!/bin/sh\n"
                      "echo 'Content-Type: text/plain'\n" +
                      "".join ("echo '%s'\n" % h for h in extra_headers) +
                      "echo\n"
                      "echo 'VARY373 CGI BODY'\n")
            self.WriteFile (d, name, 0o755, script)
        write_cgi ("cookie.cgi", ["Vary: Cookie"])
        write_cgi ("star.cgi", ["Vary: *"])
        write_cgi ("ae.cgi", ["Vary: Accept-Encoding"])
        write_cgi ("nocache.cgi", ["Cache-Control: no-store"])
