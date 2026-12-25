from base import *

NICK    = "test-2920"
MAX_AGE = 123456

CONF = """
vserver!2920!nick = %(NICK)s
vserver!2920!document_root = %(droot)s
vserver!2920!hsts = 1
vserver!2920!hsts!max_age = %(MAX_AGE)s
vserver!2920!rule!1!match = default
vserver!2920!rule!1!handler = dirlist
"""

# RFC 6797 6.2 asks a HSTS Host to redirect a plain HTTP request to the
# same effective request URI with an "https" scheme.  Cherokee answers
# with 308 Permanent Redirect so clients keep the method and the request
# body.  This run has no TLS listener configured, so no port is named;
# the redirect port selection is covered by 333.

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name             = "HSTS: Error code and Header"
        self.request          = "HTTP / HTTP/1.0\r\n" + \
                                "Host: %s\r\n" %(NICK)
        self.expected_error   = 308
        self.expected_content = ["https://test-2920/"]

    def Prepare (self, www):
        droot = self.Mkdir (www, "%s_droot"%(NICK))

        vars = globals()
        vars.update(locals())
        self.conf = CONF %(vars)

    def Precondition (self):
        return not self.is_ssl
