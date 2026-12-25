from base import *

from tls_helpers import PacedClient
import ssl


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
        # A small receive buffer plus paced reads keeps the server's TLS
        # write path under backpressure; the response must still arrive
        # complete and end with a clean close_notify.
        try:
            with PacedClient (host, port, rcvbuf=4096, delay=0.002,
                              delay_every=8) as cli:
                cli.sendall (b"GET /tls330.bin HTTP/1.0\r\n"
                             b"Host: localhost\r\n\r\n")
                data  = cli.read_all ()
                clean = cli.stats["clean_close"]
        except (OSError, ssl.SSLError):
            return -1

        if not clean:
            return -1
        if b"\r\n\r\n" not in data:
            return -1

        header, body = data.split (b"\r\n\r\n", 1)
        if not header.startswith (b"HTTP/1.") or b" 200 " not in header:
            return -1
        if body != self.payload:
            return -1

        return 0
