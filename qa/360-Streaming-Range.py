# -*- coding: utf-8 -*-

import os
from base import *
from conf import CHEROKEE_MODS
import media_helpers

CONF = """
vserver!1!rule!3600!match = directory
vserver!1!rule!3600!match!directory = /media360
vserver!1!rule!3600!handler = streaming

vserver!1!rule!3601!match = directory
vserver!1!rule!3601!match!directory = /plainfile360
vserver!1!rule!3601!handler = file
"""

BIG_SIZE = 16385
BIG_DATA = bytes((i * 7 + 3) % 251 for i in range(BIG_SIZE))


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Streaming handler: HTTP Range delivery"
        self.proxy_suitable = False
        if media_helpers.plugin_available (CHEROKEE_MODS):
            self.conf = CONF

    def Precondition (self):
        return (media_helpers.plugin_available (CHEROKEE_MODS) and
                media_helpers.available())

    def Prepare (self, www):
        self.paths = media_helpers.prepare_fixtures (
            self, www, "media360",
            ["test.mp4", "notmedia.mp4", "playlist.m3u8"])

        with open (self.paths["test.mp4"], "rb") as f:
            self.mp4 = f.read()

        self.Mkdir (www, "plainfile360")
        self.WriteFile (www, "plainfile360/big.bin", 0o444, BIG_DATA)

    def _check (self, condition, message):
        if not condition:
            raise AssertionError (message)

    def Run (self, host, port):
        req = lambda *a, **kw: media_helpers.request (self, host, port, *a, **kw)

        mp4  = self.mp4
        size = len (mp4)
        path = "/media360/test.mp4"

        # Full 200 response, headers and exact body
        st, h, b = req ("GET", path)
        self._check (st == 200, "plain GET status %d" % st)
        self._check (b == mp4, "plain GET body mismatch")
        self._check (h.get ("accept-ranges") == "bytes", "missing Accept-Ranges")
        self._check (h.get ("content-length") == str (size), "bad Content-Length")
        self._check ("content-range" not in h, "unexpected Content-Range")

        # Suffix range
        st, h, b = req ("GET", path, {"Range": "bytes=-100"})
        self._check (st == 206, "suffix range status %d" % st)
        self._check (h.get ("content-range") ==
                     "bytes %d-%d/%d" % (size - 100, size - 1, size),
                     "suffix Content-Range: %s" % h.get ("content-range"))
        self._check (b == mp4[-100:], "suffix range body mismatch")

        # Open ended range
        st, h, b = req ("GET", path, {"Range": "bytes=25-"})
        self._check (st == 206, "open range status %d" % st)
        self._check (h.get ("content-range") ==
                     "bytes 25-%d/%d" % (size - 1, size),
                     "open range Content-Range: %s" % h.get ("content-range"))
        self._check (b == mp4[25:], "open range body mismatch")

        # Closed range
        st, h, b = req ("GET", path, {"Range": "bytes=10-29"})
        self._check (st == 206, "closed range status %d" % st)
        self._check (h.get ("content-range") ==
                     "bytes 10-29/%d" % size,
                     "closed range Content-Range: %s" % h.get ("content-range"))
        self._check (b == mp4[10:30], "closed range body mismatch")

        # Unsatisfiable ranges answer 416 with the complete length
        for header in ("bytes=%d-" % size,
                       "bytes=%d-%d" % (size, size + 5),
                       "bytes=-0"):
            st, h, b = req ("GET", path, {"Range": header})
            self._check (st == 416, "%s status %d" % (header, st))
            self._check (h.get ("content-range") == "bytes */%d" % size,
                         "%s Content-Range: %s" %
                         (header, h.get ("content-range")))

        # Multiple ranges are ignored and the full body is served
        for header in ("bytes=0-9, 20-29", "bytes=0-9,,20-29"):
            st, h, b = req ("GET", path, {"Range": header})
            self._check (st == 200, "%s status %d" % (header, st))
            self._check (b == mp4, "%s body mismatch" % header)
            self._check ("content-range" not in h,
                         "%s returned Content-Range" % header)

        # Empty list elements are ignored; a single spec still wins
        for header in ("bytes=0-9,", "bytes=,0-9,", "bytes=0-9, ,"):
            st, h, b = req ("GET", path, {"Range": header})
            self._check (st == 206, "%s status %d" % (header, st))
            self._check (h.get ("content-range") == "bytes 0-9/%d" % size,
                         "%s Content-Range: %s" %
                         (header, h.get ("content-range")))
            self._check (b == mp4[:10], "%s body mismatch" % header)

        # Invalid specifiers and unsupported units are ignored
        for header in ("bytes=abc", "bytes=5-3", "bytes=1.5", "bytes=",
                       "items=0-9"):
            st, h, b = req ("GET", path, {"Range": header})
            self._check (st == 200, "%s status %d" % (header, st))
            self._check (b == mp4, "%s body mismatch" % header)
            self._check ("content-range" not in h,
                         "%s returned Content-Range" % header)

        # The range unit is matched case-insensitively
        st, h, b = req ("GET", path, {"Range": "Bytes=0-9"})
        self._check (st == 206 and b == mp4[:10],
                     "case-insensitive unit: status %d, %d bytes" %
                     (st, len (b)))
        self._check (h.get ("content-range") == "bytes 0-9/%d" % size,
                     "case-insensitive Content-Range: %s" %
                     h.get ("content-range"))

        # A suffix longer than the file selects the whole representation
        st, h, b = req ("GET", path, {"Range": "bytes=-%d" % (size + 100)})
        self._check (st == 206, "oversized suffix status %d" % st)
        self._check (h.get ("content-range") ==
                     "bytes 0-%d/%d" % (size - 1, size),
                     "oversized suffix Content-Range: %s" %
                     h.get ("content-range"))
        self._check (b == mp4, "oversized suffix body mismatch")

        # HEAD requests
        st, h, b = req ("HEAD", path)
        self._check (st == 200 and b == b"", "HEAD status/body: %d/%d" %
                     (st, len (b)))
        self._check (h.get ("content-length") == str (size),
                     "HEAD Content-Length: %s" % h.get ("content-length"))
        self._check (h.get ("accept-ranges") == "bytes",
                     "HEAD missing Accept-Ranges")

        st, h, b = req ("HEAD", path, {"Range": "bytes=5-14"})
        self._check (st == 206 and b == b"", "HEAD range status/body: %d/%d" %
                     (st, len (b)))
        self._check (h.get ("content-range") == "bytes 5-14/%d" % size,
                     "HEAD range Content-Range: %s" % h.get ("content-range"))
        self._check (h.get ("content-length") == "10",
                     "HEAD range Content-Length: %s" % h.get ("content-length"))

        # Keep-alive reuse after a partial response
        conn = media_helpers.Connection (self, host, port)
        try:
            conn.request ("GET", path, {"Range": "bytes=30-49"})
            st, h, b = conn.response ()
            self._check (st == 206 and b == mp4[30:50],
                         "keep-alive first response mismatch")
            conn.request ("GET", path, {"Connection": "close"})
            st, h, b = conn.response ()
            self._check (st == 200 and b == mp4,
                         "keep-alive second response mismatch")
        finally:
            conn.close ()

        # Conditional requests
        st, h, b = req ("GET", path)
        etag = h.get ("etag")
        self._check (etag is not None, "no ETag in response")

        st, h, b = req ("GET", path, {"If-None-Match": etag})
        self._check (st == 304 and b == b"",
                     "If-None-Match status/body: %d/%d" % (st, len (b)))

        st, h, b = req ("GET", path, {"Range": "bytes=0-9",
                                      "If-Range": '"bogus=1"'})
        self._check (st == 200 and b == mp4,
                     "If-Range mismatch: %d/%d" % (st, len (b)))

        st, h, b = req ("GET", path, {"Range": "bytes=0-9",
                                      "If-Range": etag})
        self._check (st == 206 and b == mp4[:10],
                     "If-Range match: %d/%d" % (st, len (b)))

        # Unprobeable files are served unshaped and reject ?t=
        for name, data in (("notmedia.mp4", b"not a media file\n"),
                           ("playlist.m3u8",
                            b"#EXTM3U\n#EXTINF:1,\ntest.mp4\n")):
            st, h, b = req ("GET", "/media360/" + name)
            self._check (st == 200 and b == data,
                         "%s plain GET: %d/%d" % (name, st, len (b)))
            st, h, b = req ("GET", "/media360/%s?t=1" % name)
            self._check (st == 416, "%s ?t= status %d" % (name, st))
            self._check (h.get ("content-range") == "bytes */%d" % len (data),
                         "%s 416 Content-Range: %s" %
                         (name, h.get ("content-range")))

        # Legacy ?start= is ignored
        st, h, b = req ("GET", path + "?start=123")
        self._check (st == 200 and b == mp4,
                     "?start= ignored: %d/%d" % (st, len (b)))

        # Static file handler: 16 KiB + 1 boundary and multi-range
        st, h, b = req ("GET", "/plainfile360/big.bin")
        self._check (st == 200 and b == BIG_DATA,
                     "big file boundary: status %d, %d of %d bytes" %
                     (st, len (b), BIG_SIZE))
        self._check (h.get ("accept-ranges") == "bytes",
                     "static file missing Accept-Ranges")

        st, h, b = req ("GET", "/plainfile360/big.bin",
                        {"Range": "bytes=0-9, 20-29"})
        self._check (st == 200 and b == BIG_DATA,
                     "static multi-range: status %d, %d bytes" % (st, len (b)))

        st, h, b = req ("GET", "/plainfile360/big.bin",
                        {"Range": "bytes=abc"})
        self._check (st == 200 and b == BIG_DATA,
                     "static invalid range: status %d, %d bytes" %
                     (st, len (b)))

        st, h, b = req ("GET", "/plainfile360/big.bin",
                        {"Range": "bytes=-0"})
        self._check (st == 416,
                     "static zero suffix status %d" % st)
        self._check (h.get ("content-range") == "bytes */%d" % BIG_SIZE,
                     "static zero suffix Content-Range: %s" %
                     h.get ("content-range"))

        return 0
