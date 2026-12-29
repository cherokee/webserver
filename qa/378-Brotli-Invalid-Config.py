from base import *

from tls_helpers import LocalServer


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Invalid Brotli encoder configuration"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return HAVE_BROTLI

    def Run (self, host, port):
        cases = [
            ("quality", "12"),
            ("quality", "-1"),
            ("quality", "high"),
            ("lgwin", "9"),
            ("lgwin", "25"),
        ]
        for key, value in cases:
            vserver = (
                "vserver!1!rule!1!match = default\n"
                "vserver!1!rule!1!encoder!brotli = 1\n"
                "vserver!1!rule!1!encoder!brotli!%s = %s\n"
                % (key, value))
            rc, output = LocalServer (
                extra_vserver = vserver, tls = False).expect_failure ()
            if rc is None:
                return -1
            flat = " ".join (output.split ())
            if "Invalid Brotli" not in flat:
                return -1
        return 0
