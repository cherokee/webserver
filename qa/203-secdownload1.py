from base import *
import secdownload_helpers as secd

DIR      = "sec_download_1"
DIR_REAL = "real_203"

SECRET  = "Alvaro_alobbs.com"
MAGIC   = str_random (100)
FILE    = "filename.ext"

CONF = """
vserver!1!rule!2030!match = directory
vserver!1!rule!2030!match!directory = /%s
vserver!1!rule!2030!handler = secdownload
vserver!1!rule!2030!handler!secret = %s
vserver!1!rule!2030!handler!max_lifetime = 0
vserver!1!rule!2030!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name             = "Secure Download: query HMAC token"
        target = secd.signed_target ('/%s/%s' % (DIR, FILE), SECRET, lifetime=3600)
        self.request          = "GET %s HTTP/1.0\r\n" % (target)
        self.expected_error   = 200
        self.expected_content = MAGIC

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)

        self.conf = CONF % (DIR, SECRET, droot)
