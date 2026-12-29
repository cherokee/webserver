from base import *
from util import *

import os
import wave

DIR  = "stream385"
FILE = "tone.wav"

CONF = """
vserver!1!rule!3850!match = directory
vserver!1!rule!3850!match!directory = /%(DIR)s
vserver!1!rule!3850!handler = streaming
vserver!1!rule!3850!encoder!gzip = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Streaming handler bypasses response encoding"
        self.request        = ("GET /%(DIR)s/%(FILE)s HTTP/1.0\r\n" % (globals()) +
                               "Accept-Encoding: gzip\r\n")
        self.conf           = CONF
        self.expected_error = 200
        self.forbidden_content = ["Content-Encoding", "Vary: Accept-Encoding"]
        self.wav            = None

    def Precondition (self):
        return HAVE_ZLIB and cherokee_has_plugin ("streaming")

    def CustomTest (self):
        body = self.reply[self.reply.find (b"\r\n\r\n") + 4:]
        if body != self.wav:
            return -1
        return 0

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        path = os.path.join (d, FILE)
        frames = (b"\x00\x01\x02\x03" * 4000)
        with wave.open (path, "wb") as fh:
            fh.setnchannels (1)
            fh.setsampwidth (2)
            fh.setframerate (8000)
            fh.writeframes (frames)
        os.chmod (path, 0o444)
        with open (path, "rb") as fh:
            self.wav = fh.read ()
