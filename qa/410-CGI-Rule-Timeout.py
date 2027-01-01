from base import *

DIR     = "/cgi_rule_timeout"
TIMEOUT = 2

CONF = """
vserver!1!rule!4100!match = directory
vserver!1!rule!4100!match!directory = %(DIR)s
vserver!1!rule!4100!timeout = %(TIMEOUT)d
vserver!1!rule!4100!handler = cgi
"""

# The CGI replies only after the rule's timeout has passed
CGI_CODE = """#!/bin/sh
sleep %d
echo "Content-Type: text/plain"
echo
echo "Too late"
""" % (TIMEOUT * 3)

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "CGI: the rule timeout applies"

        self.request           = "GET %s/test HTTP/1.0\r\n" % (DIR)
        self.expected_error    = 504
        self.forbidden_content = "Too late"

    def Prepare (self, www):
        d = self.Mkdir (www, DIR[1:], 0o777)
        self.WriteFile (d, "test", 0o555, CGI_CODE)

        self.conf = CONF % (globals())
