from base import *
from util import *

DIR    = "brotli376"
FILE   = "payload.txt"
LINES  = 4096
PAYLOAD = "".join (
    "Brotli compression payload line %06d\n" % index
    for index in range (LINES)).encode ("utf-8")

CONF = """
vserver!1!rule!3760!match = directory
vserver!1!rule!3760!match!directory = /%(DIR)s
vserver!1!rule!3760!handler = file
vserver!1!rule!3760!encoder!brotli = 1
vserver!1!rule!3760!encoder!brotli!quality = 5
vserver!1!rule!3760!encoder!brotli!lgwin = 22
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Brotli encoding round trip"
        self.request = ("GET /%(DIR)s/%(FILE)s HTTP/1.0\r\n" % (globals()) +
                        "Accept-Encoding: br\r\n")
        self.conf               = CONF
        self.expected_error     = 200
        self.expected_content   = ["Content-Encoding: br",
                                   "Vary: Accept-Encoding"]
        self.forbidden_content  = ["Brotli compression payload"]

    def Precondition (self):
        return HAVE_BROTLI and brotli_decoder_available ()

    def CustomTest (self):
        body_br = self.reply[self.reply.find (b"\r\n\r\n") + 4:]
        try:
            body = brotli_decompress (body_br)
        except Exception:
            return -1
        return 0 if body == PAYLOAD else -1

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, FILE)
        with open (path, "wb") as fh:
            fh.write (PAYLOAD)
        os.chmod (path, 0o444)
