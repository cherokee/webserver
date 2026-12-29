from base import *
from util import *

import os
import socket
import time

from tls_helpers import LocalServer

PART1   = ("first compressed chunk before sleep\n" * 16).encode ("utf-8")
PART2   = ("second compressed chunk after sleep\n" * 64).encode ("utf-8")
PAYLOAD = PART1 + PART2


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name              = "Brotli and Zstandard slow CGI sync flush"
        self.proxy_suitable    = False
        self.private_server    = True
        self.wrapper_sensitive = True

    def Precondition (self):
        return ((HAVE_BROTLI and brotli_decoder_available ()) or
                (HAVE_ZSTD and zstd_decoder_available ()))

    @staticmethod
    def _parse_chunks (raw):
        payload = bytearray ()
        pos = 0
        first = None
        while True:
            line_end = raw.find (b"\r\n", pos)
            if line_end < 0:
                return payload, pos, False, first
            size_text = raw[pos:line_end].split (b";", 1)[0].strip ()
            try:
                size = int (size_text, 16)
            except ValueError:
                raise RuntimeError ("bad chunk size: %r" % size_text)
            if len (raw) < line_end + 2 + size + 2:
                return payload, pos, False, first
            if size == 0:
                return payload, line_end + 2 + 2, True, first
            if first is None:
                first = len (raw)
            payload.extend (raw[line_end + 2:line_end + 2 + size])
            pos = line_end + 2 + size + 2

    @staticmethod
    def _connect_ok (port):
        sock = socket.create_connection (("127.0.0.1", port), 0.5)
        sock.close ()
        return True

    def _run_codec (self, codec, coding, decode):
        dirname = "slow387-" + codec
        script  = "slow.cgi"
        extra_vserver = """
vserver!1!rule!2!match = directory
vserver!1!rule!2!match!directory = /%(dirname)s
vserver!1!rule!2!handler = cgi
vserver!1!rule!2!encoder!%(codec)s = 1
""" % {"dirname": dirname, "codec": codec}
        with LocalServer (extra_vserver = extra_vserver, tls = False) as srv:
            d = os.path.join (srv.tempdir, "www", dirname)
            os.makedirs (d, exist_ok = True)
            tail_path = os.path.join (d, "tail.bin")
            with open (tail_path, "wb") as fh:
                fh.write (PART2)
            os.chmod (tail_path, 0o444)
            cgi = ("#!/bin/sh\n"
                   "echo 'Content-Type: text/plain'\n"
                   "echo\n"
                   "printf '%%s' '%s'\n"
                   "sleep 1\n"
                   "cat '%s'\n" % (PART1.decode ("ascii"), tail_path))
            cgi_path = os.path.join (d, script)
            with open (cgi_path, "w") as fh:
                fh.write (cgi)
            os.chmod (cgi_path, 0o755)

            if not srv.wait_for (self._connect_ok):
                raise AssertionError ("%s worker did not start" % codec)

            sock = socket.create_connection (("127.0.0.1", srv.port), 5)
            try:
                sock.sendall (
                    ("GET /%s/%s HTTP/1.1\r\n" % (dirname, script)).encode ("ascii") +
                    b"Host: localhost\r\n"
                    b"Connection: keep-alive\r\n"
                    + ("Accept-Encoding: %s\r\n\r\n" % coding).encode ("ascii"))
                raw = b""
                while b"\r\n\r\n" not in raw:
                    chunk = sock.recv (4096)
                    if not chunk:
                        raise AssertionError ("%s closed before headers" % codec)
                    raw += chunk
                header, rest = raw.split (b"\r\n\r\n", 1)
                header_text = header.decode ("latin1")
                if "200 OK" not in header_text.splitlines ()[0]:
                    raise AssertionError ("%s bad status: %s" %
                                          (codec, header_text.splitlines ()[0]))
                if ("Content-Encoding: %s" % coding) not in header_text:
                    raise AssertionError ("%s missing Content-Encoding" % codec)
                if "Transfer-Encoding: chunked" not in header_text:
                    raise AssertionError ("%s not chunked" % codec)

                raw = rest
                first_data = None
                done = False
                block = bytearray ()
                deadline = time.time () + 10.0
                while not done:
                    block, _consumed, done, _first = self._parse_chunks (raw)
                    if first_data is None and len (block) > 0:
                        first_data = time.time ()
                    if done:
                        break
                    if time.time () > deadline:
                        raise AssertionError ("%s timed out" % codec)
                    chunk = sock.recv (4096)
                    if not chunk:
                        raise AssertionError ("%s closed mid-body" % codec)
                    raw += chunk
                finished = time.time ()
            finally:
                sock.close ()

            if first_data is None:
                raise AssertionError ("%s no body data" % codec)
            if first_data > finished - 0.5:
                raise AssertionError ("%s data not delivered before EOF" % codec)
            body = decode (bytes (block))
            if body != PAYLOAD:
                raise AssertionError ("%s body mismatch" % codec)

    def Run (self, host, port):
        if HAVE_BROTLI and brotli_decoder_available ():
            self._run_codec ("brotli", "br", brotli_decompress)
        if HAVE_ZSTD and zstd_decoder_available ():
            self._run_codec ("zstd", "zstd", zstd_decompress)
        return 0
