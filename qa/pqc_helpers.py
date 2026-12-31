"""Helpers for the post-quantum readiness QA tests.

The configure probes (`qa/conf.py`: `TLS_PROVIDER_API`, `TLS_HYBRID_GROUP`,
`TLS_MLDSA`) describe what the TLS library Cherokee links can do.  The
helpers here turn those flags into a run/skip verdict and build the
fixtures the tests need:

- `capabilities ()`: dict with the three flags read from `conf`.
- `require (*names)`: return a skip reason string when a capability is
  absent, or ``None`` when the test can run.  Callers use it from
  `Precondition` (after `self.is_ssl`), so the runner reports ``Skipped``
  rather than ``Failed``.
- `make_mldsa_cert (workdir)`: generate an ML-DSA-65 key and self-signed
  certificate with the `openssl` CLI.  The library probes decide whether
  the TLS library supports ML-DSA; the CLI only produces the fixture.  A
  CLI without ML-DSA support returns ``None`` and the caller skips.
- `s_client_pqc ()`: the `openssl` CLI to use for hybrid-group and PQC
  checks.  `OPENSSL_BIN` from `conf.py` is whatever `openssl` was first
  on the PATH when configure ran (often an old LibreSSL on macOS), so
  the helpers look for a CLI that matches the linked TLS library first:
  ~/opt/openssl@3/bin/openssl,
  /opt/homebrew/opt/openssl@3/bin/openssl or /opt/openssl3/bin/openssl
  for an OpenSSL 3 library, falling back to OPENSSL_BIN.
- `run_pqc_s_client (host, port, args, input, timeout)`: run that CLI
  and return `(rc, output)`.
"""

import os
import subprocess

import conf
from conf import OPENSSL_BIN


# Precondition helpers.  The library probes in conf.py are authoritative
# for what Cherokee can do; these return a bool for `Test.Precondition()`
# (the QA runner reports a False precondition as a skipped test).

def has_hybrid_group ():
    return bool (getattr (conf, "TLS_HYBRID_GROUP", ""))


def has_mldsa ():
    return bool (getattr (conf, "TLS_MLDSA", False))


def has_provider_api ():
    return bool (getattr (conf, "TLS_PROVIDER_API", False))


def capabilities ():
    return {
        "provider_api": bool (getattr (conf, "TLS_PROVIDER_API", False)),
        "hybrid_group": getattr (conf, "TLS_HYBRID_GROUP", "") or "",
        "mldsa":         bool (getattr (conf, "TLS_MLDSA", False)),
    }


_LABELS = {
    "provider_api": "TLS provider API",
    "hybrid_group": "hybrid key-exchange group",
    "mldsa":        "ML-DSA support in the TLS library",
}

def require (*names):
    """Return a skip reason when a capability is absent, else None.

    Valid names: ``provider_api``, ``hybrid_group``, ``mldsa``.
    """
    caps = capabilities ()
    for name in names:
        if name not in _LABELS:
            raise ValueError ("unknown capability: %s" % name)
        if not caps[name]:
            return "requires %s" % _LABELS[name]
    return None


def _cli_major_version (binary):
    try:
        proc = subprocess.run ([binary, "version"],
                               stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True,
                               timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out = proc.stdout.lower ()
    if "libressl" in out:
        return "libressl"
    if "openssl" in out:
        return out.split ("openssl", 1)[1].strip ().split (" ")[0].split (".")[0]
    return None


def s_client_pqc ():
    """Return an `openssl` CLI compatible with the linked TLS library."""
    candidates = []
    home = os.environ.get ("HOME")
    if home:
        candidates.append (os.path.join (home, "opt", "openssl@3", "bin",
                                         "openssl"))
    candidates.append ("/opt/homebrew/opt/openssl@3/bin/openssl")
    candidates.append ("/opt/openssl3/bin/openssl")
    if OPENSSL_BIN:
        candidates.append (OPENSSL_BIN)

    want_modern = bool (getattr (conf, "TLS_OPENSSL_3", False))
    for binary in candidates:
        if not binary or not os.path.exists (binary):
            continue
        major = _cli_major_version (binary)
        if major is None:
            continue
        if want_modern and major in ("1", "libressl"):
            continue
        return binary

    return OPENSSL_BIN


def run_pqc_s_client (host, port, args=(), input=b"", timeout=8):
    """Run `openssl s_client` with the library-matched CLI.

    Returns `(rc, output)`; `rc` is None when the client had to be
    killed after `timeout` seconds.
    """
    import wrappers

    binary = s_client_pqc ()
    if not binary:
        return None, ""
    cmd = [binary, "s_client", "-connect", "%s:%d" % (host, port)]
    cmd.extend (args)
    proc = subprocess.Popen (cmd, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
    try:
        out, _ = proc.communicate (input=input,
                                   timeout=wrappers.scale_timeout (timeout))
    except subprocess.TimeoutExpired:
        proc.kill ()
        proc.communicate ()
        return None, ""
    return proc.returncode, out.decode ("utf-8", "replace")


def make_mldsa_cert (workdir, name="mldsa"):
    """Create an ML-DSA-65 self-signed certificate and key in workdir.

    Returns ``(cert_path, key_path)`` or ``None`` when the openssl CLI in
    use cannot generate ML-DSA keys (an older CLI next to a newer library
    supporting ML-DSA, or a provider that is not loaded).
    """
    key  = os.path.join (workdir, name + ".key")
    cert = os.path.join (workdir, name + ".pem")
    proc = subprocess.run (
        [s_client_pqc (), "req", "-batch", "-x509", "-newkey", "mldsa65",
         "-nodes", "-keyout", key, "-out", cert, "-days", "30",
         "-subj", "/CN=localhost"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        return None
    if not (os.path.exists (key) and os.path.exists (cert)):
        return None
    return cert, key


def cert_signature_algorithm (cert_path):
    """Return the signature algorithm name printed by `openssl x509 -text`."""
    proc = subprocess.run (
        [s_client_pqc (), "x509", "-in", cert_path, "-noout", "-text"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines ():
        line = line.strip ()
        if line.startswith ("Signature Algorithm:"):
            return line.split (":", 1)[1].strip ()
    return None

