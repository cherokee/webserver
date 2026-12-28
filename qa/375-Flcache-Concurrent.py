from base import *

import gzip
import http.client
import io
import threading
import zlib

DIR     = "flcache-concurrent375"
FILE    = "file.txt"
CONTENT = "Front-line cache concurrent body\n" * 128
DATA    = CONTENT.encode ("utf-8")

CONF = """
vserver!1!rule!3750!match = directory
vserver!1!rule!3750!match!directory = /%(DIR)s
vserver!1!rule!3750!handler = file
vserver!1!rule!3750!flcache = 1
vserver!1!rule!3750!flcache!policy = all_but_forbidden
vserver!1!rule!3750!encoder!gzip = 1
vserver!1!rule!3750!encoder!deflate = 1
""" % (globals())


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Front-line cache concurrent variants"
        self.conf           = CONF
        self.proxy_suitable = False
        self.expected_error = 200

    def Precondition (self):
        return HAVE_ZLIB and not self.is_ssl

    def Prepare (self, www):
        d = self.Mkdir (www, DIR)
        self.WriteFile (d, FILE, 0o444, CONTENT)

    @staticmethod
    def _decode (body, encoding):
        if encoding == "gzip":
            return gzip.GzipFile (fileobj = io.BytesIO (body), mode = "r").read ()
        if encoding == "deflate":
            return zlib.decompress (body, -zlib.MAX_WBITS)
        return body

    @staticmethod
    def _expected_encoding (ae):
        if ae is None:
            return None
        if ae == "gzip" or ae == "x-gzip":
            return "gzip"
        if ae == "deflate":
            return "deflate"
        if ae in ("deflate, gzip", "*"):
            return "gzip"
        if ae == "gzip;q=0":
            return None
        return None

    def Run (self, host, port):
        path     = "/%s/%s" % (DIR, FILE)
        variants = [None, "gzip", "deflate", "gzip;q=0",
                    "deflate, gzip", "*", "x-gzip", "deflate, gzip"]
        errors   = []
        lock     = threading.Lock ()
        timeout  = wrappers.scale_timeout (10)

        def worker (index):
            try:
                for step in range (16):
                    ae = variants[(index + step) % len (variants)]
                    headers = {"Host": "localhost", "Connection": "close"}
                    if ae is not None:
                        headers["Accept-Encoding"] = ae
                    conn = http.client.HTTPConnection (host, port, timeout = timeout)
                    try:
                        conn.request ("GET", path, headers = headers)
                        resp = conn.getresponse ()
                        body = resp.read ()
                        encoding = resp.getheader ("Content-Encoding")
                        status = resp.status
                    finally:
                        conn.close ()
                    if status != 200:
                        raise RuntimeError ("status %d for %r" % (status, ae))
                    expected = self._expected_encoding (ae)
                    if encoding != expected:
                        raise RuntimeError (
                            "encoding %r != %r for %r" % (encoding, expected, ae))
                    if self._decode (body, encoding) != DATA:
                        raise RuntimeError ("body mismatch for %r" % (ae,))
            except Exception as exc:
                with lock:
                    errors.append (str (exc))

        # Populate all three variants first so concurrent hits are
        # deterministic (identity is the fallback while a variant is
        # still being stored).
        for ae in ("deflate", "gzip", None):
            headers = {"Host": "localhost", "Connection": "close"}
            if ae is not None:
                headers["Accept-Encoding"] = ae
            conn = http.client.HTTPConnection (host, port, timeout = timeout)
            try:
                conn.request ("GET", path, headers = headers)
                resp = conn.getresponse ()
                resp.read ()
                if resp.status != 200:
                    return -1
            finally:
                conn.close ()

        threads = [threading.Thread (target = worker, args = (i,))
                   for i in range (6)]
        for thread in threads:
            thread.start ()
        for thread in threads:
            thread.join (timeout * 4)
        for thread in threads:
            if thread.is_alive ():
                return -1
        if errors:
            return -1
        return 0
