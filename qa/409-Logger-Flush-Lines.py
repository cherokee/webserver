from base import *

from tls_helpers import LocalServer
import os
import socket
import time
import wrappers


BUFSIZE  = 5000
PATH     = "/" + ("a" * 99)
LINE     = (PATH + "\n").encode ()
REQUESTS = 50               # 50 * 101 = 5050 bytes, just over BUFSIZE


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Access log flush writes whole log lines"
        self.proxy_suitable = False
        self.private_server = True

    def _logger (self, log):
        return ("vserver!1!logger = custom\n"
                "vserver!1!logger!access!type = file\n"
                "vserver!1!logger!access!filename = %s\n"
                "vserver!1!logger!access!bufsize = %d\n"
                "vserver!1!logger!access_template = ${request}\n"
                % (log, BUFSIZE))

    @staticmethod
    def _get (port, path):
        sock = socket.create_connection (("127.0.0.1", port),
                                         wrappers.scale_timeout (4))
        try:
            sock.settimeout (wrappers.scale_timeout (4))
            sock.sendall (("GET %s HTTP/1.1\r\nHost: localhost\r\n"
                           "Connection: close\r\n\r\n" % path).encode ())
            while sock.recv (4096):
                pass
        finally:
            sock.close ()

    @staticmethod
    def _wait_log (log, timeout=6.0):
        deadline = time.time () + wrappers.scale_timeout (timeout)
        while time.time () < deadline:
            if os.path.exists (log):
                with open (log, "rb") as f:
                    data = f.read ()
                if data:
                    return data
            time.sleep (0.05)
        return b""

    def Run (self, host, port):
        log = os.path.join (self.tmp, "access409.log")
        if os.path.exists (log):
            os.unlink (log)

        with LocalServer (extra_vserver=self._logger (log),
                          extra_server="server!log_flush_lapse = 3600",
                          tls=False) as srv:
            if not srv.wait_ready ():
                return -1

            # Serve the long path so every request is a successful,
            # ordinary file response.
            target = os.path.join (srv.tempdir, "www", PATH[1:])
            with open (target, "wb") as f:
                f.write (b"409\n")

            for _ in range (REQUESTS):
                self._get (srv.port, PATH)

            # Read while the worker is still running: the periodic flush
            # is an hour away, so only the threshold flush can have run.
            data = self._wait_log (log)

        if data != LINE * REQUESTS:
            return -1
        return 0
