# -*- coding: utf-8 -*-

import os
import re
import shutil
import subprocess
import tempfile

from base import *
from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS,
                  CHEROKEE_THEMES, HAVE_ZLIB)
from tls_helpers import LocalServer
import media_helpers

VSERVER = """
vserver!1!rule!3640!match = directory
vserver!1!rule!3640!match!directory = /media364
vserver!1!rule!3640!handler = streaming

vserver!1!rule!3641!match = directory
vserver!1!rule!3641!match!directory = /plain364
vserver!1!rule!3641!handler = file

vserver!1!rule!3642!match = directory
vserver!1!rule!3642!match!directory = /media364-norate
vserver!1!rule!3642!handler = streaming
vserver!1!rule!3642!handler!rate = 0
"""

if HAVE_ZLIB:
    VSERVER += """
vserver!1!rule!3640!encoder!gzip = 1
vserver!1!rule!3641!encoder!gzip = 1
"""

EXIT_OK_ONCE = 2
TEXT = ("Random text follows: " + "0123456789" * 1024) * 2


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name            = "Streaming handler: configuration and encoding"
        self.proxy_suitable  = False
        self.private_server  = True

    def Precondition (self):
        return (media_helpers.plugin_available (CHEROKEE_MODS) and
                media_helpers.available())

    def _check (self, condition, message):
        if not condition:
            raise AssertionError (message)

    def _make_config (self, tmp, extra):
        www = os.path.join (tmp, "www")
        os.makedirs (www, exist_ok=True)
        cfg = os.path.join (tmp, "test.conf")
        with open (cfg, "w") as f:
            f.write (
                "server!bind!1!port = 1\n"
                "server!pid_file = %s\n"
                "server!module_dir = %s\n"
                "server!module_deps = %s\n"
                "server!themes_dir = %s\n"
                "vserver!1!nick = default\n"
                "vserver!1!document_root = %s\n"
                "vserver!1!rule!1!match = default\n"
                "vserver!1!rule!1!handler = common\n"
                "vserver!1!rule!3640!match = directory\n"
                "vserver!1!rule!3640!match!directory = /media364\n"
                "vserver!1!rule!3640!handler = streaming\n"
                "%s\n" %
                (os.path.join (tmp, "pid"),
                 os.path.abspath (CHEROKEE_MODS),
                 os.path.abspath (CHEROKEE_DEPS),
                 os.path.abspath (CHEROKEE_THEMES),
                 www, extra))
        return cfg

    def _run_config (self, extra):
        tmp = tempfile.mkdtemp (prefix="cherokee_stream_cfg_")
        try:
            cfg = self._make_config (tmp, extra)
            proc = subprocess.run (
                [os.path.abspath (CHEROKEE_PATH), "-C", cfg, "-t"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                universal_newlines=True)
            return proc.returncode, proc.stdout
        finally:
            shutil.rmtree (tmp, ignore_errors=True)

    def _expect_ok (self, extra, label):
        rc, out = self._run_config (extra)
        self._check (rc == EXIT_OK_ONCE,
                     "%s: -t rc=%s output=%s" % (label, rc, out[-500:]))

    def _expect_error (self, key, value):
        extra = "vserver!1!rule!3640!handler!%s = %s" % (key, value)
        rc, out = self._run_config (extra)
        self._check (rc != 0 and rc != EXIT_OK_ONCE,
                     "%s=%r unexpectedly accepted (rc=%s)" %
                     (key, value, rc))
        flat = " ".join (out.split ())
        self._check ("Invalid streaming '%s' value" % key in flat,
                     "%s=%r wrong error: %s" % (key, value, flat[-500:]))

    def _wizard_config (self):
        here = os.path.dirname (os.path.abspath (__file__))
        path = os.path.join (os.path.dirname (here),
                             "admin", "wizards", "streaming.py")
        text = open (path, "r", encoding="utf-8").read ()
        match = re.search (r'^CONFIG\s*=\s*"""(.*?)"""', text,
                           re.S | re.M)
        ext = re.search (r"^EXTENSIONS\s*=\s*['\"]([^'\"]*)['\"]",
                         text, re.M)
        if not match or not ext:
            raise AssertionError ("cannot read the streaming wizard template")
        extensions = ext.group (1)
        rendered = match.group (1) % {
            "rule_pre": "vserver!1!rule!3641",
            "extensions": extensions,
        }
        return extensions, rendered

    def Run (self, host, port):
        # Configuration validation through -t.
        self._expect_ok ("", "defaults")
        self._expect_ok ("vserver!1!rule!3640!handler!rate = 1\n"
                         "vserver!1!rule!3640!handler!rate_factor = 1.0\n"
                         "vserver!1!rule!3640!handler!rate_boost = 0\n"
                         "vserver!1!rule!3640!handler!rate_cap = 0\n",
                         "lower bounds")
        self._expect_ok ("vserver!1!rule!3640!handler!rate_factor = 10.0\n"
                         "vserver!1!rule!3640!handler!rate_boost = 600\n"
                         "vserver!1!rule!3640!handler!rate_cap = 2147483647\n",
                         "upper bounds")
        self._expect_ok ("vserver!1!rule!3640!handler!rate = 0\n",
                         "rate disabled")

        for value in ("0.5", "0.99", "10.01", "abc", "1e1", "1e2", "-1"):
            self._expect_error ("rate_factor", value)
        for value in ("-1", "600.5", "601", "abc", "NaN", "1e2"):
            self._expect_error ("rate_boost", value)
        for value in ("-1", "2147483648", "99999999999", "abc", "1.5",
                      "+100"):
            self._expect_error ("rate_cap", value)
        for value in ("abc", "yes", "99999999999999999999"):
            self._expect_error ("rate", value)

        # The admin wizard template must produce a valid configuration.
        extensions, rendered = self._wizard_config ()
        self._check ("flv" not in extensions.split (","),
                     "streaming wizard still lists flv")
        for ext in ("mp4", "m4v", "m4a", "webm", "mkv", "ogg", "oga",
                    "opus", "flac", "wav", "aac", "mp3"):
            self._check (ext in extensions.split (","),
                         "streaming wizard lacks extension %s" % ext)
        self._expect_ok (rendered, "admin wizard template")

        # Encoding exclusion and HTTP behaviour on a live worker.
        with LocalServer (tls=self.is_ssl, extra_vserver=VSERVER) as server:
            if not server.wait_ready ():
                raise AssertionError ("streaming worker failed to start: %s" %
                                      server.output ()[-500:])
            www = os.path.join (server.tempdir, "www")
            paths = media_helpers.prepare_fixtures (
                self, www, "media364", ["test.mp4"])
            with open (paths["test.mp4"], "rb") as f:
                mp4 = f.read ()
            with open (os.path.join (www, "media364", "plain.txt"),
                       "wb") as f:
                f.write (TEXT.encode ("utf-8"))
            os.makedirs (os.path.join (www, "plain364"), exist_ok=True)
            with open (os.path.join (www, "plain364", "file.txt"),
                       "wb") as f:
                f.write (TEXT.encode ("utf-8"))

            req = lambda *a, **kw: media_helpers.request (
                self, server.host, server.port, *a, **kw)

            # Only the static file handler may encode, and only with zlib.
            st, h, b = req ("GET", "/plain364/file.txt",
                            {"Accept-Encoding": "gzip"})
            encoding = "gzip" if HAVE_ZLIB else None
            self._check (st == 200 and h.get ("content-encoding") == encoding,
                         "gzip control response: %d/%s" %
                         (st, h.get ("content-encoding")))
            if not HAVE_ZLIB:
                self._check (b == TEXT.encode (), "plain control body mismatch")

            for path, expected in (("/media364/test.mp4", mp4),
                                   ("/media364/plain.txt", TEXT.encode())):
                st, h, b = req ("GET", path, {"Accept-Encoding": "gzip"})
                self._check (st == 200,
                             "%s status %d" % (path, st))
                self._check ("content-encoding" not in h,
                             "%s was encoded: %s" %
                             (path, h.get ("content-encoding")))
                self._check (b == expected,
                             "%s body mismatch" % path)

            # ?start= is unknown and ignored.
            st, h, b = req ("GET", "/media364/test.mp4?start=100")
            self._check (st == 200 and b == mp4,
                         "?start= not ignored: %d/%d" % (st, len (b)))

            # rate=false is byte-identical to the file handler.
            os.makedirs (os.path.join (www, "media364-norate"),
                         exist_ok=True)
            for target in ("media364-norate", "plain364"):
                with open (os.path.join (www, target, "test.mp4"),
                           "wb") as f:
                    f.write (mp4)
            st1, h1, b1 = req ("GET", "/media364-norate/test.mp4")
            st2, h2, b2 = req ("GET", "/plain364/test.mp4")
            self._check (st1 == 200 and st2 == 200,
                         "rate=false parity status: %d/%d" % (st1, st2))
            self._check (b1 == b2,
                         "rate=false body differs from file handler")

        return 0
