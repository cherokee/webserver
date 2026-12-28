from base import *
from util import *

DIR  = "brotli-neg377"
FILE = "file.txt"
BODY = "BROTLI377 NEGOTIATION BODY\n"

CONF = """
vserver!1!rule!3770!match = directory
vserver!1!rule!3770!match!directory = /%(DIR)s
vserver!1!rule!3770!handler = file
vserver!1!rule!3770!encoder!brotli = 1
vserver!1!rule!3770!encoder!gzip = 1
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, name, request, expected = None, forbidden = None):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = 200
        self.expected_content  = expected
        self.forbidden_content = forbidden


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Brotli negotiation priority"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def Precondition (self):
        return HAVE_BROTLI and HAVE_ZLIB

    def _add_tests (self):
        path = "/%s/%s" % (DIR, FILE)
        def req (ae):
            return ("GET %s HTTP/1.0\r\n" % path) + \
                   ("Accept-Encoding: %s\r\n" % ae)

        self.Add (TestEntry (
            "wildcard selects brotli over gzip",
            req ("*"),
            expected = "Content-Encoding: br"))
        self.Add (TestEntry (
            "equal q prefers brotli",
            req ("br, gzip"),
            expected = "Content-Encoding: br"))
        self.Add (TestEntry (
            "higher q gzip wins",
            req ("gzip;q=1, br;q=0.5"),
            expected = "Content-Encoding: gzip"))
        self.Add (TestEntry (
            "br q=0 falls back to identity",
            req ("br;q=0"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "br q=0 still allows gzip",
            req ("gzip, br;q=0"),
            expected = "Content-Encoding: gzip"))
        self.Add (TestEntry (
            "identity;q=0 selects brotli",
            req ("br, identity;q=0"),
            expected = "Content-Encoding: br"))

    def JustBefore (self, www):
        self.Empty ()
        self._add_tests ()

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, FILE)
        with open (path, "wb") as fh:
            fh.write (BODY.encode ("utf-8"))
        os.chmod (path, 0o444)
