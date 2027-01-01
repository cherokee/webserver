from base import *

import importlib.util
import os
import subprocess
import sys
import tempfile
import types

from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS, CHEROKEE_THEMES)


def load_admin_util ():
    root = os.path.dirname (BASE_DIR)
    path = os.path.join (root, "admin", "util.py")

    fake_ctk = types.ModuleType ("CTK")
    fake_ctk.__path__ = []
    fake_i18n = types.ModuleType ("CTK.i18n")
    fake_i18n._ = lambda text: text
    fake_i18n.N_ = lambda text: text
    fake_ctk.i18n = fake_i18n
    old = sys.modules.get ("CTK")
    old_i18n = sys.modules.get ("CTK.i18n")
    sys.modules["CTK"] = fake_ctk
    sys.modules["CTK.i18n"] = fake_i18n
    try:
        spec = importlib.util.spec_from_file_location ("cherokee_admin_util", path)
        mod = importlib.util.module_from_spec (spec)
        spec.loader.exec_module (mod)
        return mod
    finally:
        if old is None:
            sys.modules.pop ("CTK", None)
        else:
            sys.modules["CTK"] = old
        if old_i18n is None:
            sys.modules.pop ("CTK.i18n", None)
        else:
            sys.modules["CTK.i18n"] = old_i18n


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Admin interpreter quoting and C parser agreement"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        util = load_admin_util ()
        python_bin = look_for_python ()

        valid = [
            [python_bin],
            [python_bin, "arg with space", "arg'quote", 'arg"double'],
            [python_bin, "", "$(touch /tmp/no_shell_should_run)", ";not-a-command"],
            [python_bin, "back\\slash", "double\\\"quote", "double\\\\slash"],
        ]

        for argv in valid:
            parsed = util.parse_command_line (
                " ".join (util.quote_command_arg (a) for a in argv))
            if parsed != argv:
                return -1

            if util.first_command_arg (
                    " ".join (util.quote_command_arg (a) for a in argv)) != argv[0]:
                return -1

        invalid = [
            "/bin/echo hello ; bad",
            "'/bin/echo",
            "/bin/echo trailing\\",
            "FOO=bar /bin/true",
        ]
        for command in invalid:
            try:
                util.first_command_arg (command)
            except util.CommandLineError:
                pass
            else:
                return -1

        tmp = tempfile.NamedTemporaryFile (mode="w", delete=False)
        cfg = (
            "server!pid_file = %s.pid\n"
            "server!module_dir = %s\n"
            "server!module_deps = %s\n"
            "server!themes_dir = %s\n"
            "server!bind!1!port = 39700\n"
            "vserver!1!nick = default\n"
            "vserver!1!document_root = /tmp\n"
            "vserver!1!rule!1!match = default\n"
            "vserver!1!rule!1!handler = common\n"
            "source!397!type = interpreter\n"
            "source!397!host = 127.0.0.1:39701\n"
            "source!397!interpreter = %s\n"
            % (tmp.name, CHEROKEE_MODS, CHEROKEE_DEPS, CHEROKEE_THEMES,
               " ".join (util.quote_command_arg (a) for a in valid[1])))
        tmp.write (cfg)
        tmp.close ()

        try:
            proc = subprocess.run ([os.path.abspath (CHEROKEE_PATH), "-t", "-C", tmp.name],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if b"OK" not in proc.stdout or b"Failed" in proc.stdout:
                return -1

            for bad in invalid:
                with open (tmp.name, "w") as fh:
                    fh.write (
                        "server!pid_file = %s.pid\n"
                        "server!module_dir = %s\n"
                        "server!module_deps = %s\n"
                        "server!themes_dir = %s\n"
                        "server!bind!1!port = 39700\n"
                        "vserver!1!nick = default\n"
                        "vserver!1!document_root = /tmp\n"
                        "vserver!1!rule!1!match = default\n"
                        "vserver!1!rule!1!handler = common\n"
                        "source!397!type = interpreter\n"
                        "source!397!host = 127.0.0.1:39701\n"
                        "source!397!interpreter = %s\n"
                        % (tmp.name, CHEROKEE_MODS, CHEROKEE_DEPS, CHEROKEE_THEMES, bad))
                proc = subprocess.run ([os.path.abspath (CHEROKEE_PATH), "-t", "-C", tmp.name],
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                if b"OK" in proc.stdout and b"Failed" not in proc.stdout:
                    return -1
        finally:
            for suffix in ("", ".pid"):
                try:
                    os.unlink (tmp.name + suffix)
                except OSError:
                    pass

        return 0
