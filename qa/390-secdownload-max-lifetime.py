from base import *
import secdownload_helpers as secd
import time

DIR      = "sec_download_7"
DIR_REAL = "real_390"
SECRET   = "Alvaro_alobbs.com"
MAGIC    = str_random (100)
FILE     = "filename.ext"
MAXLIFE  = 3600

CONF = """
vserver!1!rule!3900!match = directory
vserver!1!rule!3900!match!directory = /%s
vserver!1!rule!3900!handler = secdownload
vserver!1!rule!3900!handler!secret = %s
vserver!1!rule!3900!handler!max_lifetime = %d
vserver!1!rule!3900!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Secure Download: max_lifetime cap"
        self.proxy_suitable = False

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)
        self.conf = CONF % (DIR, SECRET, MAXLIFE, droot)

    def Run (self, host, port):
        magic = MAGIC.encode ("utf-8")
        path  = "/%s/%s" % (DIR, FILE)

        # Within the cap.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, SECRET, lifetime=600))
        if (secd.status_of (reply) != 200) or (magic not in secd.body_of (reply)):
            return -1

        # Beyond the cap.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, SECRET, lifetime=MAXLIFE + 3600))
        if secd.status_of (reply) != 403:
            return -1
        if magic in secd.body_of (reply):
            return -1

        # Expired tokens still answer 410, not the lifetime cap error.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, SECRET,
                                                       expires=int (time.time()) - 60))
        if secd.status_of (reply) != 410:
            return -1

        return 0
