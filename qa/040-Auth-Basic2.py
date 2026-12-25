from base import *
from base64 import b64encode

LOGIN="Aladdin"
PASSWD="open sesame"

CONF = """
vserver!1!rule!400!match = directory
vserver!1!rule!400!match!directory = /auth2
vserver!1!rule!400!match!final = 0
vserver!1!rule!400!auth = plain
vserver!1!rule!400!auth!methods = basic
vserver!1!rule!400!auth!realm = Test
vserver!1!rule!400!auth!passwdfile = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name             = "Auth basic II"
        self.request          = "GET /auth2/ HTTP/1.0\r\n" + \
                                "Authorization: Basic %s\r\n" % (b64encode(("%s:%s"%(LOGIN,PASSWD)).encode("utf-8")).decode("ascii"))
        self.expected_error   = 200

    def Prepare (self, www):
        d = self.Mkdir (www, "auth2")
        self.WriteFile (d, "passwd", 0o444, '%s:%s\n' %(LOGIN,PASSWD))

        self.conf = CONF % (d+"/passwd")
