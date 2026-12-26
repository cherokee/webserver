"""Wrapper support for server processes in the Cherokee QA harness.

A wrapper prefixes the command line used to launch a worker or server.
It may also write diagnostic log files that are checked separately from
the server output and exit status.  Valgrind modes use one log per
process (``%p`` is expanded by Valgrind), so a reload that leaves an old
worker draining next to a new one keeps both logs.

The runner installs the active wrapper selected with ``-v``; private
``LocalServer`` and ``LocalSupervisor`` workers pick it up
automatically.  Tools and tests can also pass an explicit wrapper
instance.
"""

import glob
import os
import re
import shutil
import sys
import threading


class WrapperError (RuntimeError):
    """Raised when a wrapper reports errors for a completed process."""


_LEAK_RE = re.compile (
    r"^\s*(?:==\d+==\s+)?"
    r"(definitely lost|indirectly lost|possibly lost|still reachable):\s+"
    r"([\d,]+)\s+bytes\s+in\s+([\d,]+)\s+blocks",
    re.MULTILINE)

_ERROR_SUMMARY_RE = re.compile (
    r"ERROR SUMMARY:\s+(\d+)\s+errors?",
    re.MULTILINE)


class WrappedCommand:
    """Command line prepared for one launch, plus its wrapper logs."""

    def __init__ (self, wrapper, argv, log_pattern=None, check_errors=False,
                  env_prepend=None):
        self.wrapper      = wrapper
        self.argv         = list (argv)
        self.log_pattern  = log_pattern
        self.check_errors = check_errors
        self.env_prepend  = dict (env_prepend or {})

    def environment (self, base=None):
        """Return an environment with wrapper-specific entries applied.

        Returns ``None`` when there are no overrides and no base was
        passed, so callers can keep the default environment inheritance.
        """
        if not self.env_prepend and base is None:
            return None
        return environment_with_prefixes (self.env_prepend, base)

    def log_paths (self):
        """Return the existing wrapper log files for this launch pattern."""
        if not self.log_pattern:
            return []
        if "%p" in self.log_pattern:
            return sorted (glob.glob (self.log_pattern.replace ("%p", "*")))
        if os.path.exists (self.log_pattern):
            return [self.log_pattern]
        return []

    def errors (self):
        """Return wrapper error descriptions for the logs of this launch."""
        if not self.wrapper or not self.check_errors:
            return []
        return self.wrapper.check_logs (self.log_pattern, self.log_paths ())


class Wrapper:
    """Base class for command wrappers."""

    name             = "wrapper"
    timeout_scale    = 1.0
    startup_delay    = 0

    def wrap (self, argv, log_dir=None, tag="worker"):
        """Return a WrappedCommand for `argv`."""
        raise NotImplementedError

    def check_logs (self, log_pattern, paths):
        """Return a list of error strings found in the wrapper logs."""
        return []


class CommandWrapper (Wrapper):
    """Prefix `argv` with a fixed command line.

    This is the generic wrapper used by tests and tools that need to
    invoke the server through an arbitrary helper.  It does not create
    or parse log files.
    """

    def __init__ (self, prefix, name="wrapper", timeout_scale=1.0):
        prefix = list (prefix)
        if not prefix:
            raise ValueError ("CommandWrapper requires a non-empty command")
        self.prefix       = prefix
        self.name         = name
        self.timeout_scale = timeout_scale

    def wrap (self, argv, log_dir=None, tag="worker"):
        return WrappedCommand (self, self.prefix + list (argv))


def environment_with_prefixes (prefixes, base=None):
    """Return an environment with library search paths prepended."""
    env = dict (os.environ if base is None else base)
    for var, prefix in prefixes.items ():
        current = env.get (var, "")
        env[var] = prefix + ((os.pathsep + current) if current else "")
    return env


def resolve_program (program):
    """Resolve a libtool wrapper script to its real binary.

    A libtool build leaves an executable shell wrapper next to a hidden
    ``.libs/`` directory.  Valgrind would otherwise instrument the shell
    interpreter instead of the server.  Returns ``(path, env_prefixes)``;
    for a normal binary the path is unchanged and the mapping is empty.
    """
    try:
        with open (program, "rb") as f:
            head = f.read (65536)
    except OSError:
        return program, {}

    if not head.startswith (b"#!"):
        return program, {}

    if (b"libtool" not in head) or (b".libs" not in head):
        raise WrapperError (
            "Valgrind can only wrap an executable binary, not the script %s"
            % program)

    candidate = os.path.join (
        os.path.dirname (os.path.abspath (program)),
        ".libs", os.path.basename (program))
    if not (os.path.isfile (candidate) and os.access (candidate, os.X_OK)):
        raise WrapperError (
            "Cannot find the binary behind the libtool wrapper %s" % program)

    libdir = os.path.dirname (candidate)
    prefixes = {}
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        if var.encode () in head:
            prefixes[var] = libdir
    return candidate, prefixes


class ValgrindWrapper (Wrapper):
    """Run a server under Valgrind and check the resulting diagnostics.

    `mode` accepts the historical QA values: an empty string (memcheck),
    or strings beginning with ``hel`` (helgrind), ``cac`` (cachegrind),
    ``cal`` (callgrind), plus ``drd``.  Memcheck, helgrind and DRD logs
    are parsed and any reported errors fail the server run.  The
    profiling tools keep their historical behaviour and do not fail a
    test based on their output.
    """

    name          = "valgrind"
    timeout_scale = 4.0
    startup_delay = 10

    def __init__ (self, mode="", program=None):
        mode = mode or ""
        if mode.startswith ("hel"):
            self.tool = "helgrind"
            self.check_errors = True
        elif mode.startswith ("cac"):
            self.tool = "cachegrind"
            self.check_errors = False
        elif mode.startswith ("cal"):
            self.tool = "callgrind"
            self.check_errors = False
        elif mode.startswith ("drd"):
            self.tool = "drd"
            self.check_errors = True
        elif mode == "":
            self.tool = "memcheck"
            self.check_errors = True
        else:
            raise ValueError ("Unknown Valgrind mode: %r" % mode)

        if program is None:
            program = shutil.which ("valgrind")
        if not program or not os.path.isfile (program) or not os.access (program, os.X_OK):
            raise WrapperError (
                "Valgrind executable not found. Install valgrind or omit -v.")
        self.program = os.path.abspath (program)
        self.mode    = mode

    def _prefix (self, log_file):
        argv = [self.program]
        if sys.platform == "darwin":
            argv += ["--dsymutil=yes"]

        if self.tool != "memcheck":
            argv += ["--tool=%s" % self.tool]

        # A CGI or child process forked by the worker must not leave a
        # second log that never receives an ERROR SUMMARY.  The worker
        # itself still gets its own log and summary.
        argv += ["--child-silent-after-fork=yes"]

        if self.tool == "memcheck":
            argv += ["--leak-check=full",
                     "--show-leak-kinds=all",
                     "--errors-for-leak-kinds=definite,indirect",
                     "--num-callers=40",
                     "--leak-resolution=high",
                     "--track-origins=yes"]
        elif self.tool == "callgrind":
            argv += ["--dump-instr=yes", "--trace-jump=yes", "-v"]

        if log_file:
            argv += ["--log-file=%s" % log_file]
        return argv

    def wrap (self, argv, log_dir=None, tag="worker"):
        # Profiling tools keep writing their reports and summary to the
        # console as before; only error-checking tools need a log file.
        if log_dir is None or not self.check_errors:
            log_file = None
        else:
            log_file = os.path.join (
                log_dir, "%s.%s.%%p.log" % (tag, self.tool))
        argv = list (argv)
        program, env_prepend = resolve_program (argv[0])
        argv[0] = program
        return WrappedCommand (
            self, self._prefix (log_file) + argv,
            log_pattern=log_file, check_errors=self.check_errors,
            env_prepend=env_prepend)

    def _check_log (self, path):
        try:
            with open (path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read ()
        except OSError as exc:
            return ["cannot read Valgrind log %s: %s" % (path, exc)]

        summary = _ERROR_SUMMARY_RE.search (text)
        if summary is None:
            return ["incomplete Valgrind log, missing ERROR SUMMARY: %s" % path]

        n_errors = int (summary.group (1))
        leaks = {}
        for kind, bytes_text, blocks_text in _LEAK_RE.findall (text):
            if kind not in ("definitely lost", "indirectly lost"):
                continue
            n_bytes  = int (bytes_text.replace (",", ""))
            n_blocks = int (blocks_text.replace (",", ""))
            if n_bytes or n_blocks:
                leaks[kind] = (n_bytes, n_blocks)

        if n_errors == 0 and not leaks:
            return []

        details = []
        if n_errors:
            details.append ("%d error(s)" % n_errors)
        for kind in ("definitely lost", "indirectly lost"):
            if kind in leaks:
                n_bytes, n_blocks = leaks[kind]
                details.append ("%s: %d bytes in %d blocks"
                                % (kind, n_bytes, n_blocks))
        return ["%s: %s" % (path, ", ".join (details))]

    def check_logs (self, log_pattern, paths):
        if not self.check_errors:
            return []
        if not paths:
            return ["no Valgrind log matched %s" % (log_pattern or "<none>")]
        errors = []
        for path in paths:
            errors.extend (self._check_log (path))
        return errors


def make_wrapper (name):
    """Create a wrapper by tool name, or None for no wrapper."""
    if name is None:
        return None
    name = name.strip ().lower ()
    if name in ("", "none"):
        return None
    if name in ("valgrind", "memcheck"):
        return ValgrindWrapper ("")
    if name in ("helgrind", "hel"):
        return ValgrindWrapper ("hel")
    if name in ("cachegrind", "cac"):
        return ValgrindWrapper ("cac")
    if name in ("callgrind", "cal"):
        return ValgrindWrapper ("cal")
    if name in ("drd",):
        return ValgrindWrapper ("drd")
    raise ValueError ("Unknown wrapper: %r" % name)


# ---------------------------------------------------------------------------
# Active wrapper shared by the runner and the private-server helpers

_active_wrapper = None
_active_lock    = threading.Lock ()


def set_active_wrapper (wrapper):
    """Set the wrapper used by LocalServer/LocalSupervisor by default."""
    global _active_wrapper
    with _active_lock:
        _active_wrapper = wrapper


def active_wrapper ():
    """Return the wrapper installed by the runner, if any."""
    with _active_lock:
        return _active_wrapper


def scale_timeout (timeout, wrapper=None):
    """Scale a wall-clock timeout for the active or given wrapper."""
    if timeout is None:
        return None
    if wrapper is None:
        wrapper = active_wrapper ()
    if wrapper is None:
        return timeout
    return timeout * wrapper.timeout_scale
