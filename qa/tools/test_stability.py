#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""End-to-end smoke test for qa/tools/stability.py.

This is tooling self-test, not a Cherokee functional test.  It runs the
shipped stability tool against a short HTTP scenario in a subprocess,
checks its exit status, and validates the structure of the JSON report.
Detailed diagnostics are printed on failure so a broken tool is easy to
distinguish from a server regression.

Run it directly or through `make test-tools` from the QA directory.
"""

import json
import os
import subprocess
import sys
import tempfile

QA_DIR = os.path.dirname (os.path.dirname (os.path.abspath (__file__)))
TOOL   = os.path.join (QA_DIR, "tools", "stability.py")
TIMEOUT = 90


def _fail (message, command=None, output=None, report_text=None):
    sys.stderr.write ("ERROR: %s\n" % message)
    if command is not None:
        sys.stderr.write ("Command: %s\n" % " ".join (command))
    if output:
        sys.stderr.write ("--- tool output ---\n%s\n" % output.rstrip ())
    if report_text is not None:
        sys.stderr.write ("--- report ---\n%s\n" % report_text.rstrip ())
    return 1


def _validate_report (report):
    errors = []
    if not isinstance (report, dict):
        return ["report is not a JSON object"]

    if report.get ("ok") is not True:
        errors.append ("report ok is not true")

    scenarios = report.get ("scenarios")
    if not isinstance (scenarios, list) or len (scenarios) != 1:
        errors.append ("report must contain exactly one scenario")
        return errors

    scenario = scenarios[0]
    if not isinstance (scenario, dict):
        errors.append ("scenario entry is not a JSON object")
        return errors

    if scenario.get ("name") != "http":
        errors.append ("scenario name is not 'http'")
    if scenario.get ("passed") is not True:
        errors.append ("scenario did not pass")
    if not isinstance (scenario.get ("requests"), int) or \
       scenario["requests"] < 1:
        errors.append ("scenario completed no requests")
    if scenario.get ("failures") != 0:
        errors.append ("scenario reported request failures")

    metrics = scenario.get ("metrics")
    if not isinstance (metrics, dict):
        errors.append ("scenario metrics are missing")
    else:
        available = metrics.get ("available")
        if available is True:
            for key in ("baseline", "final", "peak", "growth"):
                if not isinstance (metrics.get (key), dict):
                    errors.append ("metrics.%s is missing" % key)
        elif available is not False:
            errors.append ("metrics.available is not a boolean")

    options = report.get ("options")
    if not isinstance (options, dict):
        errors.append ("report options are missing")
    elif options.get ("wrapper") != "none":
        errors.append ("unexpected wrapper in smoke report")

    return errors


def main ():
    if not os.path.exists (os.path.join (QA_DIR, "conf.py")):
        sys.stderr.write ("ERROR: qa/conf.py is missing; configure and "
                          "build the tree first\n")
        return 2

    with tempfile.TemporaryDirectory (prefix="cherokee_stability_smoke_") as tmp:
        report_path = os.path.join (tmp, "report.json")
        command = [
            sys.executable, "-u", TOOL,
            "--scenarios", "http",
            "--duration", "0.5",
            "--warmup", "0.2",
            "--settle", "0.1",
            "--concurrency", "2",
            "--server-threads", "4",
            "--seed", "7",
            "--report", report_path,
        ]

        try:
            proc = subprocess.run (command,
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT,
                                   timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or b"").decode ("utf-8", "replace")
            return _fail ("stability tool timed out after %d seconds"
                          % TIMEOUT, command=command, output=output)

        output = proc.stdout.decode ("utf-8", "replace")
        report_text = None
        if os.path.exists (report_path):
            with open (report_path, "r") as f:
                report_text = f.read ()

        if proc.returncode != 0:
            return _fail ("stability tool exited with status %d"
                          % proc.returncode, command=command,
                          output=output, report_text=report_text)

        if report_text is None:
            return _fail ("stability tool did not write a report",
                          command=command, output=output)

        try:
            report = json.loads (report_text)
        except ValueError as exc:
            return _fail ("report is not valid JSON: %s" % exc,
                          command=command, output=output,
                          report_text=report_text)

        errors = _validate_report (report)
        if errors:
            return _fail ("; ".join (errors), command=command,
                          output=output, report_text=report_text)

    print ("Stability tool smoke test: Success")
    return 0


if __name__ == "__main__":
    sys.exit (main ())
