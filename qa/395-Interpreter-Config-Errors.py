from base import *

from tls_helpers import LocalServer


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Interpreter source command validation"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        cases = [
            ("/bin/echo hello ; world",
             ["Invalid interpreter command", "unsupported shell metacharacter"]),
            ("FOO=bar /bin/true",
             ["environment variables"]),
            ("'/bin/true",
             ["Invalid interpreter command", "unclosed quote"]),
            ("/bin/echo trailing\\",
             ["Invalid interpreter command", "trailing backslash"]),
            ("/no/such/interpreter",
             ["Could not find interpreter"]),
        ]

        for command, needles in cases:
            source = (
                "source!395!type = interpreter\n"
                "source!395!host = localhost:12345\n"
                "source!395!interpreter = %s\n"
                % (command))
            rc, output = LocalServer (
                extra_vserver = source, tls = False).expect_failure ()
            if rc is None:
                return -1
            flat = " ".join (output.split ())
            for needle in needles:
                if needle not in flat:
                    return -1
        return 0
