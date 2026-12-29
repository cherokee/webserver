from base import *

import os
import socket

from tls_helpers import LocalServer


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Invalid encoder compression level"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return HAVE_ZLIB

    @staticmethod
    def _probe_gzip (port):
        sock = socket.create_connection (("127.0.0.1", port), 2)
        try:
            sock.sendall (
                b"GET /empty366/file.txt HTTP/1.0\r\n"
                b"Host: localhost\r\n"
                b"Accept-Encoding: gzip\r\n\r\n")
            data = b""
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                data += chunk
        finally:
            sock.close ()
        head = data.split (b"\r\n\r\n", 1)[0]
        return (b" 200 " in head.split (b"\r\n", 1)[0] and
                b"Content-Encoding: gzip" in head)

    def Run (self, host, port):
        # An empty compression_level behaves like an absent value (default).
        empty_vserver = (
            "vserver!1!rule!2!match = directory\n"
            "vserver!1!rule!2!match!directory = /empty366\n"
            "vserver!1!rule!2!handler = file\n"
            "vserver!1!rule!2!encoder!gzip = 1\n"
            "vserver!1!rule!2!encoder!gzip!compression_level = \n")
        with LocalServer (extra_vserver = empty_vserver, tls = False) as srv:
            empty_dir = os.path.join (srv.tempdir, "www", "empty366")
            os.makedirs (empty_dir, exist_ok = True)
            with open (os.path.join (empty_dir, "file.txt"), "wb") as fh:
                fh.write (b"\n".join (b"empty-level payload line " + bytes ([i])
                                      for i in range (128)))
            if not srv.wait_for (lambda port: self._probe_gzip (port)):
                return -1

        cases = [
            ("gzip", "10"),
            ("gzip", "-1"),
            ("gzip", "not-a-number"),
            ("deflate", "10"),
        ]
        for codec, value in cases:
            vserver = (
                "vserver!1!rule!1!match = default\n"
                "vserver!1!rule!1!encoder!%s = 1\n"
                "vserver!1!rule!1!encoder!%s!compression_level = %s\n"
                % (codec, codec, value))
            rc, output = LocalServer (
                extra_vserver = vserver, tls = False).expect_failure ()
            if rc is None:
                return -1
            flat = " ".join (output.split ())
            if "Invalid compression level" not in flat:
                return -1
        return 0
