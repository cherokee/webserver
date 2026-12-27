from base import *

from tls_helpers import LocalServer, LocalSupervisor
import os
import shutil
import socket
import sys
import wrappers


FAKE_VALGRIND = """#!{python}
import os
import sys

ERROR_MODE = {error_mode}

args = sys.argv[1:]
log_pattern = None
worker_index = None
for index, arg in enumerate(args):
    if arg.startswith("--log-file="):
        log_pattern = arg.split("=", 1)[1]
    if os.path.basename(arg) == "cherokee-worker":
        worker_index = index

if log_pattern is not None:
    path = log_pattern.replace("%p", str(os.getpid()))
    with open(path, "w") as f:
        f.write("==%d== Memcheck, a memory error detector\\n" % os.getpid())
        if ERROR_MODE:
            f.write("==%d== ERROR SUMMARY: 1 errors from 1 contexts "
                    "(suppressed: 0 from 0)\\n" % os.getpid())
        else:
            f.write("==%d== ERROR SUMMARY: 0 errors from 0 contexts "
                    "(suppressed: 0 from 0)\\n" % os.getpid())

if worker_index is None:
    sys.stderr.write("fake valgrind: worker not found\\n")
    sys.exit(2)

os.execv(args[worker_index], args[worker_index:])
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "QA wrapper propagation and error detection"
        self.proxy_suitable = False
        self.private_server = True
        self.files          = []

    def Precondition (self):
        return not self.is_ssl

    def _fake (self, name, error_mode=False):
        path = os.path.join (self.tmp, name)
        with open (path, "w") as f:
            f.write (FAKE_VALGRIND.format (python=sys.executable, error_mode=error_mode))
        os.chmod (path, 0o755)
        self.files.append (path)
        return path

    def _http_ok (self, port):
        sock = socket.create_connection (("127.0.0.1", port), 5)
        try:
            sock.settimeout (5)
            sock.sendall (b"GET /index.html HTTP/1.0\r\n"
                          b"Host: localhost\r\n\r\n")
            chunks = []
            while True:
                data = sock.recv (4096)
                if not data:
                    break
                chunks.append (data)
        finally:
            sock.close ()
        return b"LOCAL-TLS" in b"".join (chunks)

    def _check_parser (self, program):
        wrapper = wrappers.ValgrindWrapper ("", program=program)

        clean = os.path.join (self.tmp, "clean.log")
        with open (clean, "w") as f:
            f.write ("==1== ERROR SUMMARY: 0 errors from 0 contexts "
                     "(suppressed: 0 from 0)\n")
        if wrapper.check_logs ("clean.*", [clean]):
            return -1

        errors = os.path.join (self.tmp, "errors.log")
        with open (errors, "w") as f:
            f.write ("==1== ERROR SUMMARY: 2 errors from 1 contexts "
                     "(suppressed: 0 from 0)\n")
        if not wrapper.check_logs ("errors.*", [errors]):
            return -1

        leak = os.path.join (self.tmp, "leak.log")
        with open (leak, "w") as f:
            f.write ("==1== LEAK SUMMARY:\n"
                     "==1==    definitely lost: 16 bytes in 1 blocks\n"
                     "==1== ERROR SUMMARY: 0 errors from 0 contexts "
                     "(suppressed: 0 from 0)\n")
        if not wrapper.check_logs ("leak.*", [leak]):
            return -1

        incomplete = os.path.join (self.tmp, "incomplete.log")
        with open (incomplete, "w") as f:
            f.write ("==1== Memcheck, a memory error detector\n")
        if not wrapper.check_logs ("incomplete.*", [incomplete]):
            return -1

        if not wrapper.check_logs ("missing.*", []):
            return -1
        return 0

    def Run (self, host, port):
        try:
            clean_exe = self._fake ("fake-valgrind-clean.py")
            error_exe = self._fake ("fake-valgrind-error.py", error_mode=True)
            clean_wrapper = wrappers.ValgrindWrapper ("", program=clean_exe)
            error_wrapper = wrappers.ValgrindWrapper ("", program=error_exe)

            if self._check_parser (clean_exe) != 0:
                return -1

            # A direct worker uses the explicit wrapper and is checked
            # when it stops.
            with LocalServer (tls=False, wrapper=clean_wrapper) as srv:
                if not srv.wait_ready ():
                    return -1
                if not self._http_ok (srv.port):
                    return -1
                logs = []
                for run in srv._wrapped_runs:
                    logs.extend (run.log_paths ())
                if not logs:
                    return -1
                if not all (os.path.exists (p) for p in logs):
                    return -1

            # A supervisor shim wraps only the worker, keeps argv[0]
            # local, and still leaves the launcher functional.
            with LocalSupervisor (tls=False,
                                  wrapper=clean_wrapper) as srv:
                if not srv.wait_ready ():
                    return -1
                if not self._http_ok (srv.port):
                    return -1
                logs = []
                for run in srv._wrapped_runs:
                    logs.extend (run.log_paths ())
                if not logs:
                    return -1

            # Wrapper errors fail an otherwise successful server run and
            # preserve the logs for inspection.
            failed = LocalServer (tls=False, wrapper=error_wrapper)
            caught = None
            try:
                with failed:
                    if not failed.wait_ready ():
                        return -1
                    if not self._http_ok (failed.port):
                        return -1
            except wrappers.WrapperError as exc:
                caught = exc
            finally:
                if failed._preserved:
                    shutil.rmtree (failed._preserved, ignore_errors=True)
            if caught is None or "1 error(s)" not in str (caught):
                return -1

            if wrappers.make_wrapper ("none") is not None:
                return -1
            try:
                wrappers.make_wrapper ("not-a-tool")
            except ValueError:
                pass
            else:
                return -1
        finally:
            for path in self.files:
                try:
                    os.unlink (path)
                except OSError:
                    pass
            for name in ("clean.log", "errors.log", "leak.log",
                         "incomplete.log"):
                try:
                    os.unlink (os.path.join (self.tmp, name))
                except OSError:
                    pass
        return 0
