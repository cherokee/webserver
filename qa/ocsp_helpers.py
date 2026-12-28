"""Helpers for the OCSP stapling QA tests.

`OCSPFixture` builds a throwaway PKI in a temporary directory (a CA, a
leaf certificate whose AIA extension carries the responder URI, and an
index file in the format `openssl ocsp -index` reads) and runs
`openssl ocsp` as a local responder on a free port.  The responder can
be started late, stopped, or made to sign with an unrelated certificate
so tests can probe staple delivery, fail-open behaviour and response
verification.
"""

import os
import shutil
import subprocess
import tempfile
import time

from conf import OPENSSL_BIN
from tls_helpers import free_port, s_client

STAPLE_OK = "OCSP Response Status: successful"
# OpenSSL 4 reports "no OCSP response received"; OpenSSL 1.1.1/3.x and
# LibreSSL report "no response sent".
STAPLE_NONE = ("no response sent", "no OCSP response received")


class OCSPFixture:
    """Throwaway CA, server certificate and local OCSP responder."""

    def __init__ (self, aia_port=None, ca_cn="QA-OCSP-CA"):
        """Create the PKI.  `aia_port` is the responder port written in
        the certificate AIA URI; it defaults to the responder's own
        port so tests can point the AIA at a dead port on purpose.
        `ca_cn` names the CA, so tests can tell two CAs apart."""
        self.dir        = tempfile.mkdtemp (prefix="cherokee_ocsp_")
        self.port       = free_port ()
        self.aia_port   = self.port if aia_port is None else aia_port
        self.ca_cn      = ca_cn
        self.responder  = None
        self._log       = None

        self.ca_file    = os.path.join (self.dir, "ca.pem")
        self.ca_key     = os.path.join (self.dir, "ca.key")
        self.other_file = os.path.join (self.dir, "other.pem")
        self.other_key  = os.path.join (self.dir, "other.key")
        self.leaf_file  = os.path.join (self.dir, "leaf.pem")
        self.cert_file  = os.path.join (self.dir, "fullchain.pem")
        self.key_file   = os.path.join (self.dir, "leaf.key")
        self.index_file = os.path.join (self.dir, "index.txt")

        self._generate ()

    def _openssl (self, args):
        proc = subprocess.run ([OPENSSL_BIN] + args, cwd=self.dir,
                               capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError (
                "openssl %s failed:\n%s%s"
                % (" ".join (args), proc.stdout.decode ("utf-8", "replace"),
                   proc.stderr.decode ("utf-8", "replace")))
        return proc.stdout.decode ("utf-8", "replace")

    def _generate (self):
        self._openssl (["req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", "ca.key", "-out", "ca.pem",
                        "-subj", "/CN=" + self.ca_cn, "-days", "30"])
        self._openssl (["req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", "other.key", "-out", "other.pem",
                        "-subj", "/CN=QA-OCSP-Other", "-days", "30"])

        ext = os.path.join (self.dir, "leaf.ext")
        with open (ext, "w") as f:
            f.write ("authorityInfoAccess = OCSP;URI:http://127.0.0.1:%d/ocsp\n"
                     "subjectAltName = DNS:localhost, IP:127.0.0.1\n"
                     "basicConstraints = CA:FALSE\n"
                     "keyUsage = digitalSignature, keyEncipherment\n"
                     "extendedKeyUsage = serverAuth\n" % self.aia_port)

        self._openssl (["req", "-new", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", "leaf.key", "-out", "leaf.csr",
                        "-subj", "/CN=localhost"])
        self._openssl (["x509", "-req", "-in", "leaf.csr",
                        "-CA", "ca.pem", "-CAkey", "ca.key",
                        "-set_serial", "0x1001", "-extfile", "leaf.ext",
                        "-days", "30", "-out", "leaf.pem"])

        with open (self.cert_file, "w") as out:
            for name in ("leaf.pem", "ca.pem"):
                with open (os.path.join (self.dir, name)) as src:
                    out.write (src.read ())

        # index.txt entry for the leaf: status, expiry (YYMMDDHHMMSSZ),
        # revocation, serial, file name, subject.
        enddate = self._openssl (["x509", "-in", "leaf.pem", "-noout",
                                  "-enddate"]).strip ().split ("=", 1)[1]
        parts = " ".join (enddate.replace (" GMT", "").split ()).split ()
        expires = time.strftime (
            "%y%m%d%H%M%SZ",
            time.strptime (" ".join (parts), "%b %d %H:%M:%S %Y"))
        subject = self._openssl (["x509", "-in", "leaf.pem", "-noout",
                                  "-subject"]).strip ()
        if subject.startswith ("subject="):
            subject = subject[len ("subject="):]
        subject = subject.strip ()
        with open (self.index_file, "w") as f:
            f.write ("V\t%s\t\t1001\tunknown\t%s\n" % (expires, subject))

    def start_responder (self, signer="ca"):
        """Start `openssl ocsp` and wait until it accepts connections.

        `signer` is "ca" for the certificate issuer or "other" for an
        unrelated self-signed certificate (the response then fails
        verification).
        """
        if signer == "ca":
            cert, key = self.ca_file, self.ca_key
        else:
            cert, key = self.other_file, self.other_key

        self._log = open (os.path.join (self.dir, "responder.log"), "wb")
        self.responder = subprocess.Popen (
            [OPENSSL_BIN, "ocsp", "-index", self.index_file,
             "-CA", self.ca_file, "-rsigner", cert, "-rkey", key,
             "-port", str (self.port), "-ndays", "1"],
            cwd=self.dir, stdout=self._log, stderr=subprocess.STDOUT)

        # Probe with a real OCSP request: a bare TCP connect would make
        # `openssl ocsp` exit on the empty request.
        deadline = time.time () + 3.0
        while time.time () < deadline:
            if self.responder.poll () is not None:
                raise RuntimeError ("openssl ocsp exited during startup")
            probe = subprocess.run (
                [OPENSSL_BIN, "ocsp", "-issuer", self.ca_file,
                 "-cert", self.leaf_file,
                 "-url", "http://127.0.0.1:%d/ocsp" % self.port,
                 "-no_nonce", "-noverify"], capture_output=True)
            if probe.returncode == 0:
                return
            time.sleep (0.05)

        raise RuntimeError ("openssl ocsp did not serve a request")

    def stop_responder (self):
        if self.responder is not None:
            self.responder.terminate ()
            try:
                self.responder.wait (timeout=3)
            except subprocess.TimeoutExpired:
                self.responder.kill ()
                self.responder.wait ()
            self.responder = None
        if self._log is not None:
            self._log.close ()
            self._log = None

    def close (self):
        self.stop_responder ()
        shutil.rmtree (self.dir, ignore_errors=True)


def staple_output (port, timeout=5.0, servername="localhost"):
    """Return the `openssl s_client -status` output of one handshake.

    Polls until a staple is reported or `timeout` expires, so callers
    can use it to wait for the first refresh after the worker starts.
    """
    deadline = time.time () + timeout
    out = ""
    while True:
        rc, out = s_client ("127.0.0.1", port,
                            args=["-tls1_2", "-status",
                                  "-servername", servername])
        if rc is not None and STAPLE_OK in out:
            return out
        if time.time () >= deadline:
            return out
        time.sleep (0.1)


def has_staple (out):
    return (STAPLE_OK in out) and ("Cert Status: good" in out)


def no_staple (out):
    return any (token in out for token in STAPLE_NONE)
