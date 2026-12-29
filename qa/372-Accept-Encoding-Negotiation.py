from base import *

DIR       = "ae372"
DIR_FORB  = "ae_forbid372"
DIR_DEFL  = "ae_deflate372"
DIR_NONE  = "ae_none372"
BODY      = "AE372 FILE BODY\n"

CONF = """
vserver!1!rule!3720!match = directory
vserver!1!rule!3720!match!directory = /%(DIR)s
vserver!1!rule!3720!handler = file
vserver!1!rule!3720!encoder!gzip = 1
vserver!1!rule!3720!encoder!deflate = 1

vserver!1!rule!3721!match = directory
vserver!1!rule!3721!match!directory = /%(DIR_FORB)s
vserver!1!rule!3721!handler = file
vserver!1!rule!3721!encoder!gzip = forbid
vserver!1!rule!3721!encoder!deflate = 1

vserver!1!rule!3722!match = directory
vserver!1!rule!3722!match!directory = /%(DIR_DEFL)s
vserver!1!rule!3722!handler = file
vserver!1!rule!3722!encoder!deflate = 1

vserver!1!rule!3723!match = directory
vserver!1!rule!3723!match!directory = /%(DIR_NONE)s
vserver!1!rule!3723!handler = file
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, name, request, error = 200,
                  expected = None, forbidden = None, check = None):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = error
        self.expected_content  = expected
        self.forbidden_content = forbidden
        self._check            = check

    def CustomTest (self):
        if self._check is not None:
            return self._check (self.reply)
        return 0


def get_file (path):
    return ("GET %s HTTP/1.0\r\n" % path)


def get_file_ae (path, ae, extra = ""):
    return (get_file (path) + "Accept-Encoding: %s\r\n" % ae + extra)


def _one_vary (reply):
    lower = reply.lower ()
    count = lower.count (b"vary: accept-encoding")
    return 0 if count == 1 else -1


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Accept-Encoding negotiation"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def _add_tests (self):
        base = "/%s/file.txt" % DIR
        # q=0 and explicit identity fallback with Vary
        self.Add (TestEntry (
            "q=0 falls back to identity",
            get_file_ae (base, "gzip;q=0"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "q=0.0 falls back to identity",
            get_file_ae (base, "gzip;q=0.0, deflate;q=0.000"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        # q ordering and server priority ties
        self.Add (TestEntry (
            "higher q wins",
            get_file_ae (base, "gzip;q=0.5, deflate;q=0.8"),
            expected = "Content-Encoding: deflate",
            forbidden = BODY))
        self.Add (TestEntry (
            "q order prefers gzip",
            get_file_ae (base, "gzip;q=0.8, deflate;q=0.5"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "equal q uses gzip priority",
            get_file_ae (base, "deflate, gzip"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "case and whitespace tolerated",
            get_file_ae (base, "  GZIP ; q=0.5 , deflate ; q=0.4 "),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "wildcard selects highest priority",
            get_file_ae (base, "*"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "wildcard with explicit gzip override",
            get_file_ae (base, "*;q=0, gzip"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        # aliases and prefix rejection
        self.Add (TestEntry (
            "x-gzip alias accepted",
            get_file_ae (base, "x-gzip"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "x-deflate is not matched",
            get_file_ae ("/%s/file.txt" % DIR_DEFL, "x-deflate"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "short coding prefix is not matched",
            get_file_ae (base, "gz"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        # duplicate tokens: last explicit occurrence wins
        self.Add (TestEntry (
            "duplicate token last positive wins",
            get_file_ae (base, "gzip;q=0, gzip;q=1"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "duplicate token last zero wins",
            get_file_ae (base, "gzip;q=1, gzip;q=0"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "x-gzip and gzip duplicates last wins",
            get_file_ae (base, "x-gzip;q=0, gzip;q=1"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        # multiple Accept-Encoding header lines
        self.Add (TestEntry (
            "multiple Accept-Encoding lines combined",
            get_file (base) +
            "Accept-Encoding: gzip;q=0\r\n" +
            "Accept-Encoding: gzip\r\n",
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "multiple lines q values combined",
            get_file (base) +
            "Accept-Encoding: deflate\r\n" +
            "Accept-Encoding: gzip;q=0.5\r\n",
            expected = "Content-Encoding: deflate",
            forbidden = BODY))
        # malformed and unknown values
        self.Add (TestEntry (
            "malformed q falls back to identity",
            get_file_ae (base, "gzip;q=abc"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "out of range q falls back to identity",
            get_file_ae (base, "gzip;q=1.5"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "unknown token falls back to identity",
            get_file_ae (base, "bogus"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        # forbid keeps searching
        self.Add (TestEntry (
            "forbidden gzip continues to deflate",
            get_file_ae ("/%s/file.txt" % DIR_FORB, "gzip, deflate"),
            expected = "Content-Encoding: deflate",
            forbidden = BODY))
        # scoped 406 policy
        self.Add (TestEntry (
            "identity refused with no acceptable encoder falls back to identity",
            get_file_ae (base, "identity;q=0"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "wildcard q=0 falls back to identity",
            get_file_ae (base, "*;q=0"),
            expected = [BODY, "Vary: Accept-Encoding"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "acceptable encoder wins over identity;q=0",
            get_file_ae (base, "gzip, identity;q=0"),
            expected = "Content-Encoding: gzip",
            forbidden = BODY))
        self.Add (TestEntry (
            "rule without encoders ignores identity;q=0",
            get_file_ae ("/%s/file.txt" % DIR_NONE, "identity;q=0"),
            expected = BODY,
            forbidden = ["Content-Encoding", "Vary: Accept-Encoding"]))

    def JustBefore (self, www):
        self.Empty ()
        self._add_tests ()

    def Precondition (self):
        return HAVE_ZLIB

    def Prepare (self, www):
        for name in (DIR, DIR_FORB, DIR_DEFL, DIR_NONE):
            d = self.Mkdir (www, name)
            self.WriteFile (d, "file.txt", 0o444, BODY)
