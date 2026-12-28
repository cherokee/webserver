from base import *
from util import *

DIR    = "zstd380"
FILE   = "payload.txt"
LINES  = 4096
PAYLOAD = "".join (
    "Zstandard compression payload line %06d\n" % index
    for index in range (LINES)).encode ("utf-8")

CONF = """
vserver!1!rule!3800!match = directory
vserver!1!rule!3800!match!directory = /%(DIR)s
vserver!1!rule!3800!handler = file
vserver!1!rule!3800!encoder!zstd = 1
vserver!1!rule!3800!encoder!zstd!level = 3
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Zstandard encoding round trip"
        self.request = ("GET /%(DIR)s/%(FILE)s HTTP/1.0\r\n" % (globals()) +
                        "Accept-Encoding: zstd\r\n")
        self.conf               = CONF
        self.expected_error     = 200
        self.expected_content   = ["Content-Encoding: zstd",
                                   "Vary: Accept-Encoding"]
        self.forbidden_content  = ["Zstandard compression payload"]

    def Precondition (self):
        return HAVE_ZSTD and zstd_decoder_available ()

    def CustomTest (self):
        body_zstd = self.reply[self.reply.find (b"\r\n\r\n") + 4:]
        try:
            body = zstd_decompress (body_zstd)
        except Exception:
            return -1
        return 0 if body == PAYLOAD else -1

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, FILE)
        with open (path, "wb") as fh:
            fh.write (PAYLOAD)
        os.chmod (path, 0o444)
