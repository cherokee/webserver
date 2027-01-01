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
    "--without-zlib",
    "--enable-internal-pcre",
]


class CheckError(Exception):
    pass


def fail(message):
    raise CheckError(message)


def run_configure(builddir, extra_args=(), expect_success=True, env=None,
                  base_args=None):
    configure = os.path.join(CONFIGURE_SOURCE, "configure")
    if not os.path.exists(configure):
        fail("configure script is missing: %s" % configure)
    base = BASE_CONFIGURE_ARGS if base_args is None else list(base_args)
    cmd = [configure] + base + list(extra_args)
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
            for mapping in (
                    "mime!audio/aac!extensions = aac",
                    "mime!audio/flac!extensions = flac",
                    "mime!audio/mp4!extensions = m4a",
                    "mime!audio/ogg!extensions = ogg,oga,opus",
                    "mime!video/x-m4v!extensions = m4v",
                    "mime!video/x-matroska!extensions = mkv"):
                if mapping not in sample:
                    fail("default configuration lacks %s" % mapping)
            if "mime!application/x-flac" in sample or \
               "mime!audio/mpeg!extensions = mpga,mpega,mp2,mp3,m4a" in sample:
                fail("default configuration still has stale media mappings")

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


def write_fake_zlib(root, ver_num, with_lib=True):
    incdir = os.path.join(root, "include")
    libdir = os.path.join(root, "lib")
    os.makedirs(incdir)
    os.makedirs(libdir)
    with open(os.path.join(incdir, "zlib.h"), "w", encoding="utf-8") as fh:
        fh.write("#ifndef FAKE_ZLIB_H\n"
                 "#define FAKE_ZLIB_H\n"
                 "#define ZLIB_VERNUM 0x%x\n"
                 "typedef unsigned char Bytef;\n"
                 "typedef unsigned int uInt;\n"
                 "typedef struct z_stream_s { const Bytef *next_in; uInt avail_in;\n"
                 "    Bytef *next_out; uInt avail_out; } z_stream;\n"
                 "int deflateInit2_(z_stream *, int, int, int, int, int, "
                 "const char *, int);\n"
                 "int deflate(z_stream *, int);\n"
                 "int deflateEnd(z_stream *);\n"
                 "const char *zlibVersion(void);\n"
                 "#endif\n" % ver_num)
    if not with_lib:
        return
    body = ("#include <zlib.h>\n"
            "int deflateInit2_(z_stream *s, int a, int b, int c, int d, int e,\n"
            "    const char *f, int g) { (void)s; (void)a; (void)b; (void)c;\n"
            "    (void)d; (void)e; (void)f; (void)g; return 0; }\n"
            "int deflate(z_stream *s, int f) { (void)s; (void)f; return 0; }\n"
            "int deflateEnd(z_stream *s) { (void)s; return 0; }\n"
            "const char *zlibVersion(void) { return \"1.2.12\"; }\n")
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    fake_c = os.path.join(root, "fake.c")
    fake_o = os.path.join(root, "fake.o")
    with open(fake_c, "w", encoding="utf-8") as fh:
        fh.write(body)
    proc = subprocess.run([compiler, "-c", fake_c, "-I", incdir,
                           "-o", fake_o], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        fail("could not build fake zlib object: %s" % proc.stdout.strip())
    proc = subprocess.run([ar, "rcs", os.path.join(libdir, "libz.a"),
                           fake_o], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        fail("could not create fake libz.a: %s" % proc.stdout.strip())


def test_zlib_probe():
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_build_zlib_") as tmp:
        valid = os.path.join(tmp, "zlib-valid")
        write_fake_zlib(valid, 0x12c0, True)
        builddir = os.path.join(tmp, "build-valid")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zlib=" + valid,
                       "--enable-static-module=gzip"])
        config = read_config(builddir)
        if not re.search(r"^#define HAVE_ZLIB 1", config, re.M):
            fail("zlib was not enabled with valid fake libraries")
        if "zlib compression      yes" not in output:
            fail("configure summary does not report zlib support")
        makefile = open(os.path.join(builddir, "Makefile"),
                        encoding="utf-8").read()
        if ("ZLIB_LIBS = -L%s/lib -lz" % valid) not in makefile:
            fail("ZLIB_LIBS does not include the explicit library flags")
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        if "cherokee_gzip_info" not in loader:
            fail("static gzip missing from loader with zlib")
        sample = open(os.path.join(builddir, "cherokee.conf.sample"),
                      encoding="utf-8").read()
        if "vserver!1!rule!5!encoder!gzip = 1" not in sample:
            fail("sample configuration omits the gzip rule with zlib")

        old = os.path.join(tmp, "zlib-old")
        write_fake_zlib(old, 0x12b0, True)
        builddir = os.path.join(tmp, "build-old")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zlib=" + old], expect_success=False)
        if "zlib 1.2.12 or newer was requested" not in output:
            fail("configure accepted an old zlib:\n%s" % output[-1000:])

        empty = os.path.join(tmp, "zlib-empty")
        os.makedirs(empty)
        builddir = os.path.join(tmp, "build-empty")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zlib=" + empty], expect_success=False)
        if "zlib 1.2.12 or newer was requested" not in output:
            fail("configure accepted a prefix without zlib:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-missing-dir")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zlib=" + os.path.join(tmp, "nope")],
            expect_success=False)
        if "is not a directory" not in output:
            fail("configure did not reject a missing zlib directory:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-no-zlib")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--without-zlib"])
        config = read_config(builddir)
        if re.search(r"^#define HAVE_ZLIB 1", config, re.M):
            fail("HAVE_ZLIB is defined after --without-zlib")
        if "zlib compression      no" not in output:
            fail("configure summary does not report zlib disabled")
        sample = open(os.path.join(builddir, "cherokee.conf.sample"),
                      encoding="utf-8").read()
        if "vserver!1!rule!5!encoder!gzip = 1" in sample:
            fail("sample configuration keeps the gzip rule without zlib")

        builddir = os.path.join(tmp, "build-static-gzip")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--without-zlib", "--enable-static-module=gzip"],
            expect_success=False)
        if "not available" not in output:
            fail("configure accepted static gzip without zlib:\n%s"
                 % output[-1000:])


def write_fake_brotli(root, version="1.2.0"):
    incdir = os.path.join(root, "include", "brotli")
    libdir = os.path.join(root, "lib")
    os.makedirs(incdir)
    os.makedirs(libdir)
    pcdir = os.path.join(libdir, "pkgconfig")
    os.makedirs(pcdir)
    header = """#ifndef FAKE_BROTLI_ENCODE_H
#define FAKE_BROTLI_ENCODE_H
#include <stddef.h>
#include <stdint.h>
typedef int BROTLI_BOOL;
typedef struct BrotliEncoderStateStruct BrotliEncoderState;
typedef enum {
    BROTLI_OPERATION_PROCESS = 0,
    BROTLI_OPERATION_FLUSH = 1,
    BROTLI_OPERATION_FINISH = 2
} BrotliEncoderOperation;
typedef enum {
    BROTLI_PARAM_QUALITY = 1,
    BROTLI_PARAM_LGWIN = 2
} BrotliEncoderParameter;
BrotliEncoderState *BrotliEncoderCreateInstance (void *, void *, void *);
void BrotliEncoderDestroyInstance (BrotliEncoderState *);
BROTLI_BOOL BrotliEncoderSetParameter (BrotliEncoderState *, BrotliEncoderParameter, uint32_t);
BROTLI_BOOL BrotliEncoderCompressStream (BrotliEncoderState *, BrotliEncoderOperation,
    size_t *, const uint8_t **, size_t *, uint8_t **, size_t *);
BROTLI_BOOL BrotliEncoderIsFinished (BrotliEncoderState *);
BROTLI_BOOL BrotliEncoderHasMoreOutput (BrotliEncoderState *);
uint32_t BrotliEncoderVersion (void);
#endif
"""
    with open(os.path.join(incdir, "encode.h"), "w", encoding="utf-8") as fh:
        fh.write(header)
    for name, libs, requires in (
            ("libbrotlienc", "-L${libdir} -lbrotlienc",
             "Requires.private: libbrotlicommon >= %s\n" % version),
            ("libbrotlicommon", "-L${libdir} -lbrotlicommon", "")):
        with open(os.path.join(pcdir, name + ".pc"), "w",
                  encoding="utf-8") as fh:
            fh.write("prefix=%s\n"
                     "libdir=${prefix}/lib\n"
                     "includedir=${prefix}/include\n\n"
                     "Name: %s\n"
                     "Description: fake Brotli library\n"
                     "Version: %s\n"
                     "%s"
                     "Libs: %s\n"
                     "Cflags: -I${includedir}\n"
                     % (root, name, version, requires, libs))
    body = """#include <brotli/encode.h>
BrotliEncoderState *BrotliEncoderCreateInstance (void *a, void *b, void *c)
{ (void)a; (void)b; (void)c; return NULL; }
void BrotliEncoderDestroyInstance (BrotliEncoderState *s) { (void)s; }
BROTLI_BOOL BrotliEncoderSetParameter (BrotliEncoderState *s,
    BrotliEncoderParameter p, uint32_t v) { (void)s; (void)p; (void)v; return 1; }
BROTLI_BOOL BrotliEncoderCompressStream (BrotliEncoderState *s,
    BrotliEncoderOperation op, size_t *ai, const uint8_t **ni,
    size_t *ao, uint8_t **no, size_t *t)
{ (void)s; (void)op; (void)ai; (void)ni; (void)ao; (void)no; (void)t; return 1; }
BROTLI_BOOL BrotliEncoderIsFinished (BrotliEncoderState *s) { (void)s; return 1; }
BROTLI_BOOL BrotliEncoderHasMoreOutput (BrotliEncoderState *s) { (void)s; return 0; }
uint32_t BrotliEncoderVersion (void) { return 1002000; }
"""
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    fake_c = os.path.join(root, "fake.c")
    fake_o = os.path.join(root, "fake.o")
    dummy_c = os.path.join(root, "dummy.c")
    dummy_o = os.path.join(root, "dummy.o")
    with open(fake_c, "w", encoding="utf-8") as fh:
        fh.write(body)
    with open(dummy_c, "w", encoding="utf-8") as fh:
        fh.write("static int dummy_unused;\n")
    for src, obj in ((fake_c, fake_o), (dummy_c, dummy_o)):
        proc = subprocess.run(
            [compiler, "-c", src, "-I", os.path.join(root, "include"),
             "-o", obj], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail("could not build fake Brotli object: %s"
                 % proc.stdout.strip())
    for libname, obj in (("libbrotlienc.a", fake_o),
                         ("libbrotlicommon.a", dummy_o)):
        proc = subprocess.run(
            [ar, "rcs", os.path.join(libdir, libname), obj],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail("could not create fake %s: %s"
                 % (libname, proc.stdout.strip()))


def test_brotli_probe():
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_build_brotli_") as tmp:
        valid = os.path.join(tmp, "brotli-valid")
        write_fake_brotli(valid)
        builddir = os.path.join(tmp, "build-valid")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-brotli=" + valid,
                       "--enable-static-module=brotli"])
        config = read_config(builddir)
        if not re.search(r"^#define HAVE_BROTLI 1", config, re.M):
            fail("Brotli was not enabled with valid fake libraries")
        if "Brotli compression    yes" not in output:
            fail("configure summary does not report Brotli support")
        makefile = open(os.path.join(builddir, "Makefile"),
                        encoding="utf-8").read()
        expected = "BROTLI_LIBS = -L%s/lib -lbrotlienc -lbrotlicommon" % valid
        if expected not in makefile:
            fail("BROTLI_LIBS does not include the explicit library flags")
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        if "cherokee_brotli_info" not in loader:
            fail("static brotli missing from loader with Brotli")

        empty = os.path.join(tmp, "brotli-empty")
        os.makedirs(empty)
        builddir = os.path.join(tmp, "build-empty")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-brotli=" + empty], expect_success=False)
        if "Brotli 1.0.9 or newer was requested" not in output:
            fail("configure accepted a prefix without Brotli:\n%s"
                 % output[-1000:])

        old = os.path.join(tmp, "brotli-old")
        write_fake_brotli(old, "1.0.8")
        builddir = os.path.join(tmp, "build-old")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-brotli=" + old], expect_success=False)
        if "Brotli 1.0.9 or newer was requested" not in output:
            fail("configure accepted an old Brotli:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-missing-dir")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-brotli=" + os.path.join(tmp, "nope")],
            expect_success=False)
        if "is not a directory" not in output:
            fail("configure did not reject a missing Brotli directory:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-no-brotli")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--without-brotli"])
        config = read_config(builddir)
        if re.search(r"^#define HAVE_BROTLI 1", config, re.M):
            fail("HAVE_BROTLI is defined after --without-brotli")
        if "Brotli compression    no" not in output:
            fail("configure summary does not report Brotli disabled")

        builddir = os.path.join(tmp, "build-static-brotli")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--without-brotli", "--enable-static-module=brotli"],
            expect_success=False)
        if "not available" not in output:
            fail("configure accepted static brotli without Brotli:\n%s"
                 % output[-1000:])


def write_fake_zstd(root, version_number=10507):
    incdir = os.path.join(root, "include")
    libdir = os.path.join(root, "lib")
    os.makedirs(incdir)
    os.makedirs(libdir)
    header = """#ifndef FAKE_ZSTD_H
#define FAKE_ZSTD_H
#include <stddef.h>
#define ZSTD_VERSION_NUMBER %d
typedef struct ZSTD_CCtx_s ZSTD_CCtx;
ZSTD_CCtx *ZSTD_createCCtx (void);
size_t ZSTD_freeCCtx (ZSTD_CCtx *);
size_t ZSTD_compressStream2 (ZSTD_CCtx *, void *, void *, int);
size_t ZSTD_CCtx_setParameter (ZSTD_CCtx *, int, int);
int ZSTD_minCLevel (void);
int ZSTD_maxCLevel (void);
unsigned ZSTD_isError (size_t);
const char *ZSTD_getErrorName (size_t);
#endif
""" % version_number
    with open(os.path.join(incdir, "zstd.h"), "w", encoding="utf-8") as fh:
        fh.write(header)
    body = """#include <zstd.h>
ZSTD_CCtx *ZSTD_createCCtx (void) { return NULL; }
size_t ZSTD_freeCCtx (ZSTD_CCtx *c) { (void)c; return 0; }
size_t ZSTD_compressStream2 (ZSTD_CCtx *c, void *a, void *b, int op)
{ (void)c; (void)a; (void)b; (void)op; return 0; }
size_t ZSTD_CCtx_setParameter (ZSTD_CCtx *c, int p, int v)
{ (void)c; (void)p; (void)v; return 0; }
int ZSTD_minCLevel (void) { return -1; }
int ZSTD_maxCLevel (void) { return 22; }
unsigned ZSTD_isError (size_t n) { (void)n; return 0; }
const char *ZSTD_getErrorName (size_t n) { (void)n; return "ok"; }
"""
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    fake_c = os.path.join(root, "fake.c")
    fake_o = os.path.join(root, "fake.o")
    with open(fake_c, "w", encoding="utf-8") as fh:
        fh.write(body)
    proc = subprocess.run([compiler, "-c", fake_c, "-I", incdir,
                           "-o", fake_o], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        fail("could not build fake zstd object: %s" % proc.stdout.strip())
    proc = subprocess.run([ar, "rcs", os.path.join(libdir, "libzstd.a"),
                           fake_o], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        fail("could not create fake libzstd.a: %s" % proc.stdout.strip())


def test_zstd_probe():
    compiler = find_compiler([os.environ.get("CC", "cc"), "cc", "clang",
                              "gcc"])
    ar = shutil.which("ar")
    if not compiler or not ar:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_build_zstd_") as tmp:
        valid = os.path.join(tmp, "zstd-valid")
        write_fake_zstd(valid, 10507)
        builddir = os.path.join(tmp, "build-valid")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zstd=" + valid,
                       "--enable-static-module=zstd"])
        config = read_config(builddir)
        if not re.search(r"^#define HAVE_ZSTD 1", config, re.M):
            fail("Zstandard was not enabled with valid fake libraries")
        if "Zstandard compression yes" not in output:
            fail("configure summary does not report Zstandard support")
        makefile = open(os.path.join(builddir, "Makefile"),
                        encoding="utf-8").read()
        if ("ZSTD_LIBS = -L%s/lib -lzstd" % valid) not in makefile:
            fail("ZSTD_LIBS does not include the explicit library flags")
        loader = open(os.path.join(builddir, "cherokee",
                                   "loader.autoconf.h"), encoding="utf-8").read()
        if "cherokee_zstd_info" not in loader:
            fail("static zstd missing from loader with Zstandard")

        old = os.path.join(tmp, "zstd-old")
        write_fake_zstd(old, 10300)
        builddir = os.path.join(tmp, "build-old")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zstd=" + old], expect_success=False)
        if "Zstandard 1.4.0 or newer was requested" not in output:
            fail("configure accepted an old Zstandard:\n%s"
                 % output[-1000:])

        empty = os.path.join(tmp, "zstd-empty")
        os.makedirs(empty)
        builddir = os.path.join(tmp, "build-empty")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zstd=" + empty], expect_success=False)
        if "Zstandard 1.4.0 or newer was requested" not in output:
            fail("configure accepted a prefix without Zstandard:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-missing-dir")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--with-zstd=" + os.path.join(tmp, "nope")],
            expect_success=False)
        if "is not a directory" not in output:
            fail("configure did not reject a missing Zstandard directory:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "build-no-zstd")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--without-zstd"])
        config = read_config(builddir)
        if re.search(r"^#define HAVE_ZSTD 1", config, re.M):
            fail("HAVE_ZSTD is defined after --without-zstd")
        if "Zstandard compression no" not in output:
            fail("configure summary does not report Zstandard disabled")

        builddir = os.path.join(tmp, "build-static-zstd")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--without-zstd", "--enable-static-module=zstd"],
            expect_success=False)
        if "not available" not in output:
            fail("configure accepted static zstd without Zstandard:\n%s"
                 % output[-1000:])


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


def test_autogen_interpreter():
    python = sys.executable
    if not python:
        return
    with tempfile.TemporaryDirectory(prefix="cherokee_autogen_") as tmp:
        src = os.path.join(tmp, "src")
        bindir = os.path.join(tmp, "bin")
        work = os.path.join(tmp, "work")
        os.makedirs(os.path.join(src, "po", "admin"))
        os.makedirs(bindir)
        os.makedirs(work)
        shutil.copyfile(os.path.join(CONFIGURE_SOURCE, "autogen.sh"),
                        os.path.join(src, "autogen.sh"))
        with open(os.path.join(src, "configure.ac"), "w", encoding="utf-8"):
            pass
        with open(os.path.join(src, "po", "admin", "generate_POTFILESin.py"),
                  "w", encoding="utf-8") as fh:
            fh.write("print('# stub')\n")
        args_file = os.path.join(tmp, "configure_args.txt")
        configure = os.path.join(src, "configure")
        with open(configure, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$CONFIG_ARGS_OUT\"\n")
        os.chmod(configure, 0o755)

        def stub(name, version):
            path = os.path.join(bindir, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('#!/bin/sh\nif [ "$1" = --version ]; then\n'
                         '  echo "%s"\n  exit 0\nfi\nexit 0\n' % version)
            os.chmod(path, 0o755)

        stub("autoconf", "autoconf (GNU Autoconf) 2.73")
        stub("automake", "automake (GNU automake) 1.20")
        stub("aclocal", "aclocal (GNU automake) 1.20")
        stub("autoheader", "autoheader (GNU Autoconf) 2.73")
        stub("glibtool", "libtool (GNU libtool) 2.5.0")
        stub("glibtoolize", "libtoolize (GNU libtool) 2.5.0")
        old_python = os.path.join(bindir, "python3")
        with open(old_python, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(old_python, 0o755)
        pyrel = os.path.join(work, "pyrel")
        os.symlink(python, pyrel)

        env = os.environ.copy()
        env["PATH"] = bindir + os.pathsep + "/usr/bin" + os.pathsep + "/bin"
        env["CONFIG_ARGS_OUT"] = args_file

        def run_autogen(*args):
            if os.path.exists(args_file):
                os.unlink(args_file)
            proc = subprocess.run(
                ["sh", os.path.join(src, "autogen.sh"), *args],
                cwd=work, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            recorded = []
            if os.path.exists(args_file):
                with open(args_file, encoding="utf-8") as fh:
                    recorded = [line.rstrip("\n") for line in fh]
            return proc.returncode, proc.stdout, recorded

        rc, output, args = run_autogen("--disable-nls", "--with-python=./pyrel")
        if rc != 0:
            fail("autogen rejected a valid relative --with-python: %s" % output)
        resolved = [a[len("--with-python="):] for a in args
                    if a.startswith("--with-python=")]
        if len(resolved) != 1:
            fail("autogen did not pass exactly one --with-python: %r" % args)
        if not os.path.isabs(resolved[0]) or \
           os.path.realpath(resolved[0]) != os.path.realpath(pyrel):
            fail("autogen did not resolve relative --with-python: %s" % resolved[0])
        if "--disable-nls" not in args:
            fail("autogen dropped unrelated configure arguments: %r" % args)

        rc, output, args = run_autogen("--with-python", python, "--disable-nls")
        if rc != 0:
            fail("autogen rejected --with-python PATH: %s" % output)
        if "--with-python=" + python not in args or "--with-python" in args:
            fail("autogen did not normalize --with-python PATH: %r" % args)

        for value, needle in (("bad path", "must not contain whitespace"),
                              ('bad"path', "control characters"),
                              ("bad\\path", "control characters")):
            rc, output, args = run_autogen("--with-python=" + value)
            if rc == 0 or needle not in output:
                fail("autogen did not reject %r cleanly: %s" % (value, output))
            if args:
                fail("autogen ran configure for invalid --with-python %r" % value)


def test_python_selection():
    with tempfile.TemporaryDirectory(prefix="cherokee_python_") as tmp:
        for path, in_contents in (("autogen.sh", os.path.join(CONFIGURE_SOURCE, "autogen.sh")),
                                  ("configure.ac", os.path.join(CONFIGURE_SOURCE, "configure.ac"))):
            text = open(in_contents, encoding="utf-8").read()
            text = text.replace("\\\n", " ")
            match = re.search(r"python3(?:\s+python3\.[0-9]+)+", text)
            if not match:
                fail("%s has no Python candidate list" % path)
            candidates = match.group(0).split()
            expected = ["python3"] + ["python3.%d" % n for n in range(16, 7, -1)]
            if candidates != expected:
                fail("%s Python candidates differ: %r" % (path, candidates))

        builddir = os.path.join(tmp, "relative")
        os.makedirs(builddir)
        pyrel = os.path.join(builddir, "pyrel")
        os.symlink(sys.executable, pyrel)
        run_configure(builddir, ["--with-python=./pyrel"])
        config = read_config(builddir)
        match = re.search(r'^#define PATH_PYTHON3 "([^"]*)"', config, re.M)
        if not match:
            fail("PATH_PYTHON3 is missing from config.h")
        if not os.path.isabs(match.group(1)) or \
           os.path.realpath(match.group(1)) != os.path.realpath(sys.executable):
            fail("relative --with-python did not resolve: %s" % match.group(1))

        for value, needle in (("bad path", "must not contain whitespace"),
                              ('bad"path', "control characters"),
                              ("bad\\path", "control characters"),
                              ("bad\x01path", "control characters")):
            badbuild = os.path.join(tmp, "bad%d" % abs(hash(value)))
            os.makedirs(badbuild)
            _, output = run_configure(
                badbuild, ["--with-python=" + value], expect_success=False)
            if needle not in output:
                fail("configure did not report %r for %r:\n%s"
                     % (needle, value, output[-1000:]))

        old = os.path.join(tmp, "old-python")
        with open(old, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(old, 0o755)
        builddir = os.path.join(tmp, "old")
        os.makedirs(builddir)
        _, output = run_configure(
            builddir, ["--disable-admin", "--with-python=" + old],
            expect_success=False)
        if "requires Python 3.8 or newer" not in output:
            fail("old interpreter was not rejected with --disable-admin:\n%s"
                 % output[-1000:])

        farm = os.path.join(tmp, "nopython")
        os.makedirs(farm)
        dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
        dirs += ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        for directory in dirs:
            if not os.path.isdir(directory):
                continue
            for name in os.listdir(directory):
                if name.startswith("python"):
                    continue
                source = os.path.join(directory, name)
                target = os.path.join(farm, name)
                if os.path.isfile(source) and os.access(source, os.X_OK) and \
                   not os.path.exists(target):
                    os.symlink(source, target)
        os.symlink(sys.executable, os.path.join(farm, "python3.14"))
        builddir = os.path.join(tmp, "versioned")
        os.makedirs(builddir)
        run_configure(builddir, env={"PATH": farm})
        config = read_config(builddir)
        match = re.search(r'^#define PATH_PYTHON3 "([^"]*)"', config, re.M)
        if not match or os.path.realpath(match.group(1)) != \
           os.path.realpath(os.path.join(farm, "python3.14")):
            fail("configure did not discover python3.14-only PATH: %r"
                 % (match.group(1) if match else None))


def _active_makefile_lines(builddir, name):
    path = os.path.join(builddir, name)
    if not os.path.exists(path):
        fail("generated Makefile is missing: %s" % name)
    with open(path, encoding="utf-8") as fh:
        return [line for line in fh.read().splitlines()
                if not line.lstrip().startswith("#")]


def _makefile_vars(builddir, name):
    path = os.path.join(builddir, name)
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    values = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line or line.lstrip().startswith("#") or line.startswith("\t"):
            continue
        logical = line
        while logical.rstrip().endswith("\\"):
            logical = logical.rstrip()[:-1] + " "
            if i >= len(lines):
                break
            extra = lines[i]
            i += 1
            if extra.lstrip().startswith("#"):
                continue
            logical += extra
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*[:+]?=\s*(.*)$",
                         logical)
        if match:
            values[match.group(1)] = match.group(2).strip()
    return values


def _makefile_var(builddir, name, var):
    values = _makefile_vars(builddir, name)

    def expand(value, depth=0):
        if depth > 20:
            return value
        return re.sub(
            r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)",
            lambda m: expand(values.get(m.group(1), ""), depth + 1),
            value)

    return expand(values.get(var, "")).split()


def _contains_line(lines, needle):
    return any(needle in line for line in lines)


def test_admin_install_options():
    with tempfile.TemporaryDirectory(prefix="cherokee_admin_opt_") as tmp:
        builddir = os.path.join(tmp, "default")
        os.makedirs(builddir)
        _, output = run_configure(builddir)
        config = read_config(builddir)
        match = re.search(r'^#define PATH_PYTHON3 "([^"]*)"', config, re.M)
        if not match:
            fail("PATH_PYTHON3 is missing from config.h")
        if not os.path.isabs(match.group(1)):
            fail("PATH_PYTHON3 is not absolute: %s" % match.group(1))
        if "Admin support         yes" not in output:
            fail("configure summary does not report Admin support enabled")
        status = open(os.path.join(builddir, "config.status"),
                      encoding="utf-8").read()
        if 'S["INSTALL_ADMIN_TRUE"]=""' not in status:
            fail("INSTALL_ADMIN is not true in config.status")
        man_pages = _makefile_var(builddir, "Makefile", "man_MANS")
        if "cherokee-admin.1" not in man_pages:
            fail("default build does not install admin man pages")
        bin_scripts = _makefile_var(builddir, "cherokee/Makefile", "bin_SCRIPTS")
        for script in ("cherokee-admin-launcher", "cherokee-macos-askpass"):
            if script not in bin_scripts:
                fail("default build does not install %s" % script)
        sbin_programs = _makefile_var(builddir, "cherokee/Makefile", "sbin_PROGRAMS")
        if not any(p.startswith("cherokee-admin") for p in sbin_programs):
            fail("default build does not build cherokee-admin")
        if _makefile_var(builddir, "admin/Makefile", "adminpy_SCRIPTS") != [
                "server.py", "upgrade_config.py"]:
            fail("default admin/Makefile does not install admin scripts")
        if not _makefile_var(builddir, "admin/Makefile", "adminpy_DATA"):
            fail("default admin/Makefile does not install admin data")
        if "plugins" not in _makefile_var(builddir, "admin/Makefile", "SUBDIRS"):
            fail("default admin/Makefile does not enter Admin subdirs")
        public_header = open(os.path.join(builddir, "cherokee", "cherokee-config.h"),
                             encoding="utf-8").read()
        public = public_header
        for forbidden in ("PATH_PYTHON2", "PATH_PYTHON3", match.group(1)):
            if forbidden in public:
                fail("public cherokee-config.h exposes interpreter info %r"
                     % forbidden)

        builddir = os.path.join(tmp, "noadmin")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--disable-admin"])
        if "Admin support         no" not in output:
            fail("configure summary does not report Admin support disabled")
        status = open(os.path.join(builddir, "config.status"),
                      encoding="utf-8").read()
        if 'S["INSTALL_ADMIN_FALSE"]=""' not in status:
            fail("INSTALL_ADMIN is not false in config.status")
        man_pages = _makefile_var(builddir, "Makefile", "man_MANS")
        if any("admin" in page for page in man_pages):
            fail("--disable-admin still installs admin man pages: %r" % man_pages)
        bin_scripts = _makefile_var(builddir, "cherokee/Makefile", "bin_SCRIPTS")
        for script in ("cherokee-admin-launcher", "cherokee-macos-askpass"):
            if script in bin_scripts:
                fail("--disable-admin still installs %s" % script)
        sbin_programs = _makefile_var(builddir, "cherokee/Makefile", "sbin_PROGRAMS")
        if any(p.startswith("cherokee-admin") for p in sbin_programs):
            fail("--disable-admin still builds cherokee-admin")
        for var in ("adminpy_SCRIPTS", "adminpy_DATA", "adminhelp_DATA"):
            if _makefile_var(builddir, "admin/Makefile", var):
                fail("--disable-admin admin/Makefile still sets %s" % var)
        if _makefile_var(builddir, "admin/Makefile", "SUBDIRS"):
            fail("--disable-admin still enters Admin subdirs")
        cherokee = _active_makefile_lines(builddir, "cherokee/Makefile")
        handler = _makefile_var(builddir, "cherokee/Makefile", "handler_admin")
        if "handler_admin.c" not in handler:
            fail("--disable-admin dropped the handler_admin plugin")
        if not _contains_line(cherokee, "libplugin_admin_la_SOURCES = $(handler_admin)"):
            fail("--disable-admin dropped the handler_admin plugin target")
        dist = _makefile_var(builddir, "cherokee/Makefile", "EXTRA_DIST")
        admin_dist = _makefile_var(builddir, "admin/Makefile", "EXTRA_DIST")
        for name, values in (("cherokee-admin-launcher.in", dist),
                             ("server.py.in", admin_dist),
                             ("upgrade_config.py.in", admin_dist)):
            if name not in values:
                fail("--disable-admin dist loses %s" % name)


def test_nls_options():
    nls_base = [arg for arg in BASE_CONFIGURE_ARGS if arg != "--disable-nls"]
    no_msgfmt = {"ac_cv_prog_HAVE_MSGFMT": "no"}
    with tempfile.TemporaryDirectory(prefix="cherokee_nls_") as tmp:
        builddir = os.path.join(tmp, "missing")
        os.makedirs(builddir)
        _, output = run_configure(builddir, env=no_msgfmt, base_args=nls_base)
        if "msgfmt not found; disabling NLS" not in output:
            fail("missing msgfmt did not warn and disable NLS:\n%s"
                 % output[-1000:])
        if "NLS support           no" not in output:
            fail("missing msgfmt did not disable NLS in summary")

        builddir = os.path.join(tmp, "explicit")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--enable-nls"],
                                  expect_success=False, env=no_msgfmt,
                                  base_args=nls_base)
        if "msgfmt not found" not in output:
            fail("explicit --enable-nls without msgfmt did not fail:\n%s"
                 % output[-1000:])

        builddir = os.path.join(tmp, "noadmin")
        os.makedirs(builddir)
        _, output = run_configure(builddir, ["--disable-admin"],
                                  env=no_msgfmt, base_args=nls_base)
        if "NLS support           no" not in output:
            fail("--disable-admin default NLS is not disabled")

        if shutil.which("msgfmt"):
            builddir = os.path.join(tmp, "noadmin_explicit")
            os.makedirs(builddir)
            _, output = run_configure(builddir,
                                      ["--disable-admin", "--enable-nls"],
                                      base_args=nls_base)
            if "NLS support           yes" not in output:
                fail("--disable-admin --enable-nls did not enable NLS")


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


def _write_fake_ffmpeg (prefix, compiler, ar, versions):
    inc = os.path.join (prefix, "include")
    lib = os.path.join (prefix, "lib")
    for sub in ("libavformat", "libavcodec", "libavutil"):
        os.makedirs (os.path.join (inc, sub), exist_ok=True)
    os.makedirs (lib, exist_ok=True)

    avf = tuple (int (x) for x in versions["libavformat"].split (".")[:2])
    avc = tuple (int (x) for x in versions["libavcodec"].split (".")[:2])
    avu = tuple (int (x) for x in versions["libavutil"].split (".")[:2])

    with open (os.path.join (inc, "libavformat", "avformat.h"), "w") as fh:
        fh.write ("""#ifndef FAKE_AVFORMAT_H
#define FAKE_AVFORMAT_H
#include <stddef.h>
#include <stdint.h>
#define LIBAVFORMAT_VERSION_MAJOR %d
#define LIBAVFORMAT_VERSION_MINOR %d
#define AVSEEK_FLAG_BACKWARD 1
typedef struct AVFormatContext AVFormatContext;
int avformat_open_input (AVFormatContext **ps, const char *url, void *fmt, void *options);
int avformat_find_stream_info (AVFormatContext *ic, void *options);
int avformat_seek_file (AVFormatContext *s, int stream_index, long long min_ts, long long ts, long long max_ts, int flags);
int av_seek_frame (AVFormatContext *s, int stream_index, long long timestamp, int flags);
void avformat_flush (AVFormatContext *s);
void avformat_close_input (AVFormatContext **s);
#endif
""" % avf)
    with open (os.path.join (inc, "libavcodec", "avcodec.h"), "w") as fh:
        fh.write ("""#ifndef FAKE_AVCODEC_H
#define FAKE_AVCODEC_H
#include <stddef.h>
#define LIBAVCODEC_VERSION_MAJOR %d
#define LIBAVCODEC_VERSION_MINOR %d
typedef struct AVPacket AVPacket;
AVPacket *av_packet_alloc (void);
void av_packet_unref (AVPacket *pkt);
void av_packet_free (AVPacket **pkt);
#endif
""" % avc)
    with open (os.path.join (inc, "libavutil", "avutil.h"), "w") as fh:
        fh.write ("""#ifndef FAKE_AVUTIL_H
#define FAKE_AVUTIL_H
#define LIBAVUTIL_VERSION_MAJOR %d
#define LIBAVUTIL_VERSION_MINOR %d
#endif
""" % avu)

    stub = os.path.join (prefix, "stub.c")
    with open (stub, "w") as fh:
        fh.write ("""#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
int avformat_open_input (AVFormatContext **ps, const char *url, void *fmt, void *options) { return 0; }
int avformat_find_stream_info (AVFormatContext *ic, void *options) { return 0; }
int avformat_seek_file (AVFormatContext *s, int stream_index, long long min_ts, long long ts, long long max_ts, int flags) { return 0; }
int av_seek_frame (AVFormatContext *s, int stream_index, long long timestamp, int flags) { return 0; }
void avformat_flush (AVFormatContext *s) { }
void avformat_close_input (AVFormatContext **s) { }
AVPacket *av_packet_alloc (void) { return 0; }
void av_packet_unref (AVPacket *pkt) { }
void av_packet_free (AVPacket **pkt) { }
""")
    dummy = os.path.join (prefix, "dummy.c")
    with open (dummy, "w") as fh:
        fh.write ("int fake_dummy_symbol (void) { return 0; }\n")

    objs = []
    for name, src in (("libavformat", stub), ("libavcodec", dummy),
                      ("libavutil", dummy)):
        obj = os.path.join (prefix, name + ".o")
        proc = subprocess.run ([compiler, "-std=c11", "-I", inc, "-c", src,
                                "-o", obj], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail ("fake %s compile failed: %s" % (name, proc.stdout))
        objs.append ((name, obj))

    for name, obj in objs:
        proc = subprocess.run ([ar, "rcs", os.path.join (lib, name + ".a"),
                                obj], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            fail ("fake %s archive failed: %s" % (name, proc.stdout))


def _write_fake_pkgconfig (path, prefix, versions):
    script = """#!%s
import sys, os
versions = %r
def parse(v):
    return tuple(int(x) for x in v.split('.')[:2])
def ge(a, b):
    return parse(a) >= parse(b)
args = sys.argv[1:]
if not args:
    sys.exit(1)
cmd = args[0]
if cmd == '--exists':
    for spec in args[1:]:
        if '>=' in spec:
            name, ver = spec.split('>=', 1)
            name = name.strip()
            ver = ver.strip()
            if name not in versions or not ge(versions[name], ver):
                sys.exit(1)
        elif spec not in versions:
            sys.exit(1)
    sys.exit(0)
if cmd == '--cflags':
    print('-I' + os.path.join(%r, 'include'))
elif cmd == '--libs':
    print('-L' + os.path.join(%r, 'lib') + ' -lavformat -lavcodec -lavutil')
elif cmd == '--modversion':
    for p in args[1:]:
        print(versions[p])
elif cmd in ('--atleast-pkgconfig-version', '--version'):
    print('1.0')
else:
    sys.exit(0)
""" % (sys.executable, versions, prefix, prefix)
    with open (path, "w") as fh:
        fh.write (script)
    os.chmod (path, 0o755)


def test_ffmpeg_probe():
    compiler = find_compiler ([os.environ.get ("CC", "cc"), "cc",
                               "clang", "gcc"])
    ar = shutil.which ("ar")
    if not compiler or not ar:
        return

    floors = {"libavformat": "59.27", "libavcodec": "59.37",
              "libavutil": "57.28"}
    auto_base = [a for a in BASE_CONFIGURE_ARGS if a != "--without-ffmpeg"]

    with tempfile.TemporaryDirectory (prefix="cherokee_ffmpeg_probe_") as tmp:
        prefix = os.path.join (tmp, "ffmpeg")
        _write_fake_ffmpeg (prefix, compiler, ar, floors)

        pc_ok = os.path.join (tmp, "pkg-config-ok")
        _write_fake_pkgconfig (pc_ok, prefix, floors)
        ok_env = {"PKG_CONFIG": pc_ok}

        # Exact version floors are accepted through pkg-config.
        builddir = os.path.join (tmp, "ok")
        os.makedirs (builddir)
        _, output = run_configure (
            builddir, ["--with-ffmpeg=yes"], env=ok_env,
            base_args=auto_base)
        if "FFMpeg                yes (59.27 59.37 57.28)" not in output:
            fail ("configure did not accept exact FFmpeg floors:\n%s" %
                  output[-1500:])

        # Manual --with-ffmpeg=DIR path accepts the same floors.
        builddir = os.path.join (tmp, "manual")
        os.makedirs (builddir)
        _, output = run_configure (
            builddir, ["--with-ffmpeg=" + prefix], base_args=auto_base)
        if "FFMpeg                yes" not in output:
            fail ("manual --with-ffmpeg did not accept fake prefix:\n%s" %
                  output[-1500:])

        # Static streaming module lands in the loader when FFmpeg is found.
        builddir = os.path.join (tmp, "static")
        os.makedirs (builddir)
        run_configure (builddir,
                       ["--with-ffmpeg=yes",
                        "--enable-static-module=streaming"],
                       env=ok_env, base_args=auto_base)
        loader = open (os.path.join (builddir, "cherokee",
                                     "loader.autoconf.h"),
                       encoding="utf-8").read ()
        if "cherokee_streaming_info" not in loader:
            fail ("static streaming missing from loader")

        # Older libraries are rejected: auto warns, explicit errors.
        old = {"libavformat": "59.26", "libavcodec": "59.37",
               "libavutil": "57.28"}
        pc_old = os.path.join (tmp, "pkg-config-old")
        _write_fake_pkgconfig (pc_old, prefix, old)
        old_env = {"PKG_CONFIG": pc_old}

        builddir = os.path.join (tmp, "old_auto")
        os.makedirs (builddir)
        _, output = run_configure (builddir, [], env=old_env,
                                   base_args=auto_base)
        if ("FFMpeg                no" not in output or
            "disabling streaming handler" not in output):
            fail ("auto mode did not disable old FFmpeg:\n%s" %
                  output[-1500:])

        builddir = os.path.join (tmp, "old_explicit")
        os.makedirs (builddir)
        _, output = run_configure (
            builddir, ["--with-ffmpeg=yes"], expect_success=False,
            env=old_env, base_args=auto_base)
        if "need libavformat >= 59.27" not in output:
            fail ("explicit old FFmpeg error lacks required floors:\n%s" %
                  output[-1500:])

        # Static streaming fails clearly when FFmpeg is unavailable.
        builddir = os.path.join (tmp, "static_missing")
        os.makedirs (builddir)
        _, output = run_configure (
            builddir, ["--enable-static-module=streaming"],
            expect_success=False)
        if "not available" not in output:
            fail ("static streaming without FFmpeg was not rejected:\n%s" %
                  output[-1500:])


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
        ("configure options", test_configure_options),
        ("beta version", test_beta_version),
        ("invalid options", test_invalid_options),
        ("autogen interpreter", test_autogen_interpreter),
        ("python selection", test_python_selection),
        ("admin install options", test_admin_install_options),
        ("NLS options", test_nls_options),
        ("openssl probe", test_openssl_probe),
        ("ffmpeg probe", test_ffmpeg_probe),
        ("zlib probe", test_zlib_probe),
        ("brotli probe", test_brotli_probe),
        ("zstd probe", test_zstd_probe),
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
