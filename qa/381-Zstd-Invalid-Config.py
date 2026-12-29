from base import *

from tls_helpers import LocalServer


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Invalid Zstandard encoder configuration"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return HAVE_ZSTD

    def Run (self, host, port):
        for value in ("1000", "-1000000", "fast"):
            vserver = (
                "vserver!1!rule!1!match = default\n"
                "vserver!1!rule!1!encoder!zstd = 1\n"
                "vserver!1!rule!1!encoder!zstd!level = %s\n" % value)
            rc, output = LocalServer (
                extra_vserver = vserver, tls = False).expect_failure ()
            if rc is None:
                return -1
            flat = " ".join (output.split ())
            if "Invalid Zstandard" not in flat:
                return -1
        return 0
