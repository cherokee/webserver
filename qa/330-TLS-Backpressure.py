from base import *

from tls_helpers import connect
import socket
import ssl
import time


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS slow-reader backpressure and close_notify"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def Prepare (self, www):
        self.payload = bytes (range (256)) * 4096     # 1 MiB
        self.WriteFile (www, "tls330.bin", 0o644, self.payload)

    def Run (self, host, port):
        raw = socket.socket (socket.AF_INET, socket.SOCK_STREAM)
        raw.setsockopt (socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        raw.settimeout (10)
        try:
            raw.connect ((host, port))
            ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode    = ssl.CERT_NONE
            sock = ctx.wrap_socket (raw, server_hostname=None,
                                    suppress_ragged_eofs=False)
        except Exception:
            raw.close ()
            return -1

        chunks = []
        received = 0
        reads = 0
        try:
            sock.sendall (b"GET /tls330.bin HTTP/1.0\r\n"
                          b"Host: localhost\r\n\r\n")
            while True:
                chunk = sock.recv (4096)
                if not chunk:
                    break
                chunks.append (chunk)
                received += len (chunk)
                reads += 1
                # Slow the reader enough to keep the server's TLS write
                # path under backpressure.
                if reads % 8 == 0:
                    time.sleep (0.002)
        except Exception:
            sock.close ()
            return -1
        sock.close ()

        data = b"".join (chunks)
        if b"\r\n\r\n" not in data:
            return -1
        header, body = data.split (b"\r\n\r\n", 1)
        if not header.startswith (b"HTTP/1.") or b" 200 " not in header:
            return -1
        if body != self.payload:
            return -1

        return 0
