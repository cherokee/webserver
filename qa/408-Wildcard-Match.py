from base import *

DIR         = "wildcard408"
FILENAME    = "host408.txt"
MAGIC       = "Virtual server matched by wildcard"

HIDDEN = ["wild1", "partA", "starz", "starXYZz", "cAt"]
FILES  = ["wild", "wildTwo", "part", "partBXY", "star", "starZZ", "ct",
          "catch", "other"]

CONF = """
vserver!1!rule!4080!match = directory
vserver!1!rule!4080!match!directory = /%(dir)s
vserver!1!rule!4080!handler = common
vserver!1!rule!4080!handler!hidden_files = wild?,part?,star*z,c?t

vserver!4081!nick = wildcard_408_host
vserver!4081!document_root = %(host_dir)s
vserver!4081!match = wildcard
vserver!4081!match!domain!1 = wildcard408?.test
vserver!4081!match!domain!2 = *.wild408?.test
vserver!4081!rule!1!match = default
vserver!4081!rule!1!handler = file
"""


class DirlistEntry (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name              = "Wildcard match: dirlist patterns"
        self.request           = "GET /%s/ HTTP/1.0\r\n" % (DIR)
        self.expected_error    = 200
        self.expected_content  = FILES
        self.forbidden_content = HIDDEN


class HostEntry (TestBase):
    def __init__ (self, host, error, magic = None):
        TestBase.__init__ (self, __file__)
        self.name             = "Wildcard match: host %s" % (host)
        self.request          = "GET /%s HTTP/1.0\r\n" % (FILENAME) +\
                                "Host: %s\r\n" % (host)
        self.expected_error   = error
        if magic is not None:
            self.expected_content = magic


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name = "Wildcard match edge cases"

    def JustBefore (self, www):
        self.Empty()

        # Dirlist patterns cover '?', '*' and pattern exhaustion
        self.Add (DirlistEntry ())

        # Host wildcard matching is case-insensitive too
        self.Add (HostEntry ("WILDCARD4081.TEST", 200, MAGIC))
        self.Add (HostEntry ("a.b.WILD4089.TEST", 200, MAGIC))
        self.Add (HostEntry ("foo.WILD4080.test", 200, MAGIC))

        # Patterns that run out before the text, or need more characters
        self.Add (HostEntry ("wildcard40812.test", 404))
        self.Add (HostEntry ("wildcard408.test", 404))
        self.Add (HostEntry ("wild4089.test", 404))
        self.Add (HostEntry ("foo.wild408.test", 404))
        self.Add (HostEntry ("foo.wild40812.test", 404))

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        for t in HIDDEN + FILES:
            self.WriteFile (d, t, 0o444)

        host_dir = self.Mkdir (www, "wildcard408_host")
        self.WriteFile (host_dir, FILENAME, 0o444, MAGIC)

        self.conf = CONF % ({'dir': DIR, 'host_dir': host_dir})
