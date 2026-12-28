from base import *
from util import *

DIR  = "range_gzip"
FILE = "file.txt"

MAGIC = ("Range payload line: " + str_random (8 * 1024)).encode("utf-8")

CONF = """
vserver!1!rule!3650!match = directory
vserver!1!rule!3650!match!directory = /%(DIR)s
vserver!1!rule!3650!handler = file
vserver!1!rule!3650!encoder!gzip = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Range response bypasses gzip"
        self.request = ("GET /%(DIR)s/%(FILE)s HTTP/1.0\r\n" % (globals()) +
                        "Accept-Encoding: gzip\r\n" +
                        "Range: bytes=0-99\r\n")
        self.conf               = CONF
        self.expected_error     = 206
        self.expected_content   = [
            "Content-Range: bytes 0-99/",
            "Content-Length: 100",
            MAGIC[:100],
        ]
        self.forbidden_content  = [
            "Content-Encoding",
            "Vary: Accept-Encoding",
            MAGIC[100:200],
        ]

    def Precondition (self):
        return HAVE_ZLIB

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        with open (os.path.join (d, FILE), "wb") as fh:
            fh.write (MAGIC)
        os.chmod (os.path.join (d, FILE), 0o444)
