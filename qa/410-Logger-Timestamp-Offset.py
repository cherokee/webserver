from base import *

from tls_helpers import LocalServer
import calendar
import os
import re
import socket
import time
import wrappers


MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}
STAMP = re.compile (
    r"(\d{2})/([A-Z][a-z]{2})/(\d{4}):(\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})")

# A fractional-hour zone east of GMT, a fractional-hour zone west of it,
# and the UTC logger under the east zone (which must print +0000 even
# though the local offset is not zero).
SCENARIOS = [
    {"name": "custom-east",   "tz": "IST-5:30", "logger": "custom",   "utc": False},
    {"name": "combined-west", "tz": "NST3:30",  "logger": "combined", "utc": False},
    {"name": "custom-utc",    "tz": "IST-5:30", "logger": "custom",   "utc": True},
]


def offset_str (gmtoff):
    minutes = abs (int (gmtoff)) // 60
    return "%s%02d%02d" % ("-" if gmtoff < 0 else "+",
                           minutes // 60, minutes % 60)


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Access log timestamp carries the current time zone offset"
        self.proxy_suitable = False
        self.private_server = True

    def _logger_conf (self, log, kind, utc):
        lines = ["vserver!1!logger = %s" % kind,
                 "vserver!1!logger!access!type = file",
                 "vserver!1!logger!access!filename = %s" % log]
        if kind == "custom":
            lines.append ("vserver!1!logger!access_template = ${now} ${request}")
        if utc:
            lines.append ("vserver!1!logger!utc_time = 1")
        return "\n".join (lines) + "\n"

    @staticmethod
    def _get (port):
        sock = socket.create_connection (("127.0.0.1", port),
                                         wrappers.scale_timeout (4))
        try:
            sock.settimeout (wrappers.scale_timeout (4))
            sock.sendall (b"GET /index.html HTTP/1.1\r\n"
                          b"Host: localhost\r\nConnection: close\r\n\r\n")
            while sock.recv (4096):
                pass
        finally:
            sock.close ()

    @staticmethod
    def _wait_log (log, timeout=8.0):
        deadline = time.time () + wrappers.scale_timeout (timeout)
        while time.time () < deadline:
            if os.path.exists (log):
                with open (log, "rb") as f:
                    data = f.read ()
                if data.strip ():
                    return data.decode ("utf-8", "replace")
            time.sleep (0.05)
        return ""

    def _run_scenario (self, scenario):
        tz = scenario["tz"]
        log = os.path.join (self.tmp, "410-%s.log" % scenario["name"])
        if os.path.exists (log):
            os.unlink (log)

        os.environ["TZ"] = tz
        time.tzset ()
        expected = offset_str (0 if scenario["utc"] else time.localtime ().tm_gmtoff)

        with LocalServer (extra_vserver=self._logger_conf (log, scenario["logger"],
                                                           scenario["utc"]),
                          extra_server="server!log_flush_lapse = 1",
                          tls=False) as srv:
            if not srv.wait_ready ():
                return -1
            # Let the one-second bogotime callback render a timestamp
            # before the first logged request.
            time.sleep (wrappers.scale_timeout (1.5))
            self._get (srv.port)
            text = self._wait_log (log)

        if not text:
            return -1

        match = None
        for line in text.splitlines ():
            match = STAMP.search (line)
            if match:
                break
        if match is None:
            return -1

        if "%s%s" % (match.group (7), match.group (8) + match.group (9)) != expected:
            return -1

        if scenario["utc"]:
            # The UTC timestamp must match GMT, not the local wall clock
            # (under IST-5:30 they differ by five and a half hours).
            secs = calendar.timegm ((
                int (match.group (3)), MONTHS[match.group (2)], int (match.group (1)),
                int (match.group (4)), int (match.group (5)), int (match.group (6)),
                0, 0, 0))
            if abs (secs - time.time ()) > wrappers.scale_timeout (10):
                return -1

        return 0

    def Run (self, host, port):
        saved_tz = os.environ.get ("TZ")
        try:
            for scenario in SCENARIOS:
                if self._run_scenario (scenario) != 0:
                    return -1
        finally:
            if saved_tz is None:
                os.environ.pop ("TZ", None)
            else:
                os.environ["TZ"] = saved_tz
            time.tzset ()

        return 0
