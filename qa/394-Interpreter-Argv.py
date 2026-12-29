from base import *

import os
import shutil
import socket
import tempfile

from tls_helpers import LocalServer, LocalSupervisor, free_port


def quote_arg (value):
    return "'" + value.replace ("'", "'\\''") + "'"


SCRIPT = """from pyscgi import *

import sys

ARGS = sys.argv[2:]

class TestHandler (SCGIHandler):
    def handle_request (self):
        body = "ARGS:" + "\\x1f".join (ARGS) + "\\x1e"
        self.send ("Content-Type: text/plain\\r\\n\\r\\n")
        self.send (body)

SCGIServerFork (TestHandler, port=int (sys.argv[1])).serve_forever ()
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Interpreter source direct argv execution"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return bool (look_for_python ())

    @staticmethod
    def _get (port):
        sock = socket.create_connection (("127.0.0.1", port), 2)
        try:
            sock.sendall (b"GET /argv394/ HTTP/1.0\r\nHost: localhost\r\n\r\n")
            data = b""
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                data += chunk
            return data
        finally:
            sock.close ()

    def Run (self, host, port):
        workdir = tempfile.mkdtemp (prefix="cherokee_argv_")
        marker = os.path.join (workdir, "must_not_exist")
        try:
            script_dir = os.path.join (workdir, "argv dir 'single'")
            os.makedirs (script_dir)
            shutil.copyfile (os.path.join (BASE_DIR, "pyscgi.py"),
                             os.path.join (script_dir, "pyscgi.py"))

            script_path = os.path.join (script_dir, "scgi script.py")
            with open (script_path, "wb") as fh:
                fh.write (SCRIPT.encode ("utf-8"))
            os.chmod (script_path, 0o755)

            args = [
                "arg with space",
                "",
                "arg'quote",
                'arg"double',
                "$(touch %s)" % marker,
                ";not-a-command",
            ]
            expected = ("ARGS:" + "\x1f".join (args) + "\x1e").encode ("utf-8")

            for server_cls in (LocalServer, LocalSupervisor):
                scgi_port = free_port ()
                interpreter = " ".join ([
                    quote_arg (look_for_python ()),
                    quote_arg (script_path),
                    quote_arg (str (scgi_port)),
                ] + [quote_arg (arg) for arg in args])

                extra_vserver = (
                    "source!394!type = interpreter\n"
                    "source!394!host = 127.0.0.1:%d\n"
                    "source!394!interpreter = %s\n"
                    "vserver!1!rule!3940!match = directory\n"
                    "vserver!1!rule!3940!match!directory = /argv394\n"
                    "vserver!1!rule!3940!handler = scgi\n"
                    "vserver!1!rule!3940!handler!balancer = round_robin\n"
                    "vserver!1!rule!3940!handler!balancer!source!1 = 394\n"
                    % (scgi_port, interpreter))

                with server_cls (extra_vserver=extra_vserver, tls=False) as srv:
                    if not srv.wait_ready ():
                        return -1
                    if not srv.wait_for (lambda p: (self._get (p).find (expected) != -1),
                                         timeout=12):
                        return -1
                    if os.path.exists (marker):
                        return -1
        finally:
            shutil.rmtree (workdir, ignore_errors=True)

        return 0
