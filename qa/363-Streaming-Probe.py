# -*- coding: utf-8 -*-

import os
import re
import shutil
import threading
from email.utils import formatdate

from base import *
from conf import CHEROKEE_MODS
import media_helpers

CONF = """
vserver!1!rule!3630!match = directory
vserver!1!rule!3630!match!directory = /media363
vserver!1!rule!3630!handler = streaming
"""

CONTENT_RANGE = re.compile (r"^bytes (\d+)-(\d+)/(\d+)$")
EVICT_ENTRIES = 513


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Streaming handler: probe cache behaviour"
        self.proxy_suitable = False
        if media_helpers.plugin_available (CHEROKEE_MODS):
            self.conf = CONF

    def Precondition (self):
        return (media_helpers.plugin_available (CHEROKEE_MODS) and
                media_helpers.available())

    def _check (self, condition, message):
        if not condition:
            raise AssertionError (message)

    def _set_mtime (self, path, seconds):
        os.utime (path, (seconds, seconds))

    def _read (self, path):
        with open (path, "rb") as f:
            return f.read ()

    def Prepare (self, www):
        self.paths = media_helpers.prepare_fixtures (
            self, www, "media363",
            ["test.mp4", "test-fast.mp4", "notmedia.mp4", "test.aac"])
        self.ffprobe = shutil.which ("ffprobe")
        self.aac_data = self._read (self.paths["test.aac"])

    def Run (self, host, port):
        req = lambda *a, **kw: media_helpers.request (self, host, port, *a, **kw)

        media = os.path.dirname (self.paths["test.mp4"])

        # Negative cache: an identity that already failed is not probed
        # again until size, inode or mtime change.
        neg = os.path.join (media, "negcache.mp4")
        size = len (self.aac_data)
        with open (neg, "wb") as f:
            f.write (b'X' * size)
        os.chmod (neg, 0o644)
        self._set_mtime (neg, 1700000000)

        st, h, b = req ("GET", "/media363/negcache.mp4?t=1")
        self._check (st == 416, "negative probe status %d" % st)
        self._check (h.get ("content-range") == "bytes */%d" % size,
                     "negative probe Content-Range %s" %
                     h.get ("content-range"))

        # Replace the contents in place keeping inode, size and mtime.
        with open (neg, "wb") as f:
            f.write (self.aac_data)
        self._set_mtime (neg, 1700000000)

        st, h, b = req ("GET", "/media363/negcache.mp4?t=1")
        self._check (st == 416,
                     "negative cache not honoured: status %d" % st)

        # Changing the identity invalidates the negative entry.
        self._set_mtime (neg, 1700000002)
        st, h, body = req ("GET", "/media363/negcache.mp4?t=1")
        self._check (st == 206, "negative entry never invalidated: %d" % st)
        match = CONTENT_RANGE.match (h.get ("content-range") or "")
        self._check (match is not None, "bad Content-Range %s" %
                     h.get ("content-range"))
        start = int (match.group (1))
        self._check (body == self.aac_data[start:],
                     "invalidated seek body mismatch at %d" % start)

        # Positive cache invalidation after a file replacement.
        repl = os.path.join (media, "replace.mp4")
        shutil.copyfile (self.paths["test.mp4"], repl)
        os.chmod (repl, 0o644)
        self._set_mtime (repl, 1700000010)
        old_data = self._read (repl)

        st, h, body = req ("GET", "/media363/replace.mp4?t=1")
        self._check (st == 206, "initial ?t= status %d" % st)
        start_a = int (CONTENT_RANGE.match (
            h.get ("content-range") or "").group (1))
        self._check (body == old_data[start_a:],
                     "initial ?t= body mismatch")
        media_helpers.check_offset_time (
            self.ffprobe, repl, start_a, 1.0)

        # Replace with different media (different size and content).
        new_data = self.aac_data
        with open (repl, "wb") as f:
            f.write (new_data)
        self._set_mtime (repl, 1700000020)
        st, h, body = req ("GET", "/media363/replace.mp4?t=1")
        self._check (st == 206, "replaced ?t= status %d" % st)
        start_b = int (CONTENT_RANGE.match (
            h.get ("content-range") or "").group (1))
        self._check (body == new_data[start_b:],
                     "replaced ?t= body mismatch")
        media_helpers.check_offset_time (
            self.ffprobe, repl, start_b, 1.0)

        # HEAD without ?t= must not probe: a HEAD on an unprobeable
        # identity followed by an in-place replacement would hit a cached
        # negative result if the HEAD had probed.
        head_neg = os.path.join (media, "head-noprobe.mp4")
        with open (head_neg, "wb") as f:
            f.write (b'X' * len (self.aac_data))
        os.chmod (head_neg, 0o644)
        self._set_mtime (head_neg, 1700000030)
        st, h, b = req ("HEAD", "/media363/head-noprobe.mp4")
        self._check (st == 200 and b == b"",
                     "HEAD no-probe request: status %d body %d" %
                     (st, len (b)))
        with open (head_neg, "wb") as f:
            f.write (self.aac_data)
        self._set_mtime (head_neg, 1700000030)
        st, h, body = req ("GET", "/media363/head-noprobe.mp4?t=1")
        self._check (st == 206,
                     "HEAD probed the media (negative cache hit): status %d" % st)

        # A matching conditional (304) must win before probing.
        cond_neg = os.path.join (media, "cond-noprobe.mp4")
        with open (cond_neg, "wb") as f:
            f.write (b'X' * len (self.aac_data))
        os.chmod (cond_neg, 0o644)
        self._set_mtime (cond_neg, 1700000040)
        future = formatdate (2000000000, usegmt=True)
        st, h, b = req ("GET", "/media363/cond-noprobe.mp4?t=1",
                        {"If-Modified-Since": future})
        self._check (st == 304 and b == b"",
                     "conditional before probe: status %d body %d" %
                     (st, len (b)))
        with open (cond_neg, "wb") as f:
            f.write (self.aac_data)
        self._set_mtime (cond_neg, 1700000040)
        st, h, body = req ("GET", "/media363/cond-noprobe.mp4?t=1")
        self._check (st == 206,
                     "conditional 304 probed the media (negative cache hit): status %d" % st)

        # Malformed media is served unshaped and rejects ?t=.
        st, h, b = req ("GET", "/media363/notmedia.mp4")
        self._check (st == 200 and b == b"not a media file\n",
                     "malformed GET: %d/%d" % (st, len (b)))
        st, h, b = req ("GET", "/media363/notmedia.mp4?t=1")
        self._check (st == 416, "malformed ?t= status %d" % st)

        # Concurrent requests share the cache safely.
        with open (self.paths["test.mp4"], "rb") as f:
            mp4 = f.read ()
        errors = []

        def worker (index):
            try:
                for _ in range (3):
                    if index % 3 == 0:
                        st, h, b = req (
                            "GET", "/media363/test.mp4?t=1")
                        if st != 206:
                            errors.append ("seek status %d" % st)
                    elif index % 3 == 1:
                        st, h, b = req ("GET", "/media363/test-fast.mp4")
                        if st != 200 or len (b) == 0:
                            errors.append ("fast status %d" % st)
                    else:
                        st, h, b = req ("GET", "/media363/notmedia.mp4")
                        if st != 200:
                            errors.append ("bad status %d" % st)
            except Exception as exc:
                errors.append (str (exc))

        threads = [threading.Thread (target=worker, args=(i,))
                   for i in range (8)]
        for t in threads:
            t.start ()
        for t in threads:
            t.join ()
        self._check (not errors, "concurrent request errors: %r" % errors[:3])

        st, h, b = req ("GET", "/media363/test.mp4")
        self._check (st == 200 and b == mp4,
                     "follow-up request failed: %d/%d" % (st, len (b)))

        # Bounded cache: 513 distinct negative identities must evict the
        # oldest one, so replacing it in place is probed again.
        evict_dir = os.path.join (media, "evict")
        os.makedirs (evict_dir, exist_ok=True)
        evict0 = os.path.join (evict_dir, "e0.mp4")
        with open (evict0, "wb") as f:
            f.write (b'X' * len (self.aac_data))
        os.chmod (evict0, 0o644)
        self._set_mtime (evict0, 1700000100)
        for i in range (1, EVICT_ENTRIES):
            path = os.path.join (evict_dir, "e%d.mp4" % i)
            with open (path, "wb") as f:
                f.write (b'X')
            os.chmod (path, 0o644)
            self._set_mtime (path, 1700000100)

        for i in range (EVICT_ENTRIES):
            st, h, b = req ("GET", "/media363/evict/e%d.mp4?t=1" % i)
            self._check (st == 416, "evict fill %d status %d" % (i, st))

        with open (evict0, "wb") as f:
            f.write (self.aac_data)
        self._set_mtime (evict0, 1700000100)
        st, h, body = req ("GET", "/media363/evict/e0.mp4?t=1")
        self._check (st == 206,
                     "oldest negative entry was not evicted: status %d" % st)
        session_start = int (CONTENT_RANGE.match (
            h.get ("content-range") or "").group (1))
        self._check (body == self.aac_data[session_start:],
                     "evicted entry body mismatch")

        return 0
