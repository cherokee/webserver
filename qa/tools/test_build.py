#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Lightweight configure and build-system regression checks.

This tool does not start a server. It runs a few out-of-tree configure
invocations in temporary directories against the configured source tree
and checks the generated config.h and public headers. It is used by
`make check` (and `make test-tools`) so the configure option handling and
build-system fixes stay covered in both source checkouts and release
tarballs.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD_DIR = os.environ.get("CHEROKEE_BUILD_DIR") or SRC_DIR
CONFIGURE = os.path.join(SRC_DIR, "configure")
CONFIGURE_SOURCE = SRC_DIR

BASE_CONFIGURE_ARGS = [
    "--disable-nls",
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


def run_configure(builddir, extra_args=(), expect_success=True, env=None):
    configure = os.path.join(CONFIGURE_SOURCE, "configure")
    if not os.path.exists(configure):
        fail("configure script is missing: %s" % configure)
    cmd = [configure] + BASE_CONFIGURE_ARGS + list(extra_args)
    run_env = os.environ.copy()
    # The outer build may have selected an interpreter outside PATH.
    run_env["PYTHON"] = sys.executable
    if env:
        run_env.update(env)
    proc = subprocess.run(cmd, cwd=builddir, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, env=run_env)
    output = proc.stdout
    if expect_success and proc.returncode != 0:
        fail("configure %s failed (rc=%d):\n%s"
             % (" ".join(extra_args), proc.returncode, output[-2000:]))
    if not expect_success and proc.returncode == 0:
        fail("configure %s unexpectedly succeeded" % " ".join(extra_args))
    return proc.returncode, output


def read_config(builddir):
    path = os.path.join(builddir, "config.h")
    if not os.path.exists(path):
        fail("config.h was not generated in %s" % builddir)
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def find_compiler(candidates):
    for candidate in candidates:
        path = shutil.which(candidate)
        if path:
            return path
    return None


def supports_flag(compiler, flag):
    with tempfile.TemporaryDirectory(prefix="cherokee_cc_probe_") as tmp:
        src = os.path.join(tmp, "probe.c")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write("int main(void) { return 0; }\n")
        proc = subprocess.run([compiler, flag, "-c", src, "-o",
                               src + ".o"], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        return proc.returncode == 0


def compile_config_header(builddir):
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang", "gcc"])
    if not compiler:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_conf_compile_") as tmp:
        src = os.path.join(tmp, "config_test.c")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write('#include "config.h"\nint main(void) { return 0; }\n')
        proc = subprocess.run([compiler, "-std=c11", "-I", builddir, "-c",
                               src, "-o", src + ".o"],
                              stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail("config.h does not compile: %s" % proc.stdout.strip())


def test_configure_options():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_opt_") as tmp:
        builddir = os.path.join(tmp, "build")
        os.makedirs(builddir)
        tmpdir = os.path.join(tmp, 'tmp "dir\\name')
        os.makedirs(tmpdir)
        prefix = os.path.join(tmp, "prefix")
        _, output = run_configure(
            builddir,
            ["--disable-trace", "--disable-backtraces",
             "--with-tmpdir=" + tmpdir,
             "--prefix=" + prefix,
             "--with-wwwuser=www-data",
             "--with-wwwgroup=www-data"])
        config = read_config(builddir)

        if re.search(r"^#define TRACE_ENABLED\b", config, re.M):
            fail("TRACE_ENABLED is defined after --disable-trace")
        if re.search(r"^#define BACKTRACES_ENABLED\b", config, re.M):
            fail("BACKTRACES_ENABLED is defined after --disable-backtraces")
        if not re.search(r"^#define TMPDIR\b", config, re.M):
            fail("TMPDIR is missing from config.h")
        if "trace                 no" not in output:
            fail("configure summary does not report trace as disabled")
        if "backtracing           no" not in output:
            fail("configure summary does not report backtrace as disabled")
        if ("Installation dir      %s/bin" % prefix) not in output:
            fail("configure summary does not print the expanded bindir")
        escaped_tmpdir = tmpdir.replace("\\", "\\\\").replace("\"", "\\\"")
        if escaped_tmpdir not in config:
            fail("CHEROKEE_CONFIG_ARGS/TMPDIR quoting/escaping is wrong")
        compile_config_header(builddir)
        make = os.environ.get("MAKE") or shutil.which("make")
        if make:
            proc = subprocess.run([make, "add_user_group"], cwd=builddir,
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("make add_user_group failed with quoted configure "
                     "arguments: %s" % proc.stdout.strip())
            sample = open(os.path.join(builddir, "cherokee.conf.sample"),
                          encoding="utf-8").read()
            if "server!user = www-data" not in sample or \
               "server!group = www-data" not in sample:
                fail("add_user_group did not append configured user/group")
            if "mime!application/x-javascript!extensions = js,mjs" not in sample:
                fail("default configuration does not map .mjs to JavaScript")

        script = os.path.join(builddir, "cherokee-config")
        def run_config_script(*args):
            proc = subprocess.run(["sh", script] + list(args),
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("cherokee-config %s failed: %s"
                     % (" ".join(args), proc.stdout.strip()))
            return proc.stdout.strip()

        libs = run_config_script("--libs")
        static_before = run_config_script("--static", "--libs")
        static_after = run_config_script("--libs", "--static")
        static_only = run_config_script("--static")
        if static_before != static_after or static_before != static_only:
            fail("cherokee-config static output depends on option order")
        for output in (libs, static_before):
            positions = [output.find(lib) for lib in
                         ("-lcherokee-server", "-lcherokee-client",
                          "-lcherokee-base")]
            if any(pos < 0 for pos in positions) or \
               positions != sorted(positions):
                fail("unexpected cherokee-config link order: %s" % output)
        if not static_before.startswith(libs):
            fail("cherokee-config static output lacks normal library flags")

        # Check the generated pkg-config metadata as well, and use the
        # pkg-config tool when available.
        pc_path = os.path.join(builddir, "cherokee.pc")
        pc_text = open(pc_path, encoding="utf-8").read()
        if re.search(r"@[A-Za-z0-9_]+@", pc_text):
            fail("cherokee.pc contains unsubstituted placeholders")
        libs_match = re.search(r"^Libs: (.*)$", pc_text, re.M)
        if not libs_match:
            fail("cherokee.pc has no Libs line")
        pc_libs = libs_match.group(1).split()
        pc_positions = [pc_libs.index(lib) if lib in pc_libs else -1
                        for lib in ("-lcherokee-server",
                                    "-lcherokee-client",
                                    "-lcherokee-base")]
        if any(pos < 0 for pos in pc_positions) or \
           pc_positions != sorted(pc_positions):
            fail("cherokee.pc has wrong library order: %s"
                 % libs_match.group(1))
        if not re.search(r"^Libs\.private:", pc_text, re.M):
            fail("cherokee.pc has no Libs.private line")
        pkg_config = shutil.which("pkg-config")
        if pkg_config:
            pcdir = os.path.join(tmp, "pcdir")
            os.makedirs(pcdir)
            shutil.copyfile(pc_path, os.path.join(pcdir, "cherokee.pc"))
            pc_env = os.environ.copy()
            pc_env["PKG_CONFIG_PATH"] = pcdir
            pc_env["PKG_CONFIG_LIBDIR"] = pcdir
            proc = subprocess.run(
                [pkg_config, "--print-errors", "--libs", "cherokee"],
                env=pc_env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("pkg-config --libs cherokee failed: %s"
                     % proc.stdout.strip())
            proc = subprocess.run(
                [pkg_config, "--print-errors", "--libs", "--static",
                 "cherokee"], env=pc_env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("pkg-config --libs --static cherokee failed: %s"
                     % proc.stdout.strip())

        # QA tools must honor CHEROKEE_QA_BUILD_DIR when invoked from a
        # different working directory instead of relying on cwd for conf.py.
        foreign = os.path.join(tmp, "elsewhere")
        os.makedirs(foreign)
        qa_env = os.environ.copy()
        qa_env["CHEROKEE_QA_BUILD_DIR"] = os.path.join(builddir, "qa")
        qa_env["PYTHONDONTWRITEBYTECODE"] = "1"
        for script, expected in (
            (os.path.join(SRC_DIR, "qa", "run-tests.py"), "Usage:"),
            (os.path.join(SRC_DIR, "qa", "tools", "stability.py"),
             "usage:"),
        ):
            proc = subprocess.run(
                [sys.executable, "-B", script, "-h"], cwd=foreign,
                env=qa_env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            if "Traceback (most recent call last)" in proc.stdout or \
               expected not in proc.stdout:
                fail("%s failed from another directory with "
                     "CHEROKEE_QA_BUILD_DIR:\n%s"
                     % (os.path.basename(script), proc.stdout[-1000:]))


def check_admin_scripts(builddir, enabled):
    dest = os.path.join(builddir, "scripts")
    proc = subprocess.run(
        ["make", "-C", "cherokee", "install-binSCRIPTS",
         "DESTDIR=" + dest, "bindir=/bin"], cwd=builddir,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode:
        fail("could not stage installed scripts: %s" % proc.stdout)
    scripts = os.listdir(os.path.join(dest, "bin"))
    for script in ("cherokee-admin-launcher", "cherokee-macos-askpass"):
        if (script in scripts) != enabled:
            fail(f"unexpected script list with admin={enabled}: {scripts}")


def test_python_selection():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_python_") as tmp:
        # Exercise the actual version probe without requiring two Python
        # installations on every build host.
        old = os.path.join(tmp, "python3")
        with open(old, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n"
                     'test "$1" = -c || exit 1\n'
                     'exec %s -c "import sys; sys.version_info = (3, 13, 0); $2"\n'
                     % shlex.quote(sys.executable))
        os.chmod(old, 0o755)
        supported = os.path.join(tmp, "python3.14")
        os.symlink(sys.executable, supported)
        env = {"PATH": tmp + os.pathsep + os.environ["PATH"], "PYTHON": ""}

        rejected = os.path.join(tmp, "rejected")
        os.mkdir(rejected)
        _, output = run_configure(
            rejected, ["--disable-admin", "--with-python=" + old],
            expect_success=False, env=env)
        if "Python 3.14 or newer is required" not in output:
            fail("configure did not explain the Python minimum")

        spaced = os.path.join(tmp, "python 3.14")
        os.symlink(sys.executable, spaced)
        _, output = run_configure(
            rejected, ["--with-python=" + spaced], expect_success=False)
        if "Python interpreter path must not contain whitespace" not in output:
            fail("configure did not explain the interpreter path restriction")

        relative = os.path.join(tmp, "relative")
        os.mkdir(relative)
        interpreter = os.path.join(relative, "python")
        os.symlink(sys.executable, interpreter)
        run_configure(relative, ["--with-python=./python"])
        if f'#define PATH_PYTHON3 "{interpreter}"' not in read_config(relative):
            fail("relative interpreter path was not resolved in the build directory")
        check_admin_scripts(relative, True)

        builddir = os.path.join(tmp, "auto")
        os.mkdir(builddir)
        _, output = run_configure(builddir, ["--disable-admin"], env=env)
        if not re.search(r"^Admin support\s+no$", output, re.M):
            fail("--disable-admin did not disable the admin interface")
        check_admin_scripts(builddir, False)
        qa_dir = os.path.join(builddir, "qa")
        proc = subprocess.run(
            [old, "-c", "import conf"], cwd=qa_dir, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        if not proc.returncode or "QA requires Python 3.14" not in proc.stdout:
            fail("the QA runner did not reject Python 3.13: %s" % proc.stdout)

        # The runner takes precedence, with the configured interpreter
        # available when sys.executable is empty.
        probe = ("import sys; sys.path[:0] = sys.argv[1:]; "
                 "from util import look_for_python; "
                 "print(look_for_python()); sys.executable = ''; "
                 "print(look_for_python())")
        proc = subprocess.run(
            [sys.executable, "-B", "-c", probe, qa_dir, os.path.join(SRC_DIR, "qa")],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode or proc.stdout.splitlines() != [sys.executable, supported]:
            fail("unexpected QA interpreter selection: %s" % proc.stdout)


def test_admin_catalogs():
    if not shutil.which("msgfmt"):
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_build_catalogs_") as tmp:
        run_configure(tmp, ["--enable-nls"], env={"LINGUAS": "es"})
        # A normal build needs only msgfmt. Source updates are a separate
        # maintainer operation, even when the checkout has no .pot file.
        stage = os.path.join(tmp, "stage")
        proc = subprocess.run(
            ["make", "-C", "po/admin", "install-data", "DESTDIR=" + stage,
             "localedir=/locale", "XGETTEXT=false", "MSGMERGE=false"],
            cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode:
            fail("could not compile shipped translations: %s" % proc.stdout)
        catalogs = [name for name in os.listdir(os.path.join(tmp, "po", "admin"))
                    if name.endswith(".gmo")]
        if catalogs != ["es.gmo"]:
            fail("unexpected build-local catalogs: %s" % catalogs)
        installed = os.path.join(stage, "locale", "es", "LC_MESSAGES", "cherokee.mo")
        if not os.path.isfile(installed) or not os.path.getsize(installed):
            fail("Spanish Admin catalog was not installed")


def test_beta_version():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_beta_") as tmp:
        builddir = os.path.join(tmp, "build")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--enable-beta"])
        config = read_config(builddir)
        if not re.search(r"^Admin support\s+yes$", output, re.M):
            fail("the admin interface should be enabled by default")
        if f'#define PATH_PYTHON3 "{sys.executable}"' not in config:
            fail("the admin launcher does not use the build interpreter")
        for helper in ("admin/CTK/CTK-run", "admin/upgrade_config.py",
                       "cherokee/cherokee-admin-launcher"):
            with open(os.path.join(builddir, helper), encoding="utf-8") as script:
                if script.readline().rstrip() != "#!" + sys.executable:
                    fail(f"{helper} does not use the build interpreter")
                compile(script.read(), helper, "exec")

        match = re.search(r'^#define PACKAGE_PATCH_VERSION "([^"]*)"',
                          config, re.M)
        if not match:
            fail("PACKAGE_PATCH_VERSION is missing")
        if not re.match(r"^b[0-9]{8}_([0-9a-f]+|nogit)$", match.group(1)):
            fail("unexpected beta version: %s" % match.group(1))
        if not re.search(r'^#define PACKAGE_VERSION "[0-9]+\.[0-9]+\.[0-9]+b',
                         config, re.M):
            fail("PACKAGE_VERSION does not contain the beta suffix")
        if re.search(r"^#define VERSION\b", config, re.M):
            fail("config.h still defines VERSION")
        if "Beta release" not in output:
            fail("configure summary does not report the beta version")
        compile_config_header(builddir)


def test_invalid_options():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_bad_") as tmp:
        cases = [
            (["--with-tmpdir=no"], "not supported"),
            (["--disable-tmpdir"], "not supported"),
            (["--with-tmpdir=/nonexistent/cherokee-tmpdir"], "does not exist"),
            (['--with-wwwuser=bad"user'], "invalid characters"),
            (["--with-wwwgroup=bad group"], "invalid characters"),
        ]
        for index, (args, needle) in enumerate(cases):
            builddir = os.path.join(tmp, "build%d" % index)
            os.makedirs(builddir)
            _, output = run_configure(builddir, args, expect_success=False)
            if needle not in output:
                fail("configure %s did not report %r:\n%s"
                     % (" ".join(args), needle, output[-1000:]))


def write_fake_openssl(root, with_libs, compiler, ar):
    incdir = os.path.join(root, "include", "openssl")
    libdir = os.path.join(root, "lib")
    os.makedirs(incdir)
    os.makedirs(libdir)
    with open(os.path.join(incdir, "ssl.h"), "w", encoding="utf-8") as fh:
        fh.write("#ifndef FAKE_OPENSSL_SSL_H\n"
                 "#define FAKE_OPENSSL_SSL_H\n"
                 "#include <stddef.h>\n"
                 "typedef struct ssl_st SSL;\n"
                 "int SSL_accept(SSL *ssl);\n"
                 "void *CRYPTO_malloc(size_t num, const char *file, int line);\n"
                 "#endif\n")
    with open(os.path.join(incdir, "err.h"), "w", encoding="utf-8") as fh:
        fh.write("#ifndef FAKE_OPENSSL_ERR_H\n"
                 "#define FAKE_OPENSSL_ERR_H\n"
                 "#endif\n")
    with open(os.path.join(incdir, "opensslv.h"), "w", encoding="utf-8") as fh:
        fh.write("#ifndef FAKE_OPENSSL_OPENSSLV_H\n"
                 "#define FAKE_OPENSSL_OPENSSLV_H\n"
                 "#define OPENSSL_VERSION_NUMBER 0x30000000L\n"
                 "#endif\n")

    if with_libs:
        body = ("#include <openssl/ssl.h>\n"
                "int SSL_accept(SSL *ssl) { (void)ssl; return 0; }\n"
                "void *CRYPTO_malloc(size_t n, const char *f, int l)\n"
                "{ (void)n; (void)f; (void)l; return NULL; }\n")
    else:
        body = "static int fake_unused;\n"
    fake_c = os.path.join(root, "fake.c")
    fake_o = os.path.join(root, "fake.o")
    with open(fake_c, "w", encoding="utf-8") as fh:
        fh.write(body)
    proc = subprocess.run([compiler, "-c", fake_c, "-I",
                           os.path.join(root, "include"), "-o", fake_o],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    if proc.returncode != 0:
        fail("could not build fake OpenSSL object: %s" % proc.stdout.strip())
    for libname in ("libssl.a", "libcrypto.a"):
        proc = subprocess.run([ar, "rcs", os.path.join(libdir, libname),
                               fake_o], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail("could not create fake %s: %s"
                 % (libname, proc.stdout.strip()))


def test_openssl_probe():
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_build_ssl_") as tmp:
        # Headers without libraries must fail an explicit OpenSSL request,
        # even when optimization would otherwise discard the symbol uses.
        no_libs = os.path.join(tmp, "ssl-no-libs")
        write_fake_openssl(no_libs, False, compiler, ar)
        builddir = os.path.join(tmp, "build-no-libs")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-libssl=" + no_libs], expect_success=False)
        if "OpenSSL was requested" not in output:
            fail("configure accepted OpenSSL headers without libraries:\n%s"
                 % output[-1000:])

        # Valid libraries must be detected with optimization disabled, where
        # the probe's symbol references cannot be eliminated.
        with_libs = os.path.join(tmp, "ssl-with-libs")
        write_fake_openssl(with_libs, True, compiler, ar)
        builddir = os.path.join(tmp, "build-with-libs")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-libssl=" + with_libs],
            env={"CFLAGS": "-g -O0"})
        config = read_config(builddir)
        if not re.search(r"^#define HAVE_OPENSSL 1", config, re.M):
            fail("openSSL was not enabled with valid fake libraries")
        if "OpenSSL support       yes" not in output:
            fail("configure summary does not report OpenSSL support")
        makefile = open(os.path.join(builddir, "Makefile"),
                        encoding="utf-8").read()
        if ("LIBSSL_LIBS = -L%s/lib -lssl -lcrypto" % with_libs) \
                not in makefile:
            fail("LIBSSL_LIBS does not include the explicit library flags")


def prepare_configure_source():
    """Return a source directory configure can run against.

    Autoconf refuses to configure out of an already configured source
    directory, so an in-tree configured checkout is copied to a
    temporary source tree with build products and config.status omitted.
    """
    if not os.path.exists(os.path.join(SRC_DIR, "config.status")):
        return SRC_DIR, None
    tmp = tempfile.TemporaryDirectory(prefix="cherokee_build_src_")
    dest = os.path.join(tmp.name, "src")
    ignore = shutil.ignore_patterns(
        ".git", "autom4te.cache", "config.status", "config.log",
        "config.cache", "config.h", "stamp-h1", "Makefile",
        "libtool", ".libs", ".deps", "__pycache__", "*.o", "*.lo", "*.la",
        "*.a", "*.pyc", "*.pyo", "*.gmo")
    shutil.copytree(SRC_DIR, dest, ignore=ignore, symlinks=True)
    return dest, tmp


def test_static_modules():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_mod_") as tmp:
        # Exact selection: fcgi must not imply cgi, and repeated options
        # must accumulate.
        builddir = os.path.join(tmp, "select")
        os.makedirs(builddir)
        _, output = run_configure(builddir, [
            "--enable-static-module=file",
            "--enable-static-module=cgi",
            "--enable-static-module=fcgi",
        ])
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        for module in ("file", "cgi", "fcgi"):
            if "cherokee_%s_info" % module not in loader:
                fail("static module %s missing from loader" % module)
        if "Static modules        file cgi fcgi" not in output:
            fail("configure summary does not list repeated static modules")

        builddir = os.path.join(tmp, "fcgi_only")
        os.makedirs(builddir)
        run_configure(builddir, ["--enable-static-module=fcgi"])
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        if "cherokee_fcgi_info" not in loader:
            fail("static fcgi missing from loader")
        if "cherokee_cgi_info" in loader:
            fail("static fcgi also selected cgi")
        config_status = open(os.path.join(builddir, "config.status"),
                             encoding="utf-8").read()
        if 'S["STATIC_HANDLER_FCGI_TRUE"]=""' not in config_status or \
           'S["STATIC_HANDLER_CGI_FALSE"]=""' not in config_status or \
           'S["STATIC_HANDLER_CGI_TRUE"]="#"' not in config_status:
            fail("static fcgi/cgi conditionals are not exact")

        builddir = os.path.join(tmp, "all")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--enable-static-module=all"])
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        for module in ("file", "cgi", "fcgi", "common", "rrd"):
            if "cherokee_%s_info" % module not in loader:
                fail("static all missing module %s" % module)
        if "Static modules        all" not in output:
            fail("configure summary does not report static all")

        for index, (args, needle) in enumerate([
            (["--enable-static-module=bogus"], "unknown static module"),
            (["--enable-static-module=pam"], "not available"),
            (["--enable-static-module"], "requires a module name"),
        ]):
            builddir = os.path.join(tmp, "bad%d" % index)
            os.makedirs(builddir)
            _, output = run_configure(builddir, args, expect_success=False)
            if needle not in output:
                fail("configure %s did not report %r:\n%s"
                     % (" ".join(args), needle, output[-1000:]))



def installed_header_names():
    path = os.path.join(SRC_DIR, "cherokee", "Makefile.am")
    headers = []
    in_list = False
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh.read().splitlines():
            if not in_list:
                if not re.match(r"^libcherokeeinclude_HEADERS\s*=", line):
                    continue
                in_list = True
                rest = line.split("=", 1)[1]
            else:
                rest = line
            rest = rest.rstrip()
            continued = rest.endswith("\\")
            if continued:
                rest = rest[:-1]
            for token in rest.split():
                if token.endswith(".h") and not token.startswith("$"):
                    headers.append(token)
            if not continued:
                break
    if not headers:
        fail("could not read libcherokeeinclude_HEADERS")
    return headers


def test_public_headers():
    c_compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                                "gcc"])
    cxx = find_compiler([os.environ.get("CXX", "c++"), "clang++", "g++"])
    if not c_compiler and not cxx:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_header_") as tmp:
        incroot = os.path.join(tmp, "include")
        incdir = os.path.join(incroot, "cherokee")
        os.makedirs(incdir)

        # Stage the installed header closure plus the generated public
        # config and error definitions, just as make install lays them out.
        public_config = os.path.join(BUILD_DIR, "cherokee",
                                     "cherokee-config.h")
        if not os.path.exists(public_config):
            fail("configured cherokee-config.h is missing: %s"
                 % public_config)
        shutil.copyfile(public_config,
                        os.path.join(incdir, "cherokee-config.h"))
        pub_text = open(public_config, "r", encoding="utf-8").read()
        for forbidden in ("SIZEOF_", "TMPDIR", "CHEROKEE_CONFIG_ARGS",
                          "PATH_PYTHON2", "PATH_PYTHON3"):
            if forbidden in pub_text:
                fail("public cherokee-config.h contains %s" % forbidden)
        if re.search(r"@[A-Za-z0-9_]+@", pub_text):
            fail("public cherokee-config.h has unsubstituted placeholders")
        for host_path in (BUILD_DIR, SRC_DIR):
            if host_path and host_path in pub_text:
                fail("public cherokee-config.h contains host path %s"
                     % host_path)

        errors_py = os.path.join(SRC_DIR, "cherokee", "errors.py")
        errors_defs = os.path.join(incdir, "errors_defs.h")
        proc = subprocess.run(
            [sys.executable, "-B", errors_py, "--skip-tests", "--defines",
             errors_defs], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail("could not generate staged errors_defs.h: %s"
                 % proc.stdout.strip())

        for header in installed_header_names():
            source = os.path.join(SRC_DIR, "cherokee", header)
            if not os.path.exists(source):
                fail("installed header is missing from source: %s" % header)
            shutil.copyfile(source, os.path.join(incdir, header))

        src = os.path.join(tmp, "header_test.c")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write('#include <cherokee/cherokee.h>\n'
                     'int main(void) { cherokee_boolean_t b = cherokee_true;\n'
                     '    return b ? 0 : 1; }\n')
        if c_compiler:
            for flag in ("-std=c11", "-std=c17", "-std=c2x"):
                if not supports_flag(c_compiler, flag):
                    continue
                proc = subprocess.run(
                    [c_compiler, flag, "-I", incroot, "-c", src, "-o",
                     src + ".o"], stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True)
                if proc.returncode != 0:
                    fail("installed headers fail under %s: %s"
                         % (flag, proc.stdout.strip()))

        if cxx and supports_flag(cxx, "-std=c++17"):
            src = os.path.join(tmp, "header_test.cpp")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write('#include <cherokee/cherokee.h>\n'
                         'int main() { cherokee_boolean_t b = cherokee_true;\n'
                         '    return b ? 0 : 1; }\n')
            proc = subprocess.run(
                [cxx, "-std=c++17", "-I", incroot, "-c", src, "-o",
                 src + ".o"], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("installed headers fail under C++17: %s"
                     % proc.stdout.strip())


def main():
    global CONFIGURE_SOURCE
    CONFIGURE_SOURCE, temp_source = prepare_configure_source()
    tests = [
        ("Python selection", test_python_selection),
        ("Admin translation catalogs", test_admin_catalogs),
        ("configure options", test_configure_options),
        ("beta version", test_beta_version),
        ("invalid options", test_invalid_options),
        ("openssl probe", test_openssl_probe),
        ("static modules", test_static_modules),
        ("public headers", test_public_headers),
    ]
    failed = 0
    for name, test in tests:
        try:
            test()
            print("PASS: %s" % name)
        except CheckError as exc:
            failed += 1
            print("FAIL: %s: %s" % (name, exc), file=sys.stderr)
    print("%d/%d build-system check(s) passed"
          % (len(tests) - failed, len(tests)))
    if temp_source is not None:
        temp_source.cleanup()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
