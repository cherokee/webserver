from base import *

from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS,
                  CHEROKEE_THEMES, SSL_CERT_FILE, SSL_CERT_KEY_FILE)
import errno
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import time

CONF = """
server!tls = libssl
server!bind!1!port = %(port)d
server!bind!1!interface = 127.0.0.1
server!bind!1!tls = 1
server!pid_file = %(pid_file)s
server!module_dir = %(mods)s
server!module_deps = %(deps)s
server!themes_dir = %(themes)s
%(extra_server)s

vserver!1!nick = default
vserver!1!document_root = %(www)s
vserver!1!ssl_certificate_file = %(cert)s
vserver!1!ssl_certificate_key_file = %(key)s
%(extra_vserver)s
vserver!1!rule!1!match = default
vserver!1!rule!1!handler = common
vserver!1!error_writer!type = stderr
"""


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "TLS server-wide configuration and validation"
        self.proxy_suitable = False

    def Precondition (self):
        return self.is_ssl

    def _free_port (self):
        s = socket.socket (socket.AF_INET, socket.SOCK_STREAM)
        s.bind (("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close ()
        return port

    def _config (self, port, tempdir, extra_server="", extra_vserver=""):
        lines = {
            "port":         port,
            "pid_file":     os.path.join (tempdir, "cherokee.pid"),
            "mods":         os.path.abspath (CHEROKEE_MODS),
            "deps":         os.path.abspath (CHEROKEE_DEPS),
            "themes":       os.path.abspath (CHEROKEE_THEMES),
            "extra_server": extra_server,
            "www":          tempdir,
            "cert":         os.path.abspath (SSL_CERT_FILE),
            "key":          os.path.abspath (SSL_CERT_KEY_FILE),
            "extra_vserver": extra_vserver,
        }
        return CONF % lines

    def _run_failure (self, extra_server, extra_vserver):
        tempdir = tempfile.mkdtemp (prefix="cherokee_tls325_")
        try:
            cfg = os.path.join (tempdir, "cherokee.conf")
            with open (cfg, "w") as f:
                f.write (self._config (self._free_port (), tempdir,
                                       extra_server, extra_vserver))
            try:
                p = subprocess.run ([os.path.abspath (CHEROKEE_PATH), "-C", cfg],
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT,
                                    timeout=10)
            except subprocess.TimeoutExpired:
                return None, ""
            return p.returncode, p.stdout.decode ("utf-8", "replace")
        finally:
            shutil.rmtree (tempdir, ignore_errors=True)

    def _handshake (self, port, ciphers=None, max_version=None):
        ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE
        if ciphers is not None:
            ctx.set_ciphers (ciphers)
        if max_version is not None:
            ctx.maximum_version = max_version

        raw = socket.create_connection (("127.0.0.1", port), 0.5)
        raw.settimeout (3)
        try:
            s = ctx.wrap_socket (raw)
        except Exception:
            raw.close ()
            raise
        try:
            return s.version(), s.cipher()[0]
        finally:
            s.close ()

    def _pipe_with_worker (self, extra_server, extra_vserver, check):
        tempdir = tempfile.mkdtemp (prefix="cherokee_tls325_")
        proc    = None
        logf    = None
        try:
            port = self._free_port ()
            cfg  = os.path.join (tempdir, "cherokee.conf")
            with open (cfg, "w") as f:
                f.write (self._config (port, tempdir,
                                       extra_server, extra_vserver))

            logf = open (os.path.join (tempdir, "worker.log"), "wb")
            proc = subprocess.Popen ([os.path.abspath (CHEROKEE_PATH), "-C", cfg],
                                     stdout=logf, stderr=subprocess.STDOUT)

            deadline = time.time () + 8
            while time.time () < deadline:
                if proc.poll () is not None:
                    return False
                try:
                    return check (port)
                except (ConnectionRefusedError, socket.timeout, TimeoutError):
                    time.sleep (0.1)
                except ssl.SSLError:
                    return False
                except OSError as e:
                    if e.errno in (errno.ECONNREFUSED, errno.EAGAIN):
                        time.sleep (0.1)
                        continue
                    return False
            return False
        finally:
            if proc is not None and proc.poll () is None:
                proc.terminate ()
                try:
                    proc.wait (timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill ()
                    proc.wait ()
            if logf is not None:
                logf.close ()
            shutil.rmtree (tempdir, ignore_errors=True)

    def _client_supports_cipher (self, name):
        try:
            ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
            ctx.set_ciphers (name)
            return True
        except Exception:
            return False

    def Run (self, host, port):
        # Protocols older than TLS 1.2 are rejected by default.
        if not self._pipe_with_worker (
                "server!tls!protocol!TLSv1_3 = 0", "",
                lambda p: self._handshake (p)[0] == "TLSv1.2"):
            return -1

        # TLS 1.3 cipher suites are configurable server-wide when the
        # server's OpenSSL supports TLS 1.3.
        server_tls13 = False
        if getattr (ssl, "HAS_TLSv1_3", False):
            server_tls13 = self._pipe_with_worker (
                "", "", lambda p: self._handshake (p)[0] == "TLSv1.3")

        if server_tls13:
            if not self._pipe_with_worker (
                    "server!tls!ciphersuites = TLS_AES_128_GCM_SHA256", "",
                    lambda p: self._handshake (p) == ("TLSv1.3",
                                                      "TLS_AES_128_GCM_SHA256")):
                return -1

        # Explicit 2048-bit DH parameters and unsupported 512-bit values
        # (which fall back to automatic selection) both work.
        if self._client_supports_cipher ("DHE-RSA-AES128-GCM-SHA256"):
            for dh_len in ("2048", "512"):
                if not self._pipe_with_worker (
                        "",
                        "vserver!1!ssl_dh_length = %s" % dh_len,
                        lambda p: self._handshake (
                            p, ciphers="DHE-RSA-AES128-GCM-SHA256",
                            max_version=ssl.TLSVersion.TLSv1_2
                        )[1] == "DHE-RSA-AES128-GCM-SHA256"):
                    return -1

        # Configuration errors are detected at startup.
        rc, out = self._run_failure ("", "vserver!1!ssl_client_certs = require")
        if (rc is None) or (rc == 0) or ("CA list file" not in out):
            return -1

        rc, out = self._run_failure ("", "vserver!1!ssl_ciphers = NOT_A_REAL_CIPHER")
        if (rc is None) or (rc == 0):
            return -1

        rc, out = self._run_failure ("", "vserver!1!ssl_verify_depth = -1")
        if (rc is None) or (rc == 0):
            return -1

        if server_tls13:
            rc, out = self._run_failure (
                "server!tls!ciphersuites = NOT_A_REAL_SUITE", "")
            if (rc is None) or (rc == 0):
                return -1

        return 0
