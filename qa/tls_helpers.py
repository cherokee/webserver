"""Shared helpers for TLS-specific QA tests.

The QA runner starts one shared server for the whole suite.  Tests that
need to inspect wire-level TLS behaviour or exercise a different
server-wide configuration use the helpers here instead of duplicating
socket, certificate and temporary-server plumbing in each file.

Layout, top to bottom:

- client connections: `client_context`, `connect`, `http_get`,
  `read_all`, `request_outcome`, `verify_failure`, `s_client`
- slow / paced client: `PacedClient`
- raw records: `tls_record`, `client_hello`, `parse_records`,
  `has_server_hello`, `has_alert`, `raw_exchange`, `fragment_records`
- memory BIO clients: `memory_bio_client`, `memory_bio_handshake`
- private workers: `free_port`, `LocalServer`, `LocalSupervisor`
"""

import errno
import os
import re
import shlex
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time

import wrappers

from conf import (CHEROKEE_PATH, CHEROKEE_MODS, CHEROKEE_DEPS,
                  CHEROKEE_THEMES, OPENSSL_BIN, PORT, PORT_TLS,
                  SSL_CERT_FILE, SSL_CERT_KEY_FILE)

# TLS record and handshake constants used by the raw ClientHello helpers.
CONTENT_ALERT     = 0x15
CONTENT_HANDSHAKE = 0x16
HANDSHAKE_HELLO   = 0x01
HANDSHAKE_SERVER_HELLO = 0x02

TLS10 = 0x0301
TLS11 = 0x0302
TLS12 = 0x0303
SSL3  = 0x0300


def pem_to_der (path):
    """Convert a single PEM certificate file to DER bytes."""
    with open (path, "r") as f:
        return ssl.PEM_cert_to_DER_cert (f.read ())


def client_context (min_version=None, max_version=None, ciphers=None,
                    cert=None, verify=False, ca_file=None,
                    check_hostname=False, alpn=None):
    """Build an SSL client context for QA tests.

    Verification is off by default, since most tests probe protocol
    behaviour rather than trust; pass `verify=True` to require a valid
    chain, with `ca_file` to select the trust anchor.  Options that only
    make sense with verification (`ca_file`, `check_hostname`) are a
    ValueError without `verify=True` instead of being silently dropped.
    `alpn` is a list of protocol names to offer in the ALPN extension;
    left out, the ClientHello carries no ALPN extension.
    """
    if check_hostname and not verify:
        raise ValueError ("check_hostname requires verify=True")
    if ca_file is not None and not verify:
        raise ValueError ("ca_file requires verify=True")

    ctx = ssl.SSLContext (ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = bool (check_hostname)
    ctx.verify_mode = ssl.CERT_REQUIRED if verify else ssl.CERT_NONE
    if verify:
        if ca_file is not None:
            ctx.load_verify_locations (ca_file)
        else:
            ctx.load_default_certs ()
    if ciphers is not None:
        ctx.set_ciphers (ciphers)
    if alpn is not None:
        ctx.set_alpn_protocols (alpn)
    if min_version is not None:
        ctx.minimum_version = min_version
    if max_version is not None:
        ctx.maximum_version = max_version
    if cert is not None:
        ctx.load_cert_chain (cert[0], cert[1])
    return ctx


def connect (host, port, *, sni=None, ciphers=None, min_version=None,
             max_version=None, cert=None, ca_file=None, verify=False,
             check_hostname=False, alpn=None, suppress_ragged_eofs=True,
             timeout=5):
    """Open a TLS client connection with configurable security settings.

    Thin wrapper around `client_context()` plus a TCP connect; see there
    for the meaning of the security options.
    """
    ctx = client_context (min_version=min_version, max_version=max_version,
                          ciphers=ciphers, cert=cert, verify=verify,
                          ca_file=ca_file, check_hostname=check_hostname,
                          alpn=alpn)

    timeout = wrappers.scale_timeout (timeout)
    raw = socket.create_connection ((host, port), timeout)
    raw.settimeout (timeout)
    try:
        return ctx.wrap_socket (raw, server_hostname=sni,
                                suppress_ragged_eofs=suppress_ragged_eofs)
    except Exception:
        raw.close ()
        raise


def tls13_supported (port, sni="localhost", timeout=3):
    """Return True when the server completes a TLS 1.3 handshake.

    Used by tests that otherwise assume the server's TLS library supports
    TLS 1.3 just because the Python client does; older OpenSSL/LibreSSL
    builds only negotiate TLS 1.2.
    """
    if not getattr (ssl, "HAS_TLSv1_3", False):
        return False
    try:
        sock = connect ("127.0.0.1", port, sni=sni,
                        min_version=ssl.TLSVersion.TLSv1_3,
                        max_version=ssl.TLSVersion.TLSv1_3,
                        timeout=timeout)
        sock.close ()
        return True
    except (ssl.SSLError, OSError):
        return False


def read_all (sock):
    """Read until EOF and return the received bytes."""
    chunks = []
    while True:
        chunk = sock.recv (8192)
        if not chunk:
            break
        chunks.append (chunk)
    return b"".join (chunks)


def http_get (sock, host, path="/"):
    """Send a simple GET request and read until the server closes."""
    sock.sendall (("GET %s HTTP/1.1\r\nHost: %s\r\n"
                   "Connection: close\r\n\r\n"
                   % (path, host)).encode ())
    return read_all (sock)


def peer_cert_der (sock):
    """Return the peer certificate of an established TLS socket as DER."""
    return sock.getpeercert (True)


def verify_failure (host, port, **kwargs):
    """Attempt a verified connection and report why it was rejected.

    Returns ``None`` when the handshake succeeds, otherwise the OpenSSL
    verification message (for example ``certificate has expired`` or
    ``Hostname mismatch``), falling back to the full error text when the
    exception carries no verify message.  Verification and hostname
    checking are on by default; pass ``sni=`` for hostname checks and
    override ``verify`` or ``check_hostname`` only when a test is about
    something else.

    Connection problems (refused, reset, timeout) are raised, not
    returned: they say nothing about verification and must not be read
    as a rejection.
    """
    kwargs.setdefault ("verify", True)
    kwargs.setdefault ("check_hostname", True)
    try:
        sock = connect (host, port, **kwargs)
    except ssl.SSLError as exc:
        return getattr (exc, "verify_message", None) or str (exc)
    sock.close ()
    return None


def request_outcome (host, port, path="/", host_header=None, **kwargs):
    """Connect, send one GET and read the reply; report any rejection.

    Returns ``None`` when a complete HTTP reply arrives, otherwise the
    TLS error text.  Unlike a bare `connect()`, this surfaces failures
    the server reports *after* the handshake: with TLS 1.3 the client
    finishes its side before the server validates a presented client
    certificate, so a rejection arrives as an alert on the first read.
    Ragged EOFs count as failures, so a silent drop cannot pass for a
    clean end of stream.

    The `Host` header defaults to the SNI name (or ``localhost``).
    Connection problems (refused, reset, timeout) are raised, not
    returned: they say nothing about the certificate policy and must
    not be read as a rejection.  Extra keyword arguments go to
    `connect()`.
    """
    kwargs.setdefault ("suppress_ragged_eofs", False)
    if host_header is None:
        host_header = kwargs.get ("sni") or "localhost"
    try:
        sock = connect (host, port, **kwargs)
    except ssl.SSLError as exc:
        return str (exc)
    try:
        reply = http_get (sock, host_header, path)
    except ssl.SSLError as exc:
        return str (exc)
    finally:
        sock.close ()
    if not reply.startswith (b"HTTP/"):
        return "no HTTP response"
    return None


def s_client (host, port, args=(), input=b"", timeout=8):
    """Run `openssl s_client` against host:port and return (rc, output).

    `args` are extra `s_client` options such as ``["-tls1_2"]``.  `rc`
    is ``None`` when the client had to be killed after `timeout` seconds.
    """
    cmd = [OPENSSL_BIN, "s_client", "-connect", "%s:%d" % (host, port)]
    cmd.extend (args)
    proc = subprocess.Popen (cmd,
                             stdin=subprocess.PIPE,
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


class PacedClient:
    """Client connection that reads and writes at a fixed pace.

    For backpressure, partial-write and slow-sender tests without
    hand-rolling socket setup each time.  Use as a context manager:

        with PacedClient (host, port, rcvbuf=4096, delay=0.002) as cli:
            cli.sendall (b"GET /big.bin HTTP/1.0\r\nHost: localhost\r\n\r\n")
            data = cli.read_all ()
            clean = cli.stats["clean_close"]

    `rcvbuf`/`sndbuf` are applied to the socket before connecting.  The
    kernel may round, double or autotune them, so they bound the transfer
    window rather than fixing it; `stats["rcvbuf"]` and `stats["sndbuf"]`
    report the values the kernel accepted.  `delay` sleeps that many
    seconds after every `delay_every` reads.

    With `tls=True` the handshake runs after connecting with verification
    disabled unless `context` is passed, and `suppress_ragged_eofs` is off
    by default so a peer that closes without close_notify raises
    `ssl.SSLEOFError` instead of looking like a clean end of stream.
    """

    def __init__ (self, host, port, rcvbuf=None, sndbuf=None, tls=True,
                  sni=None, context=None, timeout=10, read_size=4096,
                  delay=0.0, delay_every=8, suppress_ragged_eofs=False):
        if delay and delay_every < 1:
            raise ValueError ("delay_every must be >= 1 when delay is set")
        self.host                = host
        self.port                = port
        self.rcvbuf              = rcvbuf
        self.sndbuf              = sndbuf
        self.tls                 = tls
        self.sni                 = sni
        self.context             = context
        self.timeout             = wrappers.scale_timeout (timeout)
        self.read_size           = read_size
        self.delay               = delay
        self.delay_every         = delay_every
        self.suppress_ragged_eofs = suppress_ragged_eofs
        self.sock                = None
        self.stats = {"reads": 0, "bytes_read": 0, "bytes_sent": 0,
                      "rcvbuf": None, "sndbuf": None,
                      "clean_close": False, "ragged_eof": False}

    def connect (self):
        if self.sock is not None:
            raise RuntimeError ("PacedClient is already connected")
        raw = socket.socket (socket.AF_INET, socket.SOCK_STREAM)
        try:
            if self.rcvbuf is not None:
                raw.setsockopt (socket.SOL_SOCKET, socket.SO_RCVBUF, self.rcvbuf)
            if self.sndbuf is not None:
                raw.setsockopt (socket.SOL_SOCKET, socket.SO_SNDBUF, self.sndbuf)
            self.stats["rcvbuf"] = raw.getsockopt (socket.SOL_SOCKET,
                                                   socket.SO_RCVBUF)
            self.stats["sndbuf"] = raw.getsockopt (socket.SOL_SOCKET,
                                                   socket.SO_SNDBUF)
            raw.settimeout (self.timeout)
            raw.connect ((self.host, self.port))
            if self.tls:
                ctx = self.context or client_context ()
                self.sock = ctx.wrap_socket (
                    raw, server_hostname=self.sni,
                    suppress_ragged_eofs=self.suppress_ragged_eofs)
            else:
                self.sock = raw
        except Exception:
            raw.close ()
            raise
        return self

    def sendall (self, data):
        self.sock.sendall (data)
        self.stats["bytes_sent"] += len (data)

    def send_paced (self, data, chunk_size=1024, delay=0.01):
        """Send `data` in chunks, sleeping `delay` seconds between them."""
        if chunk_size < 1:
            raise ValueError ("chunk_size must be >= 1")
        view = memoryview (data)
        for offset in range (0, len (view), chunk_size):
            self.sendall (view[offset:offset + chunk_size])
            if delay and (offset + chunk_size) < len (view):
                time.sleep (delay)

    def recv (self):
        """Perform one paced read; returns b"" at end of stream."""
        data = self.sock.recv (self.read_size)
        self.stats["reads"] += 1
        if data:
            self.stats["bytes_read"] += len (data)
        if self.delay and (self.stats["reads"] % self.delay_every) == 0:
            time.sleep (self.delay)
        return data

    def read_all (self, allow_ragged=False):
        """Read until the peer closes and return everything received.

        Sets `stats["clean_close"]` when the stream ends normally (on TLS,
        a close_notify alert).  A TLS stream that ends without close_notify
        raises `ssl.SSLEOFError`; pass `allow_ragged=True` to record it in
        `stats["ragged_eof"]` and return the data instead.
        """
        chunks = []
        try:
            while True:
                chunk = self.recv ()
                if not chunk:
                    break
                chunks.append (chunk)
            self.stats["clean_close"] = True
        except ssl.SSLEOFError:
            if not allow_ragged:
                raise
            self.stats["ragged_eof"] = True
        return b"".join (chunks)

    def close (self):
        if self.sock is not None:
            try:
                self.sock.close ()
            finally:
                self.sock = None

    def __enter__ (self):
        return self.connect ()

    def __exit__ (self, exc_type, exc_value, traceback):
        self.close ()
        return False


# ---------------------------------------------------------------------------
# Raw TLS record/ClientHello helpers

def tls_record (content_type, version, payload):
    """Build one TLS record."""
    return (bytes ([content_type]) + struct.pack ("!HH", version, len (payload))
            + payload)


def client_hello (version, ciphers, groups=(0x001d, 0x0017),
                  sigalgs=(0x0401, 0x0501, 0x0601, 0x0804, 0x0805, 0x0806)):
    """Build a minimal, complete TLS ClientHello record.

    `ciphers` is an iterable of IANA cipher-suite identifiers.  A fixed
    set of groups and signature algorithms keeps the message valid for
    modern TLS 1.2 servers, including the DHE/ECDHE suites used by
    Cherokee's default cipher list.
    """
    random_bytes = os.urandom (32)
    cipher_bytes = b"".join (struct.pack ("!H", c) for c in ciphers)

    extensions = b""
    if groups:
        group_bytes = b"".join (struct.pack ("!H", g) for g in groups)
        extensions += struct.pack ("!HHH", 10, len (group_bytes) + 2,
                                   len (group_bytes)) + group_bytes
    if sigalgs:
        sig_bytes = b"".join (struct.pack ("!H", a) for a in sigalgs)
        extensions += (struct.pack ("!HH", 13, len (sig_bytes) + 2)
                       + struct.pack ("!H", len (sig_bytes)) + sig_bytes)
    if groups:
        extensions += struct.pack ("!HH", 11, 2) + b"\x01\x00"

    body = (struct.pack ("!H", version) + random_bytes
            + b"\x00"                    # empty session id
            + struct.pack ("!H", len (cipher_bytes)) + cipher_bytes
            + b"\x01\x00"                # one compression method: null
            + struct.pack ("!H", len (extensions)) + extensions)
    handshake = bytes ([HANDSHAKE_HELLO]) + len (body).to_bytes (3, "big") + body
    return tls_record (CONTENT_HANDSHAKE, version, handshake)


def parse_records (data):
    """Split raw bytes into complete TLS records.

    Returns a list of (content_type, version, payload) tuples.  A
    trailing incomplete record is ignored.
    """
    records = []
    offset = 0
    while offset + 5 <= len (data):
        content_type = data[offset]
        version = struct.unpack_from ("!H", data, offset + 1)[0]
        length = struct.unpack_from ("!H", data, offset + 3)[0]
        end = offset + 5 + length
        if end > len (data):
            break
        records.append ((content_type, version, data[offset + 5:end]))
        offset = end
    return records


def has_server_hello (data):
    server_hello = bytes ([HANDSHAKE_SERVER_HELLO])
    for content_type, _version, payload in parse_records (data):
        if (content_type == CONTENT_HANDSHAKE) and (payload[:1] == server_hello):
            return True
    return False


def has_alert (data):
    return any (content_type == CONTENT_ALERT
                for content_type, _version, _payload in parse_records (data))


def raw_exchange (host, port, payload, timeout=3, half_close=False):
    """Send raw bytes to a TLS listener and collect the response.

    The socket is closed at EOF or after `timeout`; callers can inspect
    the result with parse_records/has_server_hello/has_alert.
    """
    timeout = wrappers.scale_timeout (timeout)
    raw = socket.create_connection ((host, port), timeout)
    raw.settimeout (timeout)
    chunks = []
    try:
        raw.sendall (payload)
        if half_close:
            raw.shutdown (socket.SHUT_WR)
        while True:
            try:
                chunk = raw.recv (4096)
            except socket.timeout:
                break
            if not chunk:
                break
            chunks.append (chunk)
    finally:
        raw.close ()
    return b"".join (chunks)


def fragment_records (data, max_fragment=1):
    """Re-emit a TLS record stream with payloads split into small records.

    Only valid for plaintext records: the ClientHello from
    `client_hello()` or an unencrypted handshake flight.  Splitting an
    encrypted record changes its authenticated length, so the peer
    rejects it with `bad_record_mac`; to fragment application data,
    write smaller chunks instead.  Empty records are dropped, since a
    zero-length payload is not a legal record.
    """
    out = b""
    for content_type, version, payload in parse_records (data):
        for offset in range (0, len (payload), max_fragment):
            out += tls_record (content_type, version,
                               payload[offset:offset + max_fragment])
    return out


def memory_bio_client (context=None):
    """Return (sslobj, incoming, outgoing) for a MemoryBIO TLS client.

    The client is permissive (no verification, no hostname check) so
    tests can drive exact record bytes without relying on client-side
    policy.  Pass a configured SSLContext to change that.
    """
    if context is None:
        context = client_context ()
    incoming = ssl.MemoryBIO ()
    outgoing = ssl.MemoryBIO ()
    sslobj = context.wrap_bio (incoming, outgoing, server_side=False)
    return sslobj, incoming, outgoing


def memory_bio_handshake (host, port, context=None, timeout=3,
                          on_outgoing=None, on_incoming=None):
    """Complete a client handshake driven by MemoryBIO over a socket.

    `on_outgoing`/`on_incoming` receive each byte chunk before it reaches
    the wire or the BIO and may return replacement bytes (`None` keeps
    the chunk).  That is the hook for truncating, corrupting or delaying
    chunks mid handshake; `fragment_records` may be used on the
    plaintext ClientHello, but not on encrypted chunks.  Returns
    ``(sslobj, sock, incoming, outgoing)``; the caller owns `sock` and
    must close it, while post-handshake data is exchanged by writing
    `sslobj.write()` output from `outgoing` to the socket and feeding
    received bytes into `incoming` before calling `sslobj.read()`.
    """
    timeout = wrappers.scale_timeout (timeout)
    sock = socket.create_connection ((host, port), timeout)
    sock.settimeout (timeout)
    sslobj, incoming, outgoing = memory_bio_client (context)

    def _flush ():
        data = outgoing.read ()
        if not data:
            return
        if on_outgoing is not None:
            data = on_outgoing (data) or data
        sock.sendall (data)

    try:
        while True:
            try:
                sslobj.do_handshake ()
                break
            except ssl.SSLWantReadError:
                _flush ()
                chunk = sock.recv (16384)
                if not chunk:
                    raise ssl.SSLEOFError ("connection closed during handshake")
                if on_incoming is not None:
                    chunk = on_incoming (chunk) or chunk
                incoming.write (chunk)
        _flush ()
    except Exception:
        sock.close ()
        raise
    return sslobj, sock, incoming, outgoing


# ---------------------------------------------------------------------------
# Private worker helper for tests with their own server configuration

_reserved_ports = set ()
_reserved_lock  = threading.Lock ()


def free_port ():
    """Return a TCP port that no other helper has handed out in this process.

    The shared QA server owns the configured well-known ports, so those
    are never returned.  Remembering the ports we return keeps parallel
    tests (runner threads, several LocalServer instances) from racing for
    the same ephemeral port between this bind and the worker's own bind.
    """
    for _attempt in range (64):
        sock = socket.socket (socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind (("127.0.0.1", 0))
            port = sock.getsockname ()[1]
        finally:
            sock.close ()
        if port in (PORT, PORT_TLS):
            continue
        with _reserved_lock:
            if port in _reserved_ports:
                continue
            _reserved_ports.add (port)
        return port
    raise RuntimeError ("Could not allocate a free TCP port")


_CONF_COMMON = """
%(binds)s
server!timeout = %(timeout)d
server!pid_file = %(pid_file)s
server!module_dir = %(mods)s
server!module_deps = %(deps)s
server!themes_dir = %(themes)s
%(extra_server)s

vserver!1!nick = default
vserver!1!document_root = %(www)s
%(extra_vserver)s
vserver!1!rule!1!match = default
vserver!1!rule!1!handler = common
vserver!1!error_writer!type = stderr
"""

_CONF_TLS = """
server!tls = libssl
vserver!1!ssl_certificate_file = %(cert)s
vserver!1!ssl_certificate_key_file = %(key)s
"""


_DEFAULT_WRAPPER = object ()
_default_server_threads = None


def set_default_server_threads (threads):
    """Set the default server thread count for private workers."""
    global _default_server_threads
    if threads is not None and threads < 1:
        raise ValueError ("server threads must be at least 1")
    _default_server_threads = threads


class LocalServer:
    """Run a private cherokee-worker with a self-contained configuration.

    For tests that need a server-wide setting, their own virtual servers
    or inspection of startup failures.  Use it as a context manager:

        with LocalServer (extra_server="server!tls!timeout_handshake = 2") as srv:
            if not srv.wait_tls ():
                ...
            sock = connect (srv.host, srv.port)

    `tls=True` (the default) configures a TLS listener using the QA
    certificate; `tls=False` starts a plain HTTP listener.  `binds`
    overrides the listeners with a sequence of ``(tls, interface)``
    pairs, one per listener (an empty interface leaves the wildcard
    address); the allocated ports are exposed as `ports`, and the first
    one is `port`.  Extra settings or virtual servers go in
    `extra_server`/`extra_vserver` (for example `vserver!2!nick =
    second`).  The worker runs with an isolated document root, log file
    and ports, and is terminated and cleaned up on exit.

    `wrapper` defaults to the active QA wrapper installed by
    `run-tests.py`; pass a wrapper instance to use an explicit one, or
    ``None`` to disable wrapping for this server.  Wrapper diagnostics
    are checked when the server stops and a `WrapperError` is raised if
    they report any errors.
    """

    host = "127.0.0.1"

    def __init__ (self, extra_server="", extra_vserver="", timeout=20,
                  tls=True, binds=None, wrapper=_DEFAULT_WRAPPER):
        self.extra_server  = extra_server
        self.extra_vserver = extra_vserver
        self.timeout       = timeout
        if binds is None:
            binds = [(tls, "127.0.0.1")]
        self.binds         = [(bool (b_tls), b_iface) for b_tls, b_iface in binds]
        if not self.binds:
            raise ValueError ("LocalServer needs at least one listener")
        if wrapper is _DEFAULT_WRAPPER:
            wrapper = wrappers.active_wrapper ()
        self.wrapper       = wrapper
        self.ports         = []
        self.port          = None
        self.tempdir       = None
        self.config_path   = None
        self._output       = None
        self.proc          = None
        self.log_path      = None
        self._log          = None
        self._wrapped_runs = []
        self._launch_seq   = 0
        self._preserved    = None

    def _bind_lines (self):
        lines = []
        for num, (b_tls, interface) in enumerate (self.binds, 1):
            lines.append ("server!bind!%d!port = %d" % (num, self.ports[num - 1]))
            if interface:
                lines.append ("server!bind!%d!interface = %s" % (num, interface))
            if b_tls:
                lines.append ("server!bind!%d!tls = 1" % num)
        return "\n".join (lines)

    def _config (self):
        extra_server = self.extra_server
        if (_default_server_threads is not None and
            "server!thread_number" not in extra_server):
            extra_server = ("server!thread_number = %d\n%s"
                            % (_default_server_threads, extra_server))
        lines = {
            "binds":         self._bind_lines (),
            "timeout":       self.timeout,
            "pid_file":      os.path.join (self.tempdir, "cherokee.pid"),
            "mods":          os.path.abspath (CHEROKEE_MODS),
            "deps":          os.path.abspath (CHEROKEE_DEPS),
            "themes":        os.path.abspath (CHEROKEE_THEMES),
            "extra_server":  extra_server,
            "www":           os.path.join (self.tempdir, "www"),
            "extra_vserver": self.extra_vserver,
            "cert":          os.path.abspath (SSL_CERT_FILE),
            "key":           os.path.abspath (SSL_CERT_KEY_FILE),
        }
        # The TLS lines are inserted before the common block so that
        # extra_vserver can still override the certificate settings.
        if any (b_tls for b_tls, _ in self.binds):
            tls_lines = _CONF_TLS % lines
        else:
            tls_lines = ""
        return tls_lines + (_CONF_COMMON % lines)

    def _timeout (self, timeout):
        return wrappers.scale_timeout (timeout, self.wrapper)

    def _wrap (self, argv, tag):
        if self.wrapper is None:
            return list (argv), None
        run = self.wrapper.wrap (argv, log_dir=self.tempdir, tag=tag)
        self._wrapped_runs.append (run)
        return run.argv, run.environment ()

    def _prepare (self):
        """Create the temp tree, pick the ports and write the config file."""
        self.tempdir = tempfile.mkdtemp (prefix="cherokee_local_")
        try:
            www = os.path.join (self.tempdir, "www")
            os.mkdir (www)
            with open (os.path.join (www, "index.html"), "w") as f:
                f.write ("LOCAL-TLS\n")

            self.ports = [free_port () for _ in self.binds]
            self.port  = self.ports[0]
            self.config_path = os.path.join (self.tempdir, "cherokee.conf")
            self.write_config ()
        except Exception:
            try:
                self.stop ()
            except wrappers.WrapperError:
                pass
            raise
        return self.config_path

    def write_config (self):
        """(Re)write the configuration file from the current settings.

        Only valid once start() has prepared the temporary directory.
        """
        if self.config_path is None:
            raise RuntimeError ("LocalServer.write_config() requires a started server")
        with open (self.config_path, "w") as f:
            f.write (self._config ())
        return self.config_path

    def _launch (self, cfg):
        # Append so output() keeps everything across a restart().
        self.log_path = os.path.join (self.tempdir, "worker.log")
        self._log = open (self.log_path, "ab")
        self._launch_seq += 1
        cmd, env = self._wrap (
            [os.path.abspath (CHEROKEE_PATH), "-C", cfg],
            "worker-%d" % self._launch_seq)
        self.proc = subprocess.Popen (
            cmd, stdout=self._log, stderr=subprocess.STDOUT, env=env)

    def start (self):
        """Start the worker and return its port."""
        cfg = self._prepare ()
        try:
            self._launch (cfg)
        except Exception:
            try:
                self.stop ()
            except wrappers.WrapperError:
                pass
            raise
        return self.port

    def _terminate (self):
        if self.proc is not None:
            if self.proc.poll () is None:
                self.proc.terminate ()
                try:
                    self.proc.wait (timeout=self._timeout (3))
                except subprocess.TimeoutExpired:
                    self.proc.kill ()
                    self.proc.wait ()
            self.proc = None
        if self._log is not None:
            self._log.close ()
            self._log = None

    def _shutdown (self):
        if self.log_path is not None and self._output is None:
            self._output = self.output ()
        self._terminate ()
        errors = []
        for run in self._wrapped_runs:
            errors.extend (run.errors ())
        self._wrapped_runs = []
        self.log_path = None
        self.config_path = None
        preserved = None
        if errors:
            preserved = self.tempdir
            self._preserved = preserved
        elif self.tempdir is not None:
            shutil.rmtree (self.tempdir, ignore_errors=True)
        self.tempdir = None
        return errors, preserved

    @staticmethod
    def _format_wrapper_errors (errors, preserved=None):
        msg = "Wrapper reported errors:\n" + "\n".join (
            "  " + entry for entry in errors)
        if preserved:
            msg += "\nLogs retained in %s" % preserved
        return msg

    def _raise_wrapper_errors (self, errors, preserved=None):
        raise wrappers.WrapperError (
            self._format_wrapper_errors (errors, preserved))

    def stop (self):
        """Terminate the worker and remove its temporary directory.

        If wrapper logs report errors, the temporary directory is kept
        for inspection and WrapperError is raised.
        """
        errors, preserved = self._shutdown ()
        if errors:
            self._raise_wrapper_errors (errors, preserved)

    def signal (self, sig):
        """Send a signal to the running worker."""
        if (self.proc is None) or (self.proc.poll () is not None):
            raise RuntimeError ("LocalServer.signal() requires a running worker")
        self.proc.send_signal (sig)

    def graceful_stop (self, timeout=8):
        """Ask the worker to shut down gracefully (SIGHUP) and wait.

        A standalone cherokee-worker has no supervisor to respawn it, so
        the graceful restart request ends the process: the listeners are
        closed and the threads exit once their connections drain.  Use
        `restart()` to bring the worker back, optionally after editing
        `config_path`.  Returns False if the worker is still running
        when `timeout` expires.
        """
        if (self.proc is None) or (self.proc.poll () is not None):
            return False
        self.proc.send_signal (signal.SIGHUP)
        try:
            self.proc.wait (timeout=self._timeout (timeout))
        except subprocess.TimeoutExpired:
            return False
        self._terminate ()
        return True

    def restart (self, timeout=8):
        """Shut the worker down gracefully and start it again.

        The temporary directory, configuration file and port are reused,
        so tests can rewrite `config_path` between the two steps.
        """
        if self.tempdir is None:
            raise RuntimeError ("LocalServer.restart() requires a started server")
        if (self.proc is not None) and (self.proc.poll () is None):
            if not self.graceful_stop (timeout):
                self._terminate ()
        else:
            self._terminate ()
        self._launch (os.path.join (self.tempdir, "cherokee.conf"))
        return self.port

    def output (self):
        """Return the worker output captured so far.

        The text stays available after stop(), which snapshots it before
        removing the temporary directory.
        """
        if self.log_path is None or not os.path.exists (self.log_path):
            return self._output or ""
        with open (self.log_path, "rb") as f:
            return f.read ().decode ("utf-8", "replace")

    def expect_failure (self, timeout=10):
        """Run the worker and wait for startup to fail.

        Returns ``(returncode, output)``.  ``returncode`` is ``None`` when
        the worker neither failed nor exited within `timeout` seconds.
        Wrapper diagnostics are checked too and raise WrapperError when
        they report errors.
        """
        result = None
        try:
            cfg = self._prepare ()
            self._launch_seq += 1
            cmd, env = self._wrap (
                [os.path.abspath (CHEROKEE_PATH), "-C", cfg],
                "worker-%d" % self._launch_seq)
            try:
                proc = subprocess.run (
                    cmd, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, env=env,
                    timeout=self._timeout (timeout))
            except subprocess.TimeoutExpired as exc:
                # The worker kept running: report its output so far.
                out = exc.stdout or b""
                result = (None, out.decode ("utf-8", "replace"))
            else:
                result = (proc.returncode,
                          proc.stdout.decode ("utf-8", "replace"))
        finally:
            errors, preserved = self._shutdown ()
        if errors:
            self._raise_wrapper_errors (errors, preserved)
        return result

    def _require_started (self):
        if self.port is None:
            raise RuntimeError ("LocalServer.start() must be called first")

    def _poll (self, attempt, timeout, interval):
        """Run `attempt()` until it returns without a transient connect error.

        Returns the attempt's result, or ``None`` when the worker exits,
        the timeout expires or the attempt fails with a non-transient
        error.  Transient means connection refused or again, which is
        what a worker that has not bound its sockets yet reports.
        """
        deadline = time.time () + timeout
        while time.time () < deadline:
            if (self.proc is None) or (self.proc.poll () is not None):
                return None
            try:
                return attempt ()
            except (ConnectionRefusedError, socket.timeout, TimeoutError):
                time.sleep (interval)
            except OSError as e:
                if e.errno not in (errno.ECONNREFUSED, errno.EAGAIN):
                    return None
                time.sleep (interval)
            except ssl.SSLError:
                return None
        return None

    def wait_ready (self, timeout=8):
        """Wait until the worker accepts TCP connections."""
        self._require_started ()

        def attempt ():
            sock = socket.create_connection ((self.host, self.port), 0.5)
            sock.close ()
            return True
        return bool (self._poll (attempt, self._timeout (timeout), 0.05))

    def wait_tls (self, timeout=8):
        """Wait until the worker completes a TLS handshake."""
        self._require_started ()

        port = self._tls_port ()

        def attempt ():
            sock = connect (self.host, port, timeout=0.5)
            sock.close ()
            return True
        return bool (self._poll (attempt, self._timeout (timeout), 0.05))

    def _tls_port (self):
        """Return the port of the first TLS listener, or port."""
        for (b_tls, _), port in zip (self.binds, self.ports):
            if b_tls:
                return port
        return self.port

    def try_check (self, check, timeout=8):
        """Wait for the worker to accept connections, then run `check`.

        `check` is called with the port and its result is returned as soon
        as it stops raising connection errors.  Returns ``False`` when the
        worker exits, the timeout expires or `check` reports a TLS error.
        """
        self._require_started ()
        return bool (self._poll (lambda: check (self.port),
                                 self._timeout (timeout), 0.1))

    def wait_for (self, check, timeout=8, interval=0.1):
        """Poll `check(port)` until it returns true.

        Connection-level errors while the server is restarting are
        ignored and retried.  Returns False if the process exits or the
        timeout expires.
        """
        self._require_started ()
        deadline = time.time () + self._timeout (timeout)
        while time.time () < deadline:
            if (self.proc is None) or (self.proc.poll () is not None):
                return False
            try:
                if check (self.port):
                    return True
            except ssl.SSLError:
                pass
            except (ConnectionRefusedError, ConnectionResetError,
                    BrokenPipeError, socket.timeout, TimeoutError):
                pass
            except OSError as e:
                if e.errno not in (errno.ECONNREFUSED, errno.EAGAIN,
                                   errno.ECONNRESET):
                    return False
            time.sleep (interval)
        return False

    def __enter__ (self):
        self.start ()
        return self

    def __exit__ (self, exc_type, exc_value, traceback):
        if exc_type is None:
            self.stop ()
        else:
            try:
                self.stop ()
            except wrappers.WrapperError as exc:
                sys.stderr.write ("%s\n" % exc)
        return False


class LocalSupervisor (LocalServer):
    """Run a private cherokee-worker under the `cherokee` launcher.

    The launcher supervises the worker.  A graceful restart (SIGHUP to
    the supervisor) starts a new worker that re-reads the configuration
    and TLS material from disk while the old worker drains its
    connections; `reload()` triggers that sequence.  `stop()` ends the
    supervisor and its worker process group.

    `restart()` and `graceful_stop()` describe standalone-worker
    lifecycle and are not available here; rewrite the configuration and
    call `reload()` instead.
    """

    def _launcher (self):
        worker = CHEROKEE_PATH
        if worker.endswith ("-worker"):
            worker = worker[:-len ("-worker")]
        return os.path.abspath (worker)

    def _wrapper_shim (self):
        bin_dir = os.path.join (self.tempdir, "wrapper-bin")
        os.mkdir (bin_dir, 0o700)

        launcher_path, launcher_env = wrappers.resolve_program (
            self._launcher ())
        shim_launcher = os.path.join (bin_dir, "cherokee")
        os.symlink (launcher_path, shim_launcher)

        worker = os.path.abspath (CHEROKEE_PATH)
        run = self.wrapper.wrap ([worker], log_dir=self.tempdir, tag="worker")
        self._wrapped_runs.append (run)
        command = " ".join (shlex.quote (arg) for arg in run.argv)
        shim_worker = os.path.join (bin_dir, "cherokee-worker")
        lines = ["#!/bin/sh",
                 "if [ \"x$1\" = \"x-i\" ]; then",
                 "    exec %s \"$@\"" % shlex.quote (worker),
                 "fi"]
        for var, prefix in run.env_prepend.items ():
            lines.append ("export %s=%s\"${%s:+:$%s}\""
                          % (var, shlex.quote (prefix), var, var))
        lines.append ("exec %s \"$@\"" % command)
        with open (shim_worker, "w") as f:
            f.write ("\n".join (lines) + "\n")
        os.chmod (shim_worker, 0o755)
        return shim_launcher, wrappers.environment_with_prefixes (launcher_env)

    def _launch (self, cfg):
        # Append so output() keeps everything across a reload().
        self.log_path = os.path.join (self.tempdir, "worker.log")
        self._log = open (self.log_path, "ab")
        launcher = self._launcher ()
        env = None
        if self.wrapper is not None:
            launcher, env = self._wrapper_shim ()
        self.proc = subprocess.Popen (
            [launcher, "-C", cfg],
            stdout=self._log, stderr=subprocess.STDOUT,
            env=env, start_new_session=True)

    def _terminate (self):
        if self.proc is not None:
            pid = self.proc.pid
            timeout = self._timeout (3)
            if self.proc.poll () is None:
                try:
                    os.killpg (pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    self.proc.wait (timeout=timeout)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg (pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.proc.wait ()
            # Wait for the worker processes in the session as well, so
            # wrapper summaries are complete before the logs are read.
            deadline = time.time () + timeout
            while True:
                try:
                    os.killpg (pid, 0)
                except (ProcessLookupError, PermissionError):
                    break
                if time.time () >= deadline:
                    try:
                        os.killpg (pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    break
                time.sleep (0.05)
            self.proc = None
        if self._log is not None:
            self._log.close ()
            self._log = None

    def reload (self):
        """Trigger a graceful restart through the supervisor (SIGHUP)."""
        self.signal (signal.SIGHUP)

    def graceful_stop (self, timeout=8):
        raise RuntimeError ("LocalSupervisor: use reload() or stop()")

    def restart (self, timeout=8):
        raise RuntimeError (
            "LocalSupervisor: rewrite the config and call reload()")


# ---------------------------------------------------------------------------
# Ticket key helpers

def ticket_key_length (workdir):
    """Return the static ticket key length the built worker expects.

    The length depends on the TLS library the worker is linked with (48
    bytes up to OpenSSL 3.1 and in LibreSSL, 80 from OpenSSL 3.2), so
    tests ask the worker: a one-byte key file makes startup fail with the
    expected size in the error message.
    """
    path = os.path.join (workdir, "probe.key")
    with open (path, "wb") as f:
        f.write (b"\x00")
    srv = LocalServer (extra_server="server!tls!ticket_key_file = %s\n" % path)
    rc, out = srv.expect_failure ()
    match = re.search (r"expected\s+(\d+)\s+bytes", out)
    if match is None:
        raise RuntimeError ("could not determine the ticket key length:\n" + out)
    return int (match.group (1))
