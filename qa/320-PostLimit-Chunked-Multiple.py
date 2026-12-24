from base import *

HOST = "320_test"

CONF = """
vserver!320!nick = %s
vserver!320!post_max_len = 5
vserver!320!document_root = %s

vserver!320!rule!3200!match = default
vserver!320!rule!3200!match!final = 1
vserver!320!rule!3200!handler = cgi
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
        self.name              = "POST upload limit: chunked cumulative exceeds limit"
        self.request           = "POST /test.cgi HTTP/1.0\r\n" + \
                                 "Host: %s\r\n" % (HOST) + \
                                 "Transfer-Encoding: chunked\r\n" + \
                                 "Connection: Close\r\n"
        self.post              = "3\r\nabc\r\n3\r\ndef\r\n0\r\n\r\n"
        self.expected_error    = 413
        self.forbidden_content = ["got:"]

    def Prepare (self, www):
        d = self.Mkdir (www, HOST)
        self.WriteFile (d, "test.cgi", 0o755, CGI_BASE)

        self.conf = CONF % (HOST, d)
