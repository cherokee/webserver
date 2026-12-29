from base import *
import secdownload_helpers as secd

DIR      = "sec_download_3"
DIR_REAL = "real_205"

SECRET  = "Alvaro_alobbs.com"
MAGIC   = str_random (100)
FILE    = "filename.ext"

CONF = """
vserver!1!rule!2050!match = directory
vserver!1!rule!2050!match!directory = /%s
vserver!1!rule!2050!handler = secdownload
vserver!1!rule!2050!handler!secret = %s
vserver!1!rule!2050!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name              = "Secure Download: Bad signature"
        path     = '/%s/%s' % (DIR, FILE)
        expires, mac = secd.make_token (path, SECRET, lifetime=3600).split ('.')
        bad_char = '0' if mac[-1] != '0' else '1'
        mac      = mac[:-1] + bad_char
        self.request           = "GET %s?secdownload=%s.%s HTTP/1.0\r\n" % (path, expires, mac)
        self.expected_error    = 403
        self.forbidden_content = MAGIC

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)

        self.conf = CONF % (DIR, SECRET, droot)
