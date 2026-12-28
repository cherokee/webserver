import itertools
from base import *
from util import *

DIR     = "zstd-flcache383"
CONTENT = "Zstandard front-line cache body"

CONF = """
vserver!1!rule!3830!match = directory
vserver!1!rule!3830!match!directory = /%(DIR)s
vserver!1!rule!3830!handler = file
vserver!1!rule!3830!flcache = 1
vserver!1!rule!3830!flcache!policy = all_but_forbidden
vserver!1!rule!3830!encoder!zstd = 1
""" % (globals())


class TestEntry (TestBase):
    def __init__ (self, request, expected = None, forbidden = None):
        TestBase.__init__ (self, __file__)
        self.request           = request
        self.expected_error    = 200
        self.expected_content  = expected
        self.forbidden_content = forbidden


class Test (TestCollection):
    counter = itertools.count()

    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Zstandard front-line cache variants"
        self.conf           = CONF
        self.proxy_suitable = False
        self.delay          = 1

    def JustBefore (self, www):
        test_num = next (Test.counter)
        self.filename = "test383-id%s-test%s" % (id (self), test_num)
        self.WriteFile (self.local_dir, self.filename, 0o444, CONTENT)
        path = "/%s/%s" % (DIR, self.filename)

        self.Empty ()
        self.Add (TestEntry (
            "GET %s HTTP/1.0\r\nConnection: close\r\nAccept-Encoding: zstd\r\n" % path,
            expected = ["Content-Encoding: zstd", "Vary: Accept-Encoding",
                        "X-Cache: MISS"]))
        self.Add (TestEntry (
            "GET %s HTTP/1.0\r\nConnection: close\r\n" % path,
            expected = [CONTENT, "Vary: Accept-Encoding", "X-Cache: MISS"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "GET %s HTTP/1.0\r\nConnection: close\r\nAccept-Encoding: zstd\r\n" % path,
            expected = ["Content-Encoding: zstd", "X-Cache: HIT"]))
        self.Add (TestEntry (
            "GET %s HTTP/1.0\r\nConnection: close\r\nAccept-Encoding: zstd;q=0\r\n" % path,
            expected = [CONTENT, "X-Cache: HIT"],
            forbidden = "Content-Encoding"))
        self.Add (TestEntry (
            "GET %s HTTP/1.0\r\nConnection: close\r\nAccept-Encoding: *\r\n" % path,
            expected = ["Content-Encoding: zstd", "X-Cache: HIT"]))

    def JustAfter (self, www):
        fp = os.path.join (self.local_dir, self.filename)
        os.unlink (fp)
        self.filename = None

    def Prepare (self, www):
        self.local_dir = self.Mkdir (www, DIR)

    def Precondition (self):
        return HAVE_ZSTD and zstd_decoder_available () and not self.is_ssl
