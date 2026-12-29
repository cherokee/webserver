from base import *
import secdownload_helpers as secd
import time

DIR      = "sec_download_2"
DIR_REAL = "real_204"

SECRET  = "Alvaro_alobbs.com"
MAGIC   = str_random (100)
FILE    = "filename.ext"

CONF = """
vserver!1!rule!2040!match = directory
vserver!1!rule!2040!match!directory = /%s
vserver!1!rule!2040!handler = secdownload
vserver!1!rule!2040!handler!secret = %s
vserver!1!rule!2040!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name              = "Secure Download: Gone"
        path   = '/%s/%s' % (DIR, FILE)
        token  = secd.make_token (path, SECRET, expires=int (time.time()) - 60)
        self.request           = "GET %s?secdownload=%s HTTP/1.0\r\n" % (path, token)
        self.expected_error    = 410
        self.forbidden_content = MAGIC

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)

        self.conf = CONF % (DIR, SECRET, droot)
