from base import *
import secdownload_helpers as secd

DIR      = "sec_download_8"
DIR_REAL = "real_391"
SECRET  = "Alvaro_alobbs.com"
OLD     = "previous_secret_key" * 10   # longer than the SHA-512 block size
WRONG   = "not_the_secret"
MAGIC   = str_random (100)
FILE    = "filename.ext"

CONF = """
vserver!1!rule!3910!match = directory
vserver!1!rule!3910!match!directory = /%s
vserver!1!rule!3910!handler = secdownload
vserver!1!rule!3910!handler!secret = %s
vserver!1!rule!3910!handler!secret_previous = %s
vserver!1!rule!3910!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Secure Download: secret rotation"
        self.proxy_suitable = False

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)
        self.conf = CONF % (DIR, SECRET, OLD, droot)

    def Run (self, host, port):
        magic = MAGIC.encode ("utf-8")
        path  = "/%s/%s" % (DIR, FILE)

        # Current secret.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, SECRET, lifetime=3600))
        if (secd.status_of (reply) != 200) or (magic not in secd.body_of (reply)):
            return -1

        # Previous secret is still accepted.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, OLD, lifetime=3600))
        if (secd.status_of (reply) != 200) or (magic not in secd.body_of (reply)):
            return -1

        # Unrelated secret is rejected.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, WRONG, lifetime=3600))
        if secd.status_of (reply) != 403:
            return -1
        if magic in secd.body_of (reply):
            return -1

        return 0
