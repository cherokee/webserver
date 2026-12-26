from base import *

from conf import (SSL_CERT_FILE, SSL_CERT_KEY_FILE, SSL_KEY_PASSPHRASE,
                  SSL_ENCRYPTED_KEY_FILE)
from tls_helpers import LocalServer, connect, http_get
import os
import re
import shutil
import tempfile


def _flat (text):
    """Collapse log line wrapping so phrases can be matched."""
    return re.sub (r"\s+", " ", text)


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS encrypted private key password file"
        self.proxy_suitable = False
        self.private_server = True

    def Precondition (self):
        return self.is_ssl

    def _config (self, cert, key, password_file=None):
        lines = ("vserver!1!ssl_certificate_file = %s\n"
                 "vserver!1!ssl_certificate_key_file = %s\n"
                 % (os.path.abspath (cert), os.path.abspath (key)))
        if password_file is not None:
            lines += ("vserver!1!ssl_certificate_key_password_file = %s\n"
                      % password_file)
        return lines

    def _write (self, path, content):
        with open (path, "wb") as f:
            f.write (content)
        os.chmod (path, 0o600)
        return path

    def _serve (self, srv):
        if not srv.wait_tls ():
            return False
        sock = connect ("127.0.0.1", srv.port, sni="localhost", timeout=4)
        try:
            reply = http_get (sock, "localhost", "/index.html")
        finally:
            sock.close ()
        return reply.startswith (b"HTTP/") and b"LOCAL-TLS" in reply

    def Run (self, host, port):
        work = tempfile.mkdtemp (prefix="cherokee_keypw_")
        try:
            cert = os.path.abspath (SSL_CERT_FILE)
            enc  = os.path.abspath (SSL_ENCRYPTED_KEY_FILE)
            good = self._config (cert, enc)

            # An encrypted key with no password source is rejected cleanly
            # and never prompts on a terminal.
            rc, out = LocalServer (extra_vserver=good).expect_failure ()
            if (rc is None) or (rc == 0):
                return -1
            if "is encrypted and no password file is configured" \
                    not in _flat (out):
                return -1

            # A 0600 password file unlocks the key; the passphrase is
            # neither logged nor left in the successful startup output.
            pw = self._write (os.path.join (work, "keypw"),
                              (SSL_KEY_PASSPHRASE + "\n").encode ())
            with LocalServer (extra_vserver=good + self._password (pw)) as srv:
                if not self._serve (srv):
                    return -1
                if SSL_KEY_PASSPHRASE in srv.output ():
                    return -1

            # An unencrypted key with a password file configured still works.
            plain = self._config (cert, os.path.abspath (SSL_CERT_KEY_FILE))
            with LocalServer (extra_vserver=plain + self._password (pw)) as srv:
                if not self._serve (srv):
                    return -1

            # A CRLF terminator and a stricter mode (0400) also work.
            pw_crlf = self._write (os.path.join (work, "keypw-crlf"),
                                   (SSL_KEY_PASSPHRASE + "\r\n").encode ())
            os.chmod (pw_crlf, 0o400)
            with LocalServer (extra_vserver=good + self._password (pw_crlf)) as srv:
                if not self._serve (srv):
                    return -1

            # A wrong passphrase fails startup without leaking its content.
            secret = "wrong-passphrase-cherokee-qa"
            bad = self._write (os.path.join (work, "badpw"),
                               (secret + "\n").encode ())
            rc, out = LocalServer (
                extra_vserver=good + self._password (bad)).expect_failure ()
            if (rc is None) or (rc == 0):
                return -1
            if secret in out:
                return -1
            if "cannot use private key file" not in _flat (out):
                return -1

            # Permission bits beyond the owner are refused.
            for mode in (0o640, 0o644, 0o660, 0o604):
                loose = self._write (os.path.join (work, "loose"),
                                     (SSL_KEY_PASSPHRASE + "\n").encode ())
                os.chmod (loose, mode)
                rc, out = LocalServer (
                    extra_vserver=good + self._password (loose)).expect_failure ()
                if (rc is None) or (rc == 0):
                    return -1
                if "permissions" not in _flat (out) or \
                        "owner-only" not in _flat (out):
                    return -1

            # Malformed password files are rejected, including a FIFO
            # that must not hang the worker.
            cases = []
            cases.append (os.path.join (work, "missing"))
            empty = self._write (os.path.join (work, "empty"), b"")
            cases.append (empty)
            newline = self._write (os.path.join (work, "newline"), b"\n")
            cases.append (newline)
            multiline = self._write (os.path.join (work, "multiline"),
                                     b"one\ntwo\n")
            cases.append (multiline)
            nul = self._write (os.path.join (work, "nul"),
                               b"one\x00two")
            cases.append (nul)
            toolong = self._write (os.path.join (work, "toolong"),
                                   b"a" * 1025 + b"\n")
            cases.append (toolong)
            ordir = os.path.join (work, "dir")
            os.mkdir (ordir, 0o700)
            cases.append (ordir)
            fifo = os.path.join (work, "fifo")
            os.mkfifo (fifo, 0o600)
            cases.append (fifo)

            for path in cases:
                rc, out = LocalServer (
                    extra_vserver=good + self._password (path)).expect_failure ()
                if (rc is None) or (rc == 0):
                    return -1
                if "Cannot read the TLS private key password file" \
                        not in _flat (out):
                    return -1
                if SSL_KEY_PASSPHRASE in out:
                    return -1
        finally:
            shutil.rmtree (work, ignore_errors=True)

        return 0

    def _password (self, path):
        return "vserver!1!ssl_certificate_key_password_file = %s\n" % path
