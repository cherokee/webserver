from base import *
import secdownload_helpers as secd

DIR      = "sec_download_6"
DIR_REAL = "real_389"
SECRET   = "Alvaro_alobbs.com"
MAGIC    = str_random (100)
FILE     = "filename.ext"

CONF = """
vserver!1!rule!3890!match = directory
vserver!1!rule!3890!match!directory = /%s
vserver!1!rule!3890!handler = secdownload
vserver!1!rule!3890!handler!secret = %s
vserver!1!rule!3890!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Secure Download: HEAD, OPTIONS and POST"
        self.proxy_suitable = False

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)
        self.conf = CONF % (DIR, SECRET, droot)

    def Run (self, host, port):
        magic  = MAGIC.encode ("utf-8")
        path   = "/%s/%s" % (DIR, FILE)
        target = secd.signed_target (path, SECRET, lifetime=3600)

        # HEAD is covered by the GET signature and sends no body.
        reply = secd.http_request (self, host, port, "HEAD", target)
        if secd.status_of (reply) != 200:
            return -1
        if secd.body_of (reply) != b"":
            return -1
        if magic in reply:
            return -1
        if b"Content-Length:" not in reply:
            return -1

        # OPTIONS works without a token so browser preflights succeed.
        reply = secd.http_request (self, host, port, "OPTIONS", path)
        if secd.status_of (reply) != 200:
            return -1
        if magic in reply:
            return -1

        # Other methods are rejected by the method check.
        reply = secd.http_request (self, host, port, "POST", target,
                                   "Content-Length: 0\r\n")
        if secd.status_of (reply) != 405:
            return -1

        return 0
