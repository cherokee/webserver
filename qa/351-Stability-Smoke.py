from base import *

import json
import os
import subprocess
import sys


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "Stability tool smoke run"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return not self.is_ssl

    def Run (self, host, port):
        qa_dir = os.path.dirname (os.path.abspath (__file__))
        tool   = os.path.join (qa_dir, "tools", "stability.py")
        report = os.path.join (self.tmp, "stability-smoke.json")
        if os.path.exists (report):
            os.unlink (report)

        proc = subprocess.run (
            [sys.executable, tool,
             "--scenarios", "http",
             "--duration", "0.4",
             "--warmup", "0.1",
             "--settle", "0.1",
             "--concurrency", "2",
             "--server-threads", "4",
             "--seed", "7",
             "--report", report],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=60)
        if proc.returncode != 0:
            return -1
        if not os.path.exists (report):
            return -1
        try:
            with open (report) as f:
                data = json.load (f)
        except (OSError, ValueError):
            return -1
        if not data.get ("ok"):
            return -1
        if len (data.get ("scenarios", [])) != 1:
            return -1
        if not data["scenarios"][0].get ("passed"):
            return -1
        if data["scenarios"][0].get ("requests", 0) < 1:
            return -1
        return 0
