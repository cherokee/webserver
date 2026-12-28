from base import *

from io import BytesIO
from gzip import GzipFile

DIR    = "tiny_gzip371"
FILE   = "one.txt"
PAYLOAD = b"x"

CONF = """
vserver!1!rule!3710!match = directory
vserver!1!rule!3710!match!directory = /%(DIR)s
vserver!1!rule!3710!handler = file
vserver!1!rule!3710!encoder!gzip = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "GZip tiny body"
        self.request = ("GET /%(DIR)s/%(FILE)s HTTP/1.0\r\n" % (globals()) +
                        "Accept-Encoding: gzip\r\n")
        self.conf              = CONF
        self.expected_error    = 200
        self.expected_content  = ["Content-Encoding: gzip"]

    def Precondition (self):
        return HAVE_ZLIB

    def CustomTest (self):
        body_gz = self.reply[self.reply.find(b"\r\n\r\n") + 4:]
        try:
            body = GzipFile (fileobj = BytesIO (body_gz), mode = "r").read ()
        except Exception:
            return -1
        if body != PAYLOAD:
            return -1
        return 0

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        with open (os.path.join (d, FILE), "wb") as fh:
            fh.write (PAYLOAD)
        os.chmod (os.path.join (d, FILE), 0o444)
