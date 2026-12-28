from base import *

from tls_helpers import LocalServer


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Invalid encoder compression level"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return HAVE_ZLIB

    def Run (self, host, port):
        cases = [
            ("gzip", "10"),
            ("gzip", "-1"),
            ("gzip", "not-a-number"),
            ("deflate", "10"),
        ]
        for codec, value in cases:
            vserver = (
                "vserver!1!rule!1!match = default\n"
                "vserver!1!rule!1!encoder!%s = 1\n"
                "vserver!1!rule!1!encoder!%s!compression_level = %s\n"
                % (codec, codec, value))
            rc, output = LocalServer (
                extra_vserver = vserver, tls = False).expect_failure ()
            if rc is None:
                return -1
            if "Invalid compression level" not in output:
                return -1
        return 0
