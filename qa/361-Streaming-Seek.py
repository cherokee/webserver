# -*- coding: utf-8 -*-

import re
import shutil
from base import *
from conf import CHEROKEE_MODS
import media_helpers

CONF = """
vserver!1!rule!3610!match = directory
vserver!1!rule!3610!match!directory = /media361
vserver!1!rule!3610!handler = streaming
"""

FIXTURES = [
    "test.mp4", "test-fast.mp4", "test-frag.mp4", "test.mkv",
    "test.webm", "test.mp3", "test.opus.ogg", "test.flac",
    "test.wav", "test.aac", "test.m4a",
]

CONTENT_RANGE = re.compile (r"^bytes (\d+)-(\d+)/(\d+)$")


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Streaming handler: time seek and HTTP matrix"
        self.proxy_suitable = False
        if media_helpers.plugin_available (CHEROKEE_MODS):
            self.conf = CONF

    def Precondition (self):
        return (media_helpers.plugin_available (CHEROKEE_MODS) and
                media_helpers.available())

    def Prepare (self, www):
        self.paths = media_helpers.prepare_fixtures (
            self, www, "media361", FIXTURES + ["notmedia.mp4"])
        self.ffprobe = shutil.which ("ffprobe")

    def _check (self, condition, message):
        if not condition:
            raise AssertionError (message)

    def _parse_range (self, header, size, label):
        self._check (header is not None, "%s: missing Content-Range" % label)
        match = CONTENT_RANGE.match (header)
        self._check (match is not None,
                     "%s: malformed Content-Range %r" % (label, header))
        start, end, total = (int (x) for x in match.groups ())
        self._check (total == size, "%s: Content-Range total %d != %d" %
                     (label, total, size))
        self._check (end == size - 1, "%s: Content-Range end %d" % (label, end))
        self._check (start < size, "%s: Content-Range start out of file" % label)
        return start, end, total

    def Run (self, host, port):
        req = lambda *a, **kw: media_helpers.request (self, host, port, *a, **kw)

        # Every supported container maps ?t= to a valid byte offset
        for name in FIXTURES:
            with open (self.paths[name], "rb") as f:
                data = f.read ()
            size = len (data)
            path = "/media361/" + name

            st, h, b = req ("GET", path + "?t=1")
            self._check (st == 206, "%s ?t=1 status %d" % (name, st))
            start, end, total = self._parse_range (
                h.get ("content-range"), size, name + " ?t=1")
            self._check (h.get ("content-length") == str (size - start),
                         "%s ?t=1 Content-Length %s" %
                         (name, h.get ("content-length")))
            self._check (b == data[start:],
                         "%s ?t=1 body mismatch at %d" % (name, start))
            media_helpers.check_offset_time (
                self.ffprobe, self.paths[name], start, 1.0)

            # HEAD computes the same headers without a body
            st, h, b = req ("HEAD", path + "?t=1")
            self._check (st == 206 and b == b"",
                         "%s HEAD ?t=1: status %d body %d" %
                         (name, st, len (b)))
            self._check (h.get ("content-range") ==
                         "bytes %d-%d/%d" % (start, end, total),
                         "%s HEAD Content-Range %s" %
                         (name, h.get ("content-range")))
            self._check (h.get ("content-length") == str (size - start),
                         "%s HEAD Content-Length %s" %
                         (name, h.get ("content-length")))

            # A time past the media duration is not satisfiable
            st, h, b = req ("GET", path + "?t=3600")
            self._check (st == 416, "%s ?t=3600 status %d" % (name, st))
            self._check (h.get ("content-range") == "bytes */%d" % size,
                         "%s ?t=3600 Content-Range %s" %
                         (name, h.get ("content-range")))

        main_path = "/media361/test.mp4"
        with open (self.paths["test.mp4"], "rb") as f:
            mp4 = f.read ()
        size = len (mp4)

        # Fractional time values
        st, h, b = req ("GET", main_path + "?t=0.5")
        self._check (st == 206, "?t=0.5 status %d" % st)
        start, end, total = self._parse_range (
            h.get ("content-range"), size, "?t=0.5")
        self._check (b == mp4[start:], "?t=0.5 body mismatch")
        media_helpers.check_offset_time (
            self.ffprobe, self.paths["test.mp4"], start, 0.5)

        # Out of integer range numeric time
        st, h, b = req ("GET", main_path + "?t=99999999999999999999999")
        self._check (st == 416, "overflow ?t= status %d" % st)
        self._check (h.get ("content-range") == "bytes */%d" % size,
                     "overflow ?t= Content-Range %s" %
                     (h.get ("content-range")))

        # Malformed times are bad requests
        for value in ("t=abc", "t=-1", "t=1e3", "t=1,5", "t=NaN",
                      "t=inf", "t=", "t=+1", "t=1.2.3", "t"):
            st, h, b = req ("GET", main_path + "?" + value)
            self._check (st == 400, "%s status %d" % (value, st))

        # A Range header takes precedence over ?t=
        st, h, b = req ("GET", main_path + "?t=1",
                        {"Range": "bytes=0-9"})
        self._check (st == 206 and b == mp4[:10],
                     "Range precedence body: status %d, %d bytes" %
                     (st, len (b)))
        self._check (h.get ("content-range") == "bytes 0-9/%d" % size,
                     "Range precedence Content-Range %s" %
                     (h.get ("content-range")))

        st, h, b = req ("GET", main_path + "?t=abc",
                        {"Range": "bytes=0-9"})
        self._check (st == 206 and b == mp4[:10],
                     "Range + malformed ?t=: status %d, %d bytes" %
                     (st, len (b)))

        # Conditional validator wins before probing
        st, h, b = req ("GET", main_path)
        etag = h.get ("etag")
        self._check (st == 200 and etag is not None, "no ETag for test.mp4")

        st, h, b = req ("GET", main_path + "?t=1",
                        {"If-None-Match": etag})
        self._check (st == 304 and b == b"",
                     "If-None-Match ?t=1: status %d, %d bytes" %
                     (st, len (b)))

        st, h, b = req ("GET", "/media361/notmedia.mp4")
        self._check (st == 200, "notmedia GET status %d" % st)
        unm_etag = h.get ("etag")
        self._check (unm_etag is not None, "no ETag for notmedia.mp4")

        st, h, b = req ("GET", "/media361/notmedia.mp4?t=1",
                        {"If-None-Match": unm_etag})
        self._check (st == 304 and b == b"",
                     "conditional before probe: status %d, %d bytes" %
                     (st, len (b)))

        # OPTIONS ignores ?t=, even malformed values
        st, h, b = req ("OPTIONS", main_path + "?t=abc")
        self._check (st == 200 and b == b"",
                     "OPTIONS ?t=abc: status %d, %d bytes" % (st, len (b)))

        return 0
