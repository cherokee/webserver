#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Opt-in installed Admin end-to-end check.

Configures, builds and installs Cherokee in temporary out-of-tree build
directories, validates the installed Admin layout with and without
--disable-admin, and fetches the Admin UI from the installed
cherokee-admin front end. This builds the C server twice, so it is kept
outside the default `make check` probe set.
"""

import glob
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.dirname(os.path.dirname(HERE))

COMMON_CONFIGURE = [
    "--disable-pam",
    "--without-ldap",
    "--without-mysql",
    "--without-geoip",
    "--without-ffmpeg",
    "--without-libssl",
    "--enable-internal-pcre",
]


class CheckError(Exception):
    pass


def fail(message):
    raise CheckError(message)


def log(message):
    print(message, flush=True)


def run(command, cwd, env=None, capture=True):
    proc = subprocess.run(
        command, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None)
    if proc.returncode != 0:
        output = proc.stdout if capture else ""
        fail("command failed (%d): %s\n%s"
             % (proc.returncode, " ".join(command), (output or "")[-3000:]))
    return proc.stdout if capture else ""


def prepare_source(tmp):
    dest = os.path.join(tmp, "src")
    ignore = shutil.ignore_patterns(
        ".git", "autom4te.cache", "config.status", "config.log",
        "config.cache", "config.h", "stamp-h1", "Makefile", "libtool",
        ".libs", ".deps", "__pycache__", "*.o", "*.lo", "*.la", "*.a",
        "*.pyc", "*.pyo", "*.gmo")
    shutil.copytree(SRC_DIR, dest, ignore=ignore, symlinks=True)
    if not os.path.exists(os.path.join(dest, "configure")):
        log("generating configure in the temporary source tree")
        env = os.environ.copy()
        env["NO_CONFIGURE"] = "1"
        run(["sh", "autogen.sh", "--with-python=" + sys.executable],
            cwd=dest, env=env)
    return dest


def build_install(source, tmp, label, extra_args):
    builddir = os.path.join(tmp, "build-" + label)
    prefix = os.path.join(tmp, "prefix-" + label)
    os.makedirs(builddir)
    command = [
        os.path.join(source, "configure"),
        "--prefix=" + prefix,
        "--with-python=" + sys.executable,
    ] + COMMON_CONFIGURE + list(extra_args)
    log("configuring %s" % label)
    output = run(command, cwd=builddir)
    jobs = str(max(1, min(8, os.cpu_count() or 1)))
    log("building %s (-j%s)" % (label, jobs))
    run([os.environ.get("MAKE", "make"), "-j" + jobs], cwd=builddir)
    log("installing %s" % label)
    run([os.environ.get("MAKE", "make"), "install"], cwd=builddir)
    return prefix, output


def require(prefix, rel):
    path = os.path.join(prefix, rel)
    if not os.path.exists(path):
        fail("installed file is missing: %s" % rel)
    return path


def require_absent(prefix, rel):
    path = os.path.join(prefix, rel)
    if os.path.exists(path):
        fail("unexpected installed path: %s" % rel)


def require_glob(prefix, pattern):
    matches = glob.glob(os.path.join(prefix, pattern))
    if not matches:
        fail("no installed file matches: %s" % pattern)
    return matches[0]


def check_shebang(path):
    actual = open(path, encoding="utf-8").readline().rstrip("\n")
    expected = "#!" + sys.executable
    if actual != expected:
        fail("unexpected shebang in %s: %r (expected %r)"
             % (path, actual, expected))


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def check_admin_ui(prefix, tmp):
    admin = require(prefix, "sbin/cherokee-admin")
    sample = require(prefix, "share/cherokee/admin/cherokee.conf.sample")
    config = os.path.join(tmp, "admin.conf")
    shutil.copyfile(sample, config)
    os.chmod(config, 0o600)
    port = free_port()
    logfile = os.path.join(tmp, "admin-output.log")
    env = os.environ.copy()
    libdir = os.path.join(prefix, "lib")
    var = "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"
    env[var] = libdir + os.pathsep + env.get(var, "")
    with open(logfile, "w", encoding="utf-8") as logfh:
        proc = subprocess.Popen(
            [admin, "-u", "-C", config, "-p", str(port)],
            cwd=tmp, env=env, stdin=subprocess.DEVNULL, stdout=logfh,
            stderr=subprocess.STDOUT, start_new_session=True)
    try:
        url = None
        body = None
        deadline = time.monotonic() + 30
        last_error = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                output = open(logfile, encoding="utf-8", errors="replace").read()
                fail("cherokee-admin exited early (%d):\n%s"
                     % (proc.returncode, output[-3000:]))
            output = open(logfile, encoding="utf-8", errors="replace").read()
            match = re.search(r"URL:\s+(http://\S+)", output)
            if match:
                url = match.group(1)
                try:
                    with urllib.request.urlopen(url, timeout=3) as response:
                        status = response.status
                        body = response.read()
                    if status == 200 and b"<html" in body.lower():
                        return
                    last_error = "HTTP %s" % status
                except (urllib.error.URLError, OSError) as exc:
                    last_error = str(exc)
            time.sleep(0.25)
        output = open(logfile, encoding="utf-8", errors="replace").read()
        fail("Admin UI did not answer%s: %s\n%s"
             % (" at " + url if url else "", last_error or "timeout",
                output[-3000:]))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait(timeout=5)


def main():
    with tempfile.TemporaryDirectory(prefix="cherokee_admin_e2e_") as tmp:
        source = prepare_source(tmp)
        prefix, output = build_install(source, tmp, "default", [])
        log("checking default install layout")
        admin = require(prefix, "sbin/cherokee-admin")
        for rel in ("bin/cherokee-admin-launcher",
                    "bin/cherokee-macos-askpass",
                    "bin/CTK-run",
                    "share/cherokee/admin/server.py",
                    "share/cherokee/admin/upgrade_config.py",
                    "share/cherokee/admin/cherokee.conf.sample",
                    "share/cherokee/admin/performance.conf.sample",
                    "share/man/man1/cherokee-admin.1",
                    "share/man/man1/cherokee-admin-launcher.1"):
            require(prefix, rel)
        for rel in ("share/cherokee/admin/server.py",
                    "share/cherokee/admin/upgrade_config.py",
                    "bin/CTK-run",
                    "bin/cherokee-admin-launcher",
                    "bin/cherokee-macos-askpass"):
            path = require(prefix, rel)
            if not os.access(path, os.X_OK):
                fail("installed script is not executable: %s" % rel)
        for rel in ("share/cherokee/admin/server.py",
                    "share/cherokee/admin/upgrade_config.py",
                    "bin/CTK-run",
                    "bin/cherokee-admin-launcher"):
            check_shebang(require(prefix, rel))
        ctk_files = glob.glob(os.path.join(
            prefix, "share", "cherokee", "admin", "CTK", "CTK", "*.py"))
        if not ctk_files:
            fail("installed CTK package is missing")
        require_glob(prefix, "lib/cherokee/libplugin_admin.*")
        if "NLS support           yes" in output:
            require_glob(prefix, "share/locale/*/LC_MESSAGES/cherokee.mo")

        installed_upgrade = require(
            prefix, "share/cherokee/admin/upgrade_config.py")
        proc = subprocess.run([sys.executable, installed_upgrade],
                              capture_output=True, text=True, timeout=30)
        if proc.returncode == 0 or "Usage:" not in proc.stderr:
            fail("installed upgrade_config.py usage check failed: %s"
                 % proc.stderr)
        old_config = os.path.join(tmp, "old.conf")
        with open(old_config, "w", encoding="utf-8") as fh:
            fh.write("config!version = 001000007\n"
                     "vserver!1!rule!10!encoder!gzip = 1\n")
        proc = subprocess.run([sys.executable, installed_upgrade, old_config],
                              capture_output=True, text=True, timeout=30)
        if proc.returncode != 0 or "Upgraded" not in proc.stdout or \
           not os.path.exists(old_config + ".backup"):
            fail("installed upgrade_config.py upgrade failed: %s %s"
                 % (proc.stdout, proc.stderr))
        installed_ctk_run = require(prefix, "bin/CTK-run")
        proc = subprocess.run([sys.executable, installed_ctk_run, "--help"],
                              capture_output=True, text=True, timeout=30)
        if proc.returncode != 0 or "SCGI_PORT" not in proc.stdout:
            fail("installed CTK-run --help failed: %s" % proc.stderr)

        log("fetching the installed Admin UI")
        check_admin_ui(prefix, tmp)

        prefix_disabled, _ = build_install(
            source, tmp, "no-admin",
            ["--disable-admin", "--disable-nls", "--without-zlib"])
        log("checking --disable-admin install layout")
        for rel in ("sbin/cherokee-admin",
                    "bin/cherokee-admin-launcher",
                    "bin/cherokee-macos-askpass",
                    "bin/CTK-run",
                    "share/cherokee/admin",
                    "share/man/man1/cherokee-admin.1",
                    "share/man/man1/cherokee-admin-launcher.1",
                    "share/locale"):
            require_absent(prefix_disabled, rel)
        for rel in ("sbin/cherokee-worker",
                    "sbin/cherokee",
                    "etc/cherokee/cherokee.conf",
                    "share/doc/cherokee"):
            require(prefix_disabled, rel)
        require_glob(prefix_disabled, "lib/cherokee/libplugin_admin.*")
        if not glob.glob(os.path.join(
                prefix_disabled, "share", "doc", "cherokee", "*.html")):
            fail("general documentation HTML was not installed")

    log("Admin end-to-end checks passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CheckError as exc:
        print("FAIL: %s" % exc, file=sys.stderr)
        sys.exit(1)
