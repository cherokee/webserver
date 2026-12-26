from base import *

from tls_helpers import LocalServer, ticket_key_length

import os
import shutil
import subprocess
import tempfile

from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS,
                  CHEROKEE_THEMES, SSL_CERT_FILE, SSL_CERT_KEY_FILE)
import wrappers


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS ticket key configuration errors"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _fails (self, extra, needle):
        # The error writer wraps messages, so compare with normalized
        # whitespace.
        srv    = LocalServer (extra_server=extra)
        rc, out = srv.expect_failure ()
        flat = " ".join (out.split ())
        return ((rc is not None) and (rc != 0) and
                (" ".join (needle.split ()) in flat))

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_tickets_")
        run     = None
        try:
            key_len = ticket_key_length (workdir)

            # Missing file without ticket_key_generate.
            missing = os.path.join (workdir, "missing.key")
            if not self._fails ("server!tls!ticket_key_file = %s\n" % missing,
                                "the file does not exist"):
                return -1

            # Wrong size.
            short = os.path.join (workdir, "short.key")
            with open (short, "wb") as f:
                f.write (b"x" * (key_len - 1))
            if not self._fails ("server!tls!ticket_key_file = %s\n" % short,
                                "expected %d bytes" % key_len):
                return -1

            # Not a regular file: a directory.
            if not self._fails ("server!tls!ticket_key_file = %s\n" % workdir,
                                "not a regular file"):
                return -1

            # A FIFO is rejected instead of blocking startup.
            fifo = os.path.join (workdir, "fifo.key")
            try:
                os.mkfifo (fifo)
            except (AttributeError, OSError):
                pass
            else:
                if not self._fails ("server!tls!ticket_key_file = %s\n" % fifo,
                                    "not a regular file"):
                    return -1

            # ticket_key_generate requires a path.
            if not self._fails ("server!tls!ticket_key_generate = 1\n",
                                "ticket_key_generate requires ticket_key_file"):
                return -1

            # Generating never overwrites an existing (broken) file.
            broken = os.path.join (workdir, "broken.key")
            with open (broken, "wb") as f:
                f.write (b"short")
            if not self._fails ("server!tls!ticket_key_file = %s\n"
                                "server!tls!ticket_key_generate = 1\n" % broken,
                                "expected %d bytes" % key_len):
                return -1
            with open (broken, "rb") as f:
                if f.read () != b"short":
                    return -1

            # Invalid session timeout values.
            if not self._fails ("server!tls!session_timeout = 0\n",
                                "Invalid TLS session timeout"):
                return -1
            if not self._fails ("server!tls!session_timeout = forever\n",
                                "Invalid TLS session timeout"):
                return -1

            # Testing the configuration has no side effects: -t accepts a
            # missing generated key file and creates nothing.
            probe = os.path.join (workdir, "testing.key")
            cfg   = os.path.join (workdir, "test.conf")
            with open (cfg, "w") as f:
                f.write ("server!bind!1!port = 1\n"
                         "server!pid_file = %s\n"
                         "server!module_dir = %s\n"
                         "server!module_deps = %s\n"
                         "server!themes_dir = %s\n"
                         "server!tls = libssl\n"
                         "server!tls!ticket_key_file = %s\n"
                         "server!tls!ticket_key_generate = 1\n"
                         "vserver!1!nick = default\n"
                         "vserver!1!document_root = %s\n"
                         "vserver!1!ssl_certificate_file = %s\n"
                         "vserver!1!ssl_certificate_key_file = %s\n"
                         "vserver!1!rule!1!match = default\n"
                         "vserver!1!rule!1!handler = common\n"
                         % (os.path.join (workdir, "pid"),
                            os.path.abspath (CHEROKEE_MODS),
                            os.path.abspath (CHEROKEE_DEPS),
                            os.path.abspath (CHEROKEE_THEMES),
                            probe, workdir, SSL_CERT_FILE, SSL_CERT_KEY_FILE))

            # A worker in test mode exits with EXIT_OK_ONCE (2).
            wrapper = wrappers.active_wrapper ()
            cmd     = [os.path.abspath (CHEROKEE_PATH), "-C", cfg, "-t"]
            env     = None
            if wrapper is not None:
                run = wrapper.wrap (cmd, log_dir=workdir, tag="testmode")
                cmd = run.argv
                env = run.environment ()
            proc = subprocess.run (
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=env, timeout=wrappers.scale_timeout (10))
            out = proc.stdout.decode ("utf-8", "replace")
            if proc.returncode not in (0, 2):
                return -1
            if "Test on" not in out or "OK" not in out:
                return -1
            if os.path.exists (probe):
                return -1
        finally:
            errors = run.errors () if run is not None else []
            if not errors:
                shutil.rmtree (workdir, ignore_errors=True)
        if errors:
            raise wrappers.WrapperError (
                "Wrapper reported errors in test mode:\n" +
                "\n".join ("  " + entry for entry in errors) +
                "\nLogs retained in %s" % workdir)

        return 0
