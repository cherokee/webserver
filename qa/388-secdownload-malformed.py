from base import *
import secdownload_helpers as secd

DIR      = "sec_download_5"
DIR_REAL = "real_388"
SECRET   = "Alvaro_alobbs.com"
MAGIC    = str_random (100)
FILE     = "filename.ext"

CONF = """
vserver!1!rule!3880!match = directory
vserver!1!rule!3880!match!directory = /%s
vserver!1!rule!3880!handler = secdownload
vserver!1!rule!3880!handler!secret = %s
vserver!1!rule!3880!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Secure Download: malformed tokens"
        self.proxy_suitable = False

    def Prepare (self, www):
        droot = self.Mkdir (www, DIR_REAL)
        self.WriteFile (droot, FILE, 0o444, MAGIC)
        self.conf = CONF % (DIR, SECRET, droot)

    def Run (self, host, port):
        magic = MAGIC.encode ("utf-8")
        path  = "/%s/%s" % (DIR, FILE)

        # Positive control.
        reply = secd.http_request (self, host, port, "GET",
                                   secd.signed_target (path, SECRET, lifetime=3600))
        if (secd.status_of (reply) != 200) or (magic not in secd.body_of (reply)):
            return -1

        token = secd.make_token (path, SECRET, lifetime=3600)
        expires, mac = token.split ('.')
        upper = mac.upper ()

        def target (tok):
            return "%s?secdownload=%s" % (path, tok)

        cases = [
            path,                                                       # missing parameter
            "%s?xsecdownload=%s" % (path, token),                       # wrong parameter name
            target (''),                                                # empty parameter
            target ('123'),                                             # no separator
            target (expires + '.'),                                     # empty MAC
            target (token + '.0'),                                      # extra dot
            target ('%s.%s' % (expires, mac[:-1])),                     # short MAC
            target ('%s.%s' % (expires, mac + '0')),                    # long MAC
            target ('%s.%s' % (expires, upper)),                        # uppercase hex MAC
            target ('%s.%s' % (expires, 'z' + mac[1:])),                # non-hex MAC
            target ('0%s.%s' % (expires, mac)),                         # leading zero expires
            target ('12a.%s' % mac),                                    # non-digit expires
            target ('99999999999999999999.%s' % mac),                   # digit overflow
            target ('9223372036854775808.%s' % mac),                    # > LLONG_MAX
            "%s?secdownload=%s&secdownload=%s" % (path, token, token),  # duplicate parameter
        ]

        for case in cases:
            reply = secd.http_request (self, host, port, "GET", case)
            if secd.status_of (reply) != 404:
                return -1
            if magic in secd.body_of (reply):
                return -1

        return 0
