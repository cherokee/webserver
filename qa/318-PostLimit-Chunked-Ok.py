from base import *

HOST = "318_test"

CONF = """
vserver!318!nick = %s
vserver!318!post_max_len = 5
vserver!318!document_root = %s

vserver!318!rule!3180!match = default
vserver!318!rule!3180!match!final = 1
vserver!318!rule!3180!handler = cgi
"""

CGI_BASE = """#!/bin/sh
echo "Content-type: text/plain"
echo
printf "got:"
cat
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name             = "POST upload limit: chunked within limit"
        self.request          = "POST /test.cgi HTTP/1.0\r\n" + \
                                "Host: %s\r\n" % (HOST) + \
                                "Transfer-Encoding: chunked\r\n" + \
                                "Connection: Close\r\n"
        self.post             = "5\r\nhello\r\n0\r\n\r\n"
        self.expected_error   = 200
        self.expected_content = "got:hello"

    def Prepare (self, www):
        d = self.Mkdir (www, HOST)
        self.WriteFile (d, "test.cgi", 0o755, CGI_BASE)

        self.conf = CONF % (HOST, d)
