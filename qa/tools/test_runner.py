#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Self-test for qa/run-tests.py shared-configuration skipping.

A test whose Precondition() is false must not contribute its CONF block
to the shared server configuration.  This tool runs the real QA runner
against two temporary tests: one normal test that needs the shared
server, and one skipped test whose CONF fragment would fail configuration
loading if it were included.  The run succeeds only when the skipped
CONF is omitted and the shared server serves the normal test.

Run it directly or through `make test-tools` from the QA directory.
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile

TOOL_DIR      = os.path.dirname (os.path.abspath (__file__))
QA_SOURCE_DIR = os.path.dirname (TOOL_DIR)
QA_DIR        = os.environ.get ("CHEROKEE_QA_BUILD_DIR")

if not QA_DIR:
    for _candidate in (os.getcwd (), QA_SOURCE_DIR):
        if os.path.exists (os.path.join (_candidate, "conf.py")):
            QA_DIR = _candidate
            break
if not QA_DIR or not os.path.exists (os.path.join (QA_DIR, "conf.py")):
    sys.stderr.write ("ERROR: qa/conf.py is missing; configure and build "
                      "the tree first (or set CHEROKEE_QA_BUILD_DIR)\n")
    sys.exit (2)


def _free_port (exclude = ()):
    while True:
        sock = socket.socket ()
        try:
            sock.bind (("127.0.0.1", 0))
            port = sock.getsockname ()[1]
        finally:
            sock.close ()
        if port not in exclude:
            return port


def _kill_process_group (proc):
    if os.name != "posix":
        return
    try:
        os.killpg (proc.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        try:
            proc.kill ()
        except OSError:
            pass


def _write_tests (directory):
    good_conf = (
        "vserver!1!rule!9900!match = directory\n"
        "vserver!1!rule!9900!match!directory = /runner990\n"
        "vserver!1!rule!9900!handler = file\n")

    good = """from base import *

CONF = %r

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name             = "Runner shared server test"
        self.request          = "GET /runner990/file.txt HTTP/1.0\\r\\n"
        self.conf             = CONF
        self.expected_error   = 200
        self.expected_content = ["RUNNER990 OK"]

    def Prepare (self, www):
        d = self.Mkdir (www, "runner990")
        self.WriteFile (d, "file.txt", 0o444, "RUNNER990 OK\\n")
""" % good_conf

    skipped = """from base import *

CONF = \"\"\"
vserver!1!rule!9901!match = header
vserver!1!rule!9901!match!header = X-Unknown-Runner-Header
vserver!1!rule!9901!match!match = never
vserver!1!rule!9901!handler = file
\"\"\"

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Runner skipped CONF test"
        self.conf = CONF

    def Precondition (self):
        return False
"""

    good_path = os.path.join (directory, "990-runner-good.py")
    skip_path = os.path.join (directory, "991-runner-skip.py")
    with open (good_path, "w", encoding = "utf-8") as fh:
        fh.write (good)
    with open (skip_path, "w", encoding = "utf-8") as fh:
        fh.write (skipped)
    return good_path, skip_path


def _make_conf (directory):
    path = os.path.join (QA_DIR, "conf.py")
    with open (path, "r", encoding = "utf-8") as fh:
        text = fh.read ()
    lines = []
    port = _free_port ()
    port_tls = _free_port ((port,))
    for line in text.splitlines ():
        stripped = line.strip ()
        if stripped.startswith ("PORT ") or stripped.startswith ("PORT="):
            line = "PORT = %d" % port
        elif (stripped.startswith ("PORT_TLS ") or
              stripped.startswith ("PORT_TLS=")):
            line = "PORT_TLS = %d" % port_tls
        lines.append (line)
    out = os.path.join (directory, "conf.py")
    with open (out, "w", encoding = "utf-8") as fh:
        fh.write ("\n".join (lines) + "\n")
    return out


def main ():
    work = tempfile.mkdtemp (prefix = "cherokee_runner_test_")
    try:
        _make_conf (work)
        good, skipped = _write_tests (work)

        env = os.environ.copy ()
        env["CHEROKEE_QA_BUILD_DIR"] = work
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cmd = [sys.executable, "-B",
               os.path.join (QA_SOURCE_DIR, "run-tests.py"),
               "-r1", "-T2", good, skipped]
        proc = subprocess.Popen (
            cmd, cwd = work, env = env, stdout = subprocess.PIPE,
            stderr = subprocess.STDOUT, text = True, start_new_session = True)
        try:
            output, _ = proc.communicate (timeout = 90)
        except subprocess.TimeoutExpired:
            _kill_process_group (proc)
            output, _ = proc.communicate ()
            sys.stderr.write ("ERROR: runner self-test timed out\n")
            sys.stderr.write (output)
            return 1

        if proc.returncode != 0:
            sys.stderr.write ("ERROR: runner self-test failed (rc=%d)\n"
                              % proc.returncode)
            sys.stderr.write (output)
            return 1
        if "Skipped tests: 1" not in output:
            sys.stderr.write ("ERROR: skipped test was not counted\n")
            sys.stderr.write (output)
            return 1
        if "Runner shared server test" not in output:
            sys.stderr.write ("ERROR: shared server test did not run\n")
            sys.stderr.write (output)
            return 1
        return 0
    finally:
        shutil.rmtree (work, ignore_errors = True)


if __name__ == "__main__":
    sys.exit (main ())
