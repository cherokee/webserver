from base import *

DIR  = "multi382"
FILE = "file.txt"
BODY = "MULTI382 PRIORITY BODY\n"

CONF = """
vserver!1!rule!3820!match = directory
vserver!1!rule!3820!match!directory = /%(DIR)s
vserver!1!rule!3820!handler = file
vserver!1!rule!3820!encoder!brotli = 1
vserver!1!rule!3820!encoder!zstd = 1
vserver!1!rule!3820!encoder!gzip = 1
vserver!1!rule!3820!encoder!deflate = 1
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, name, ae, expected = None, forbidden = None, error = 200):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = "GET /%s/%s HTTP/1.0\r\n" % (DIR, FILE) + \
                                 "Accept-Encoding: %s\r\n" % ae
        self.expected_error    = error
        self.expected_content  = expected
        self.forbidden_content = forbidden


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Multi-encoder server priority"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def Precondition (self):
        return HAVE_ZLIB and HAVE_BROTLI and HAVE_ZSTD

    def _add_tests (self):
        self.Add (TestEntry (
            "wildcard prefers brotli",
            "*", expected = "Content-Encoding: br"))
        self.Add (TestEntry (
            "brotli beats zstd at equal q",
            "zstd, br", expected = "Content-Encoding: br"))
        self.Add (TestEntry (
            "zstd beats gzip at equal q",
            "gzip, zstd", expected = "Content-Encoding: zstd"))
        self.Add (TestEntry (
            "gzip beats deflate at equal q",
            "deflate, gzip", expected = "Content-Encoding: gzip"))
        self.Add (TestEntry (
            "higher q overrides priority",
            "deflate;q=1, br;q=0.5, zstd;q=0.9",
            expected = "Content-Encoding: deflate"))
        self.Add (TestEntry (
            "explicit zstd selected",
            "zstd", expected = "Content-Encoding: zstd"))
        self.Add (TestEntry (
            "wildcard q selects priority br",
            "*;q=0.5", expected = "Content-Encoding: br"))
        self.Add (TestEntry (
            "wildcard q=0 falls back to identity",
            "*;q=0", expected = ["MULTI382 PRIORITY BODY",
                                 "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))

    def JustBefore (self, www):
        self.Empty ()
        self._add_tests ()

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, FILE)
        with open (path, "wb") as fh:
            fh.write (BODY.encode ("utf-8"))
        os.chmod (path, 0o444)
