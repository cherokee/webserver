# -*- coding: utf-8 -*-

import os
import shutil
import socket
import time

from base import *
from conf import CHEROKEE_MODS
from tls_helpers import LocalServer
import media_helpers

VSERVER = """
vserver!1!rule!3620!match = directory
vserver!1!rule!3620!match!directory = /media362
vserver!1!rule!3620!handler = streaming
vserver!1!rule!3620!handler!rate = 1
vserver!1!rule!3620!handler!rate_factor = 1.1
vserver!1!rule!3620!handler!rate_boost = 5

vserver!1!rule!3621!match = directory
vserver!1!rule!3621!match!directory = /media362-burst0
vserver!1!rule!3621!handler = streaming
vserver!1!rule!3621!handler!rate = 1
vserver!1!rule!3621!handler!rate_factor = 1.1
vserver!1!rule!3621!handler!rate_boost = 0

vserver!1!rule!3622!match = directory
vserver!1!rule!3622!match!directory = /media362-timeout
vserver!1!rule!3622!timeout = 1
vserver!1!rule!3622!handler = streaming
vserver!1!rule!3622!handler!rate = 1
vserver!1!rule!3622!handler!rate_factor = 1.1
vserver!1!rule!3622!handler!rate_boost = 0

vserver!1!rule!3623!match = directory
vserver!1!rule!3623!match!directory = /media362-cap
vserver!1!rule!3623!handler = streaming
vserver!1!rule!3623!handler!rate = 1
vserver!1!rule!3623!handler!rate_factor = 10
vserver!1!rule!3623!handler!rate_boost = 0
vserver!1!rule!3623!handler!rate_cap = 400000

vserver!1!rule!3624!match = directory
vserver!1!rule!3624!match!directory = /media362-norate
vserver!1!rule!3624!handler = streaming
vserver!1!rule!3624!handler!rate = 0

vserver!1!rule!3625!match = directory
vserver!1!rule!3625!match!directory = /media362-file
vserver!1!rule!3625!handler = file
"""

DIRS = [
    "media362",
    "media362-burst0",
    "media362-timeout",
    "media362-cap",
    "media362-norate",
    "media362-file",
]

CAP_BITS = 400000


def timed_get(host, port, path, timeout=30):
    """Fetch a path recording header and body chunk arrival times."""
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)
    t0 = time.monotonic()
    try:
        req = ("GET %s HTTP/1.1\r\nHost: localhost\r\n"
               "Connection: close\r\n\r\n" % path).encode('latin1')
        sock.sendall(req)

        buf = b''
        while b'\r\n\r\n' not in buf:
            data = sock.recv(65536)
            if not data:
                break
            buf += data
        t_headers = time.monotonic() - t0
        if b'\r\n\r\n' not in buf:
            raise AssertionError("no response header for %s: %r" %
                                 (path, buf[:200]))

        head, rest = buf.split(b'\r\n\r\n', 1)
        lines = head.decode('latin1').split('\r\n')
        parts = lines[0].split(' ', 2)
        status = int(parts[1])
        headers = {}
        for line in lines[1:]:
            if ':' in line:
                key, val = line.split(':', 1)
                headers[key.strip().lower()] = val.strip()

        length = int(headers.get('content-length', len(rest)))
        body = bytearray(rest)
        chunks = [(time.monotonic() - t0, len(rest))] if rest else []

        while len(body) < length:
            data = sock.recv(min(65536, length - len(body)))
            if not data:
                break
            body.extend(data)
            chunks.append((time.monotonic() - t0, len(data)))

        if len(body) != length:
            raise AssertionError("truncated body for %s: %d of %d" %
                                 (path, len(body), length))
        return status, headers, bytes(body), t_headers, chunks
    finally:
        sock.close()


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name            = "Streaming handler: bandwidth shaping"
        self.proxy_suitable  = False
        self.wrapper_sensitive = True
        self.private_server  = True

    def Precondition (self):
        return (media_helpers.plugin_available (CHEROKEE_MODS) and
                media_helpers.available())

    def _check (self, condition, message):
        if not condition:
            raise AssertionError (message)

    def _install (self, www, target, src_paths):
        os.makedirs (os.path.join (www, target), exist_ok=True)
        for path in src_paths.values():
            name = os.path.basename (path)
            dest = os.path.join (www, target, name)
            shutil.copyfile (path, dest)
            os.chmod (dest, 0o444)

    def Run (self, host, port):
        # One worker thread: a sleeping handler would stall the second
        # connection during the concurrency check below.
        server = LocalServer (tls=False,
                              extra_server="server!thread_number = 1\n",
                              extra_vserver=VSERVER)
        with server:
            if not server.wait_ready ():
                return -1

            www = os.path.join (server.tempdir, "www")
            src = media_helpers.prepare_fixtures (
                self, www, "media362-src",
                ["test.mp4", "test-fast.mp4", "test-pace.mp4"])
            src_paths = {os.path.basename (p): p for p in src.values ()}
            for target in DIRS:
                self._install (www, target, src_paths)

            ffprobe = shutil.which ("ffprobe")
            fast_path = src_paths["test-fast.mp4"]
            pace_path = src_paths["test-pace.mp4"]
            with open (fast_path, "rb") as f:
                fast_data = f.read ()
            with open (pace_path, "rb") as f:
                pace_data = f.read ()

            # Default config: burst (rate_boost = 5) then sustained pace.
            rt = media_helpers.expected_rates (
                ffprobe, pace_path, factor=1.1, boost=5.0)
            self._check (rt["capacity"] < rt["size"],
                         "fixture too small to measure sustained pacing")

            st, h, body, t_hdr, chunks = timed_get (
                server.host, server.port, "/media362/test-pace.mp4")
            self._check (st == 200 and body == pace_data,
                         "paced GET: status %d, %d of %d bytes" %
                         (st, len (body), len (pace_data)))
            self._check (t_hdr < 1.0,
                         "headers delayed: %.3fs" % t_hdr)
            self._check (h.get ("accept-ranges") == "bytes",
                         "paced GET missing Accept-Ranges")

            burst = rt["capacity"]
            cum = 0
            t_burst = None
            for t, n in chunks:
                cum += n
                if t_burst is None and cum >= burst:
                    t_burst = t
            self._check (t_burst is not None,
                         "burst bytes never reached %d" % burst)
            self._check (t_burst < 1.0,
                         "burst took %.3fs" % t_burst)
            self._check (t_burst < chunks[-1][0] - 0.5,
                         "pacing did not continue after burst")
            tail_bytes = rt["size"] - burst
            tail_time = chunks[-1][0] - t_burst
            observed = tail_bytes / tail_time
            self._check (0.75 * rt["pace"] <= observed <= 1.35 * rt["pace"],
                         "sustained rate %.0f outside [%.0f, %.0f]" %
                         (observed, 0.75 * rt["pace"], 1.35 * rt["pace"]))

            # rate_boost = 0: no initial burst, immediate pacing.
            rt0 = media_helpers.expected_rates (
                ffprobe, fast_path, factor=1.1, boost=0)
            expected_dur = float (rt0["size"]) / rt0["pace"]
            st, h, body, t_hdr, chunks = timed_get (
                server.host, server.port,
                "/media362-burst0/test-fast.mp4")
            self._check (st == 200 and body == fast_data,
                         "burst0 GET: status %d, %d bytes" % (st, len (body)))
            self._check (t_hdr < 1.0, "burst0 headers delayed %.3fs" % t_hdr)
            total = chunks[-1][0] if chunks else 0.0
            self._check (total >= 0.7 * expected_dur,
                         "burst0 finished too fast: %.3fs (expected %.3fs)" %
                         (total, expected_dur))
            self._check (total <= 1.6 * expected_dur + 0.3,
                         "burst0 finished too slow: %.3fs (expected %.3fs)" %
                         (total, expected_dur))

            # Default boost 5 serves the small file entirely as burst.
            st, h, body, t_hdr, chunks = timed_get (
                server.host, server.port, "/media362/test-fast.mp4")
            self._check (st == 200 and body == fast_data,
                         "boosted GET: status %d, %d bytes" % (st, len (body)))
            boosted = chunks[-1][0] if chunks else 0.0
            self._check (boosted < 0.8,
                         "boosted GET took %.3fs" % boosted)
            self._check (boosted < total,
                         "boost5 (%.3fs) not faster than boost0 (%.3fs)" %
                         (boosted, total))

            # rate_cap: factor 10 but hard capped at 400 kbit/s.
            rtc = media_helpers.expected_rates (
                ffprobe, fast_path, factor=10.0, boost=0.0,
                rate_cap=CAP_BITS)
            self._check (rtc["pace"] == CAP_BITS // 8,
                         "unexpected capped pace %d" % rtc["pace"])
            st, h, body, t_hdr, chunks = timed_get (
                server.host, server.port, "/media362-cap/test-fast.mp4")
            self._check (st == 200 and body == fast_data,
                         "capped GET: status %d, %d bytes" % (st, len (body)))
            cap_total = chunks[-1][0] if chunks else 0.0
            cap_rate = len (body) / cap_total
            self._check (0.6 * rtc["pace"] <= cap_rate <= 1.25 * rtc["pace"],
                         "capped rate %.0f outside [%.0f, %.0f]" %
                         (cap_rate, 0.6 * rtc["pace"], 1.25 * rtc["pace"]))
            self._check (cap_total > boosted,
                         "cap (%.3fs) did not slow the response" % cap_total)

            # rate = false: byte-identical to the file handler.
            st1, h1, b1, _, _ = timed_get (
                server.host, server.port, "/media362-norate/test.mp4")
            st2, h2, b2, _, _ = timed_get (
                server.host, server.port, "/media362-file/test.mp4")
            self._check (st1 == 200 and st2 == 200,
                         "rate=false parity status: %d/%d" % (st1, st2))
            self._check (b1 == b2, "rate=false body differs from file handler")
            self._check (h1.get ("content-length") ==
                         h2.get ("content-length"),
                         "rate=false Content-Length differs")
            self._check (h1.get ("accept-ranges") == "bytes",
                         "rate=false missing Accept-Ranges")

            # ?t= still works with rate = false.
            nr_data = self._read (src_paths["test.mp4"])
            st, h, body, _, _ = timed_get (
                server.host, server.port, "/media362-norate/test.mp4?t=1")
            self._check (st == 206, "rate=false ?t= status %d" % st)
            cr = h.get ("content-range", "")
            self._check (cr.startswith ("bytes "),
                         "rate=false ?t= Content-Range %r" % cr)
            start = int (cr.split ("bytes ", 1)[1].split ("-", 1)[0])
            self._check (body == nr_data[start:],
                         "rate=false ?t= body mismatch at %d" % start)

            # A paced stream longer than the 1 s rule timeout survives.
            st, h, body, t_hdr, chunks = timed_get (
                server.host, server.port,
                "/media362-timeout/test-fast.mp4")
            self._check (st == 200 and body == fast_data,
                         "timeout rule GET: status %d, %d bytes" %
                         (st, len (body)))
            total_timeout = chunks[-1][0] if chunks else 0.0
            self._check (total_timeout > 1.0,
                         "timeout test stream was too short: %.3fs" %
                         total_timeout)

            # While one paced stream waits, a second request is served
            # immediately even though the server has one worker thread.
            sock = socket.create_connection ((server.host, server.port),
                                             timeout=10)
            try:
                sock.sendall (b"GET /media362-burst0/test-fast.mp4 HTTP/1.1\r\n"
                              b"Host: localhost\r\nConnection: close\r\n\r\n")
                buf = b''
                while b'\r\n\r\n' not in buf:
                    data = sock.recv (65536)
                    if not data:
                        break
                    buf += data
                self._check (b'\r\n\r\n' in buf, "concurrent header missing")
                head, rest = buf.split (b'\r\n\r\n', 1)
                self._check (b' 200 ' in head, "concurrent status line")

                t0 = time.monotonic ()
                st2, h2, b2, _, _ = timed_get (
                    server.host, server.port, "/media362-file/test.mp4")
                second = time.monotonic () - t0
                self._check (st2 == 200 and second < 0.5,
                             "second request stalled %.3fs (status %d)" %
                             (second, st2))

                # Finish reading the paced response.
                rest_len = 0
                if b'content-length:' in head.lower ():
                    for line in head.split (b'\r\n')[1:]:
                        if line.lower ().startswith (b'content-length:'):
                            rest_len = int (line.split (b':', 1)[1].strip ())
                body_tail = bytearray (rest)
                while len (body_tail) < rest_len:
                    data = sock.recv (65536)
                    if not data:
                        break
                    body_tail.extend (data)
                self._check (bytes (body_tail) == fast_data,
                             "concurrent paced body mismatch")
            finally:
                sock.close ()

        return 0

    @staticmethod
    def _read (path):
        with open (path, "rb") as f:
            return f.read ()
