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
        tmpdir = os.path.join(tmp, "tmp dir")
        os.makedirs(tmpdir)
        _, output = run_configure(
            builddir,
            ["--disable-trace", "--disable-backtraces",
             "--with-tmpdir=" + tmpdir,
             '--with-wwwgroup=foo"bar\\baz'])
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
        if not re.search(r'^#define CHEROKEE_CONFIG_ARGS ".*foo\\"bar\\\\baz.*"',
                         config, re.M):
            fail("CHEROKEE_CONFIG_ARGS quoting/escaping is wrong")
        compile_config_header(builddir)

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


def test_beta_version():
    with tempfile.TemporaryDirectory(prefix="cherokee_build_beta_") as tmp:
        builddir = os.path.join(tmp, "build")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--enable-beta"])
        config = read_config(builddir)

        match = re.search(r'^#define PACKAGE_PATCH_VERSION "([^"]*)"',
                          config, re.M)
        if not match:
            fail("PACKAGE_PATCH_VERSION is missing")
        if not re.match(r"^b[0-9]{8}_([0-9a-f]+|nogit)$", match.group(1)):
            fail("unexpected beta version: %s" % match.group(1))
        if not re.search(r'^#define PACKAGE_VERSION "1\.3\.0b', config, re.M):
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



def test_public_headers():
    c_compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                                "gcc"])
    if c_compiler:
        with tempfile.TemporaryDirectory(prefix="cherokee_header_") as tmp:
            src = os.path.join(tmp, "header_test.c")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write('#include <cherokee/cherokee.h>\n'
                         'int main(void) { cherokee_boolean_t b = cherokee_true;\n'
                         '    return b ? 0 : 1; }\n')
            for flag in ("-std=c11", "-std=c17", "-std=c2x"):
                if not supports_flag(c_compiler, flag):
                    continue
                proc = subprocess.run(
                    [c_compiler, flag, "-include",
                     os.path.join(BUILD_DIR, "config.h"),
                     "-I", BUILD_DIR, "-I", SRC_DIR,
                     "-c", src, "-o", src + ".o"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                if proc.returncode != 0:
                    fail("public headers fail under %s: %s"
                         % (flag, proc.stdout.strip()))

    cxx = find_compiler([os.environ.get("CXX", "c++"), "clang++", "g++"])
    if cxx and supports_flag(cxx, "-std=c++17"):
        with tempfile.TemporaryDirectory(prefix="cherokee_header_cxx_") as tmp:
            src = os.path.join(tmp, "header_test.cpp")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write('#include <cherokee/cherokee.h>\n'
                         'int main() { cherokee_boolean_t b = cherokee_true;\n'
                         '    return b ? 0 : 1; }\n')
            proc = subprocess.run(
                [cxx, "-std=c++17", "-include",
                 os.path.join(BUILD_DIR, "config.h"),
                 "-I", BUILD_DIR, "-I", SRC_DIR,
                 "-c", src, "-o", src + ".o"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if proc.returncode != 0:
                fail("public headers fail under C++17: %s"
                     % proc.stdout.strip())


def main():
    global CONFIGURE_SOURCE
    CONFIGURE_SOURCE, temp_source = prepare_configure_source()
    tests = [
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
