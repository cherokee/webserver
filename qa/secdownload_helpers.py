# -*- coding: utf-8 -*-

# Cherokee QA helpers for the Hidden Downloads handler.
#
# Builds query-string signed targets using the same canonical input
# the handler validates.

import hashlib
import hmac
import time

CANON_PREFIX = b"secdownload-v1\n"


def make_token (path, secret, expires=None, lifetime=60, method="GET"):
    if expires is None:
        expires = int (time.time()) + lifetime

    canonical = (CANON_PREFIX +
                 method.encode ("utf-8") + b"\n" +
                 str (expires).encode ("ascii") + b"\n" +
                 path.encode ("utf-8"))

    mac = hmac.new (secret.encode ("utf-8"), canonical, hashlib.sha512).hexdigest()
    return "%d.%s" % (expires, mac)


def signed_target (path, secret, **kwargs):
    return "%s?secdownload=%s" % (path, make_token (path, secret, **kwargs))


def http_request (test, host, port, method, target, extra_headers=""):
    s = test.OpenSocket (host, port, 5)
    try:
        req = ("%s %s HTTP/1.0\r\nHost: localhost\r\n%s\r\n"
               % (method, target, extra_headers)).encode ("utf-8")
        s.sendall (req)
        chunks = []
        while True:
            try:
                data = s.recv (4096)
            except Exception:
                break
            if not data:
                break
            chunks.append (data)
        return b"".join (chunks)
    finally:
        s.close ()


def status_of (reply):
    try:
        return int (reply.split (b"\r\n", 1)[0].split()[1])
    except Exception:
        return None


def body_of (reply):
    parts = reply.split (b"\r\n\r\n", 1)
    if len (parts) == 2:
        return parts[1]
    return b""
