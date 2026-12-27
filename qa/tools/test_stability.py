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
import shlex
import signal
import subprocess
import sys
import tempfile

TOOL_DIR      = os.path.dirname (os.path.abspath (__file__))
QA_SOURCE_DIR = os.path.dirname (TOOL_DIR)
QA_DIR        = os.environ.get ("CHEROKEE_QA_BUILD_DIR")
if not QA_DIR:
    for _candidate in (os.getcwd (), QA_SOURCE_DIR):
        if os.path.exists (os.path.join (_candidate, "conf.py")):
            QA_DIR = _candidate
            break
TOOL    = os.path.join (QA_SOURCE_DIR, "tools", "stability.py")
TIMEOUT = 90
# Give the tool enough time to unwind its scenario, stop the private
# worker and remove the worker's temporary directory before forcing it.
STOP_GRACE = 10


def _fail (message, command=None, output=None, report_text=None):
    sys.stderr.write ("ERROR: %s\n" % message)
    if command is not None:
        sys.stderr.write ("Command: %s\n" % shlex.join (command))
    if output:
        sys.stderr.write ("--- tool output ---\n%s\n" % output.rstrip ())
    if report_text is not None:
        sys.stderr.write ("--- report ---\n%s\n" % report_text.rstrip ())
    return 1


def _is_int (value):
    return isinstance (value, int) and not isinstance (value, bool)


def _decode (data):
    return (data or b"").decode ("utf-8", "replace")


def _kill_process_group (proc):
    """Best-effort SIGKILL of the tool's process group."""
    if os.name != "posix":
        return
    try:
        os.killpg (proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError:
        proc.kill ()


def _stop_tool (proc, partial_output):
    """Stop a timed-out tool and return everything it printed.

    Try a SIGINT first so the tool's own scenario cleanup stops the
    private cherokee-worker and removes its temporary directory.  If
    the tool does not exit within the grace period, kill its process
    group so no orphaned worker survives.
    """
    if os.name == "posix":
        if proc.poll () is None:
            try:
                proc.send_signal (signal.SIGINT)
            except OSError:
                pass
            try:
                output, _ = proc.communicate (timeout=STOP_GRACE)
            except subprocess.TimeoutExpired as exc:
                partial_output = exc.stdout or partial_output
            else:
                _kill_process_group (proc)
                return output or partial_output
        # The process group can outlive its leader.
        _kill_process_group (proc)
    elif proc.poll () is None:
        proc.kill ()

    try:
        output, _ = proc.communicate (timeout=STOP_GRACE)
        return output or partial_output
    except subprocess.TimeoutExpired as exc:
        proc.kill ()
        try:
            proc.wait (timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return exc.stdout or partial_output


def _load_report (path):
    """Return (report_text, error_message) for a written report."""
    try:
        with open (path, "r", encoding="utf-8") as f:
            return f.read (), None
    except FileNotFoundError:
        return None, None
    except (OSError, UnicodeError) as exc:
        return None, "could not read report: %s" % exc


def _validate_metrics (metrics, errors):
    available = metrics.get ("available")
    if available is True:
        for key in ("baseline", "final", "peak", "growth"):
            values = metrics.get (key)
            if not isinstance (values, dict):
                errors.append ("metrics.%s is missing" % key)
                continue
            for field in ("rss_kb", "fds", "threads"):
                value = values.get (field)
                if not _is_int (value):
                    errors.append ("metrics.%s.%s is not an integer"
                                   % (key, field))
                elif key != "growth" and value < 0:
                    errors.append ("metrics.%s.%s is negative"
                                   % (key, field))
        thresholds = metrics.get ("thresholds")
        if not isinstance (thresholds, dict):
            errors.append ("metrics.thresholds is missing")
        else:
            for field in ("rss_kb", "fds", "threads"):
                value = thresholds.get (field)
                if not _is_int (value):
                    errors.append ("metrics.thresholds.%s is not an integer"
                                   % field)
                elif value < 0:
                    errors.append ("metrics.thresholds.%s is negative"
                                   % field)
    elif available is False:
        if os.path.isdir ("/proc"):
            errors.append ("metrics unavailable although /proc exists")
        reason = metrics.get ("reason")
        if not isinstance (reason, str) or not reason.strip ():
            errors.append ("metrics.reason is missing")
    else:
        errors.append ("metrics.available is not a boolean")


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
    if not _is_int (scenario.get ("requests")) or \
       scenario["requests"] < 1:
        errors.append ("scenario completed no requests")
    if not _is_int (scenario.get ("failures")) or \
       scenario["failures"] != 0:
        errors.append ("scenario reported request failures")

    metrics = scenario.get ("metrics")
    if not isinstance (metrics, dict):
        errors.append ("scenario metrics are missing")
    else:
        _validate_metrics (metrics, errors)

    options = report.get ("options")
    if not isinstance (options, dict):
        errors.append ("report options are missing")
    elif options.get ("wrapper") != "none":
        errors.append ("unexpected wrapper in smoke report")

    return errors


def main ():
    if not QA_DIR or not os.path.exists (os.path.join (QA_DIR, "conf.py")):
        sys.stderr.write ("ERROR: qa/conf.py is missing; configure and "
                          "build the tree first (or set CHEROKEE_QA_BUILD_DIR)\n")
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

        env = dict (os.environ)
        env.setdefault ("CHEROKEE_QA_BUILD_DIR", QA_DIR or "")
        proc = subprocess.Popen (command,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT,
                                 env=env,
                                 start_new_session=(os.name == "posix"))
        try:
            stdout, _ = proc.communicate (timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            output = _decode (_stop_tool (proc, exc.stdout or b""))
            report_text, report_error = _load_report (report_path)
            message = "stability tool timed out after %d seconds" % TIMEOUT
            if report_error:
                message += " (%s)" % report_error
            return _fail (message, command=command, output=output,
                          report_text=report_text)

        output = _decode (stdout)
        report_text, report_error = _load_report (report_path)

        if proc.returncode != 0:
            message = "stability tool exited with status %d" % proc.returncode
            if report_error:
                message += " (%s)" % report_error
            return _fail (message, command=command,
                          output=output, report_text=report_text)

        if report_error:
            return _fail (report_error, command=command, output=output)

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
