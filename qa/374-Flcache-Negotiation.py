import itertools
from base import *

DIR     = "flcache-negotiation374"
CONTENT = "Front-line cache negotiation body"

CONF = """
vserver!1!rule!3740!match = directory
vserver!1!rule!3740!match!directory = /%(DIR)s
vserver!1!rule!3740!handler = file
vserver!1!rule!3740!flcache = 1
vserver!1!rule!3740!flcache!policy = all_but_forbidden
vserver!1!rule!3740!encoder!gzip = 1
vserver!1!rule!3740!encoder!deflate = 1
""" % (globals())


def _one_vary (reply):
    return 0 if reply.lower ().count (b"vary: accept-encoding") == 1 else -1


class TestEntry (TestBase):
    def __init__ (self, filename, request, error = 200,
                  expected = None, forbidden = None, check = None):
        TestBase.__init__ (self, __file__)
        self.request           = request
        self.expected_error    = error
        self.expected_content  = expected
        self.forbidden_content = forbidden
        self._check            = check

    def CustomTest (self):
        if self._check is not None:
            return self._check (self.reply)
        return 0


def _req (path, ae, extra_lines = ""):
    req = "GET %s HTTP/1.0\r\nConnection: close\r\n" % path
    if ae is not None:
        req += "Accept-Encoding: %s\r\n" % ae
    req += extra_lines
    return req


class Test (TestCollection):
    counter = itertools.count()

    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Front-line cache variant negotiation"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def JustBefore (self, www):
        test_num = next (Test.counter)
        self.filename = "test374-id%s-test%s" % (id (self), test_num)
        self.WriteFile (self.local_dir, self.filename, 0o444, CONTENT)
        path = "/%s/%s" % (DIR, self.filename)

        self.Empty ()
        # Prime deflate, gzip and identity variants.  The identity variant
        # must be stored last: once it exists it is the fallback for any
        # request without a matching cached encoded variant.
        self.Add (TestEntry (
            self.filename, _req (path, "deflate"),
            expected = ["Content-Encoding: deflate", "Vary: Accept-Encoding",
                        "X-Cache: MISS"],
            forbidden = CONTENT,
            check = _one_vary))
        self.Add (TestEntry (
            self.filename, _req (path, "gzip"),
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding",
                        "X-Cache: MISS"],
            forbidden = CONTENT,
            check = _one_vary))
        self.Add (TestEntry (
            self.filename, _req (path, None),
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: MISS"],
            forbidden = "Content-Encoding",
            check = _one_vary))
        # Hits select the cached variant by the shared negotiator.
        self.Add (TestEntry (
            self.filename, _req (path, "gzip"),
            expected = ["Content-Encoding: gzip", "Vary: Accept-Encoding",
                        "X-Cache: HIT"],
            forbidden = CONTENT,
            check = _one_vary))
        self.Add (TestEntry (
            self.filename, _req (path, "gzip;q=0"),
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: HIT"],
            forbidden = "Content-Encoding",
            check = _one_vary))
        self.Add (TestEntry (
            self.filename, _req (path, "deflate, gzip"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "gzip;q=0.5, deflate;q=0.9"),
            expected = ["Content-Encoding: deflate", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "*"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "GZIP"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, " deflate , gzip "),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "x-gzip"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "x-deflate"),
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: HIT"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            self.filename, _req (path, "gz"),
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: HIT"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            self.filename, _req (path, None,
                extra_lines = "Accept-Encoding: gzip;q=0\r\n"
                              "Accept-Encoding: gzip\r\n"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        self.Add (TestEntry (
            self.filename, _req (path, "identity;q=0, gzip"),
            expected = ["Content-Encoding: gzip", "X-Cache: HIT"],
            forbidden = CONTENT))
        # Refusing identity with no acceptable cached variant still falls back
        # to the cached identity representation, matching live negotiation.
        self.Add (TestEntry (
            self.filename, _req (path, "identity;q=0"),
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: HIT"],
            forbidden = "Content-Encoding"))

    def JustAfter (self, www):
        fp = os.path.join (self.local_dir, self.filename)
        os.unlink (fp)
        self.filename = None

    def Prepare (self, www):
        self.local_dir = self.Mkdir (www, DIR)

    def Precondition (self):
        return HAVE_ZLIB and not self.is_ssl
