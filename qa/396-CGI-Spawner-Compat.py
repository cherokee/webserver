from base import *

import os
import socket

from tls_helpers import LocalSupervisor


SCRIPT = """#!/bin/sh
echo "Content-Type: text/plain"
echo
echo "CGI-SPAWNER-OK"
"""

NOSHEBANG_SCRIPT = """echo "Content-Type: text/plain"
echo
echo "CGI-SPAWNER-NOSHEBANG-OK"
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "CGI spawner keeps shell execution semantics"
        self.proxy_suitable = False
        self.private_server = True

    @staticmethod
    def _get (port, path):
        sock = socket.create_connection (("127.0.0.1", port), 2)
        try:
            sock.sendall (("GET %s HTTP/1.0\r\nHost: localhost\r\n\r\n" % path).encode ())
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
        extra_vserver = (
            "vserver!1!rule!3960!match = directory\n"
            "vserver!1!rule!3960!match!directory = /cgi396\n"
            "vserver!1!rule!3960!handler = cgi\n")

        with LocalSupervisor (extra_vserver=extra_vserver, tls=False) as srv:
            if not srv.wait_ready ():
                return -1

            cgi_dir = os.path.join (srv.tempdir, "www", "cgi396")
            os.makedirs (cgi_dir)
            with open (os.path.join (cgi_dir, "script"), "wb") as fh:
                fh.write (SCRIPT.encode ("utf-8"))
            os.chmod (os.path.join (cgi_dir, "script"), 0o755)

            with open (os.path.join (cgi_dir, "noshebang"), "wb") as fh:
                fh.write (NOSHEBANG_SCRIPT.encode ("utf-8"))
            os.chmod (os.path.join (cgi_dir, "noshebang"), 0o755)

            if not srv.wait_for (
                    lambda p: b"CGI-SPAWNER-OK" in self._get (p, "/cgi396/script"),
                    timeout=12):
                return -1

            if not srv.wait_for (
                    lambda p: b"CGI-SPAWNER-NOSHEBANG-OK" in self._get (p, "/cgi396/noshebang"),
                    timeout=12):
                return -1

        return 0
