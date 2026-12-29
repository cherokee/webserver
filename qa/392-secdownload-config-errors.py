from base import *

from tls_helpers import LocalServer

import shutil
import tempfile

RULE = "vserver!1!rule!3920"

CONF_HEAD = """
%s!match = directory
%s!match!directory = /secdl392
%s!handler = secdownload
%s!document_root = %%s
""" % (RULE, RULE, RULE, RULE)

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Secure Download: configuration errors"
        self.private_server = True
        self.proxy_suitable = False

    def _fails (self, workdir, extra, needles):
        vserver = (CONF_HEAD % workdir) + "\n" + extra + "\n"
        srv     = LocalServer (tls=False, extra_vserver=vserver)
        rc, out = srv.expect_failure ()
        if (rc is None) or (rc == 0):
            return False

        flat = " ".join (out.split ())
        for needle in needles:
            if " ".join (needle.split ()) not in flat:
                return False
        return True

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_secdl_")
        try:
            secret = "%s!handler!secret = topsecret\n" % RULE

            # Missing secret.
            if not self._fails (workdir, "", ["needs a secret"]):
                return -1

            # Invalid max_lifetime values. 4294967296 catches an
            # overflow in 32-bit unsigned long builds.
            for value in ("-5", "abc", "12.5", "2147483648", "4294967296"):
                if not self._fails (workdir,
                                    secret + "%s!handler!max_lifetime = %s\n" % (RULE, value),
                                    ["max_lifetime", "non-negative"]):
                    return -1
        finally:
            shutil.rmtree (workdir, ignore_errors=True)

        return 0
