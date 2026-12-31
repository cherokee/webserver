import socket
import time

from base import *
from fcgi_backend import (connect, read_response, status_code, run_fcgi,
                          FCGI_BEGIN_REQUEST, FCGI_PARAMS, FCGI_STDIN,
                          FCGI_VERSION_1)

DIR = "/fcgi401"


def request (port, raw, do_read=True):
    sock = connect (port)
    try:
        sock.sendall (raw)
        if not do_read:
            return sock, b"", b""
        head, body = read_response (sock)
        return sock, head, body
    finally:
        if do_read:
            sock.close ()


def stdin_body_records (req):
    return [rec for rec in req.stdin_records if rec.content_length > 0]


def check_records (req, expected_stdin, label):
    assert req is not None, "%s: no request recorded" % label
    assert req.params_valid, "%s: malformed PARAMS record" % label
    assert not req.bad_records (), \
        "%s: invalid FastCGI records: %r" % (label, req.records)
    for rec in req.records:
        assert rec.version == FCGI_VERSION_1, \
            "%s: bad record version: %r" % (label, rec)
        assert rec.type in (FCGI_BEGIN_REQUEST, FCGI_PARAMS, FCGI_STDIN), \
            "%s: unexpected record type: %r" % (label, rec)
    assert req.records[0].type == FCGI_BEGIN_REQUEST, \
        "%s: request does not start with BEGIN_REQUEST" % label
    assert req.stdin == expected_stdin, \
        "%s: STDIN %r != %r" % (label, req.stdin, expected_stdin)

    stdin_records = req.stdin_records
    assert stdin_records, "%s: no STDIN record" % label
    empty = [i for i, rec in enumerate (stdin_records)
             if rec.content_length == 0]
    assert len (empty) == 1, \
        "%s: expected one empty STDIN, got %d (%r)" % (
            label, len (empty), req.records)
    assert empty[0] == len (stdin_records) - 1, \
        "%s: empty STDIN is not the last STDIN record" % label
    assert req.records[-1].type == FCGI_STDIN and \
        req.records[-1].content_length == 0, \
        "%s: last record is not the STDIN terminator" % label


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI request framing"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        with run_fcgi ("ok", directory=DIR, check_file=0) as (srv, backend):
            # Plain GET: exactly one empty STDIN in the initial block.
            head, body = self._do (srv.port,
                b"GET %s/x HTTP/1.1\r\nHost: localhost\r\n"
                b"Connection: close\r\n\r\n" % DIR.encode ())
            assert status_code (head) == 200, head
            check_records (backend.recorded()[-1], b"", "GET")

            # Regular POST.
            payload = b"plain-body"
            head, body = self._do (srv.port,
                b"POST %s/x HTTP/1.1\r\nHost: localhost\r\n"
                b"Content-Length: %d\r\nConnection: close\r\n\r\n%s"
                % (DIR.encode (), len (payload), payload))
            assert status_code (head) == 200, head
            req = backend.recorded()[-1]
            check_records (req, payload, "plain POST")
            assert "CONTENT_LENGTH" in req.params
            assert req.params["CONTENT_LENGTH"] == str (len (payload))

            # Empty POST: no placeholder record and no duplicated terminator.
            head, body = self._do (srv.port,
                b"POST %s/x HTTP/1.1\r\nHost: localhost\r\n"
                b"Content-Length: 0\r\nConnection: close\r\n\r\n" %
                DIR.encode ())
            assert status_code (head) == 200, head
            check_records (backend.recorded()[-1], b"", "empty POST")

            # Chunked POST split across writes: decoded body, no zero record,
            # one terminal empty STDIN at the end.
            parts = [
                b"POST %s/chunked HTTP/1.1\r\nHost: localhost\r\n"
                b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
                % DIR.encode (),
                b"5",
                b"\r\nhe",
                b"llo\r\n6\r\n",
                b" world\r\n0\r\n",
                b"\r\n",
            ]
            head, body = self._do_parts (srv.port, parts)
            assert status_code (head) == 200, head
            req = backend.recorded()[-1]
            check_records (req, b"hello world", "chunked POST")
            assert "CONTENT_TRANSFER_ENCODING" not in req.params, \
                req.params.get ("CONTENT_TRANSFER_ENCODING")
            assert "CONTENT_LENGTH" not in req.params

            # Empty chunked body.
            head, body = self._do (srv.port,
                b"POST %s/empty HTTP/1.1\r\nHost: localhost\r\n"
                b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
                b"0\r\n\r\n" % DIR.encode ())
            assert status_code (head) == 200, head
            check_records (backend.recorded()[-1], b"", "empty chunked POST")

            # A chunk larger than FCGI_MAX_LENGTH is split into multiple
            # STDIN records with valid headers.
            big = (b"0123456789abcdef" * 4375)
            chunked_big = (
                b"POST %s/big HTTP/1.1\r\nHost: localhost\r\n"
                b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
                b"%x\r\n" % (DIR.encode (), len (big))) + big + b"\r\n0\r\n\r\n"
            head, body = self._do (srv.port, chunked_big)
            assert status_code (head) == 200, head
            req = backend.recorded()[-1]
            check_records (req, big, "large chunked POST")
            sizes = [rec.content_length for rec in req.stdin_records]
            assert max (sizes) <= 65535, sizes
            assert len (stdin_body_records (req)) >= 2, sizes

            # SCRIPT_FILENAME maps to the document root when check_file = 0.
            head, body = self._do (srv.port,
                b"GET %s/x HTTP/1.1\r\nHost: localhost\r\n"
                b"Connection: close\r\n\r\n" % DIR.encode ())
            assert status_code (head) == 200, head
            req = backend.recorded()[-1]
            www = srv.tempdir + "/www"
            assert req.params.get ("DOCUMENT_ROOT") == www, req.params
            assert req.params.get ("SCRIPT_FILENAME") == www + DIR + "/x", \
                req.params.get ("SCRIPT_FILENAME")

            # Deleting a bodyless optional-input method also works.
            head, body = self._do (srv.port,
                b"DELETE %s/x HTTP/1.1\r\nHost: localhost\r\n"
                b"Connection: close\r\n\r\n" % DIR.encode ())
            assert status_code (head) == 200, head
            check_records (backend.recorded()[-1], b"", "DELETE")

        return 0

    def _do (self, port, raw):
        _sock, head, body = request (port, raw)
        return head, body

    def _do_parts (self, port, parts):
        sock = connect (port)
        try:
            for index, part in enumerate (parts):
                sock.sendall (part)
                if (index + 1) < len (parts):
                    time.sleep (0.05)
            head, body = read_response (sock)
            return head, body
        finally:
            sock.close ()
