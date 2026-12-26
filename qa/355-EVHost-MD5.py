from base import *
from hashlib import md5

MAGIC  = 'EVHost ${domain_md5} test, QA #355.'
DOMAIN = '355-qa.www.example.com'

CONF = """
vserver!3550!nick = test0355
vserver!3550!match = rehost
vserver!3550!match!regex!1 = ^355-qa
vserver!3550!document_root = %s
vserver!3550!evhost = evhost
vserver!3550!evhost!tpl_document_root = %s/${domain_md5}
vserver!3550!rule!3550!match = default
vserver!3550!rule!3550!handler = file
"""

class TestEntry (TestBase):
    def __init__ (self, name):
        TestBase.__init__ (self, __file__)
        self.name             = name
        self.request          = "GET /file HTTP/1.1\r\n" +\
                                "Connection: Close\r\n" + \
                                "Host: %s\r\n" %(DOMAIN)
        self.expected_error   = 200
        self.expected_content = MAGIC

class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "EVHost: domain MD5 variable"
        self.proxy_suitable = True

    def Prepare (self, www):
        d1 = self.Mkdir (www, "test_355_general")
        ev = self.Mkdir (www, "test_355_evhost")
        d2 = self.Mkdir (ev, md5(DOMAIN.encode()).hexdigest())

        self.WriteFile (d2, "file", 0o444, MAGIC)
        self.conf = CONF % (d1, ev)

        # Exercise the ${domain_md5} template path more than once so a
        # per-request leak shows up under a leak checker.
        self.Add (TestEntry ("EVHost: ${domain_md5} first request"))
        self.Add (TestEntry ("EVHost: ${domain_md5} repeated request"))
