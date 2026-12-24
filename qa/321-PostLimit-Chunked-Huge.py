from base import *

HOST = "321_test"

CONF = """
vserver!321!nick = %s
vserver!321!post_max_len = 5
vserver!321!document_root = %s

vserver!321!rule!3210!match = default
vserver!321!rule!3210!match!final = 1
vserver!321!rule!3210!handler = cgi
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
        self.name              = "POST upload limit: oversized chunk size"
        self.request           = "POST /test.cgi HTTP/1.0\r\n" + \
                                 "Host: %s\r\n" % (HOST) + \
                                 "Transfer-Encoding: chunked\r\n" + \
                                 "Connection: Close\r\n"
        self.post              = "ffffffff\r\nAAAA"
        self.expected_error    = 413
        self.forbidden_content = ["got:"]

    def Prepare (self, www):
        d = self.Mkdir (www, HOST)
        self.WriteFile (d, "test.cgi", 0o755, CGI_BASE)

        self.conf = CONF % (HOST, d)
