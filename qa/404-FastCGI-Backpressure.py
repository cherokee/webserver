from base import *
from fcgi_backend import connect, read_response, status_code, run_fcgi

DIR = "/fcgi404"

# Small enough that the back end's receive queue cannot hold the uploads
# below, so Cherokee runs out of back-end socket space while the back
# end sleeps and the write has to be retried after backpressure.  It
# must not go much lower either: on Linux loopback the MSS is about
# 64 KB, and a window far below that slows the transfer down to TCP
# timers (4 KB times the client out; 32 KB is as fast as the default).
RECV_BUFFER = 65536


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI backend write backpressure"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        payload = (b"0123456789abcdef" * (32 * 1024))
        # The uploads must stay several times larger than the back end's
        # receive buffer, or the kernel can queue the whole body while it
        # sleeps and Cherokee never has to wait; four times leaves room
        # for parameter and record framing overhead.
        assert len (payload) >= 4 * RECV_BUFFER, \
            (len (payload), RECV_BUFFER)
        env_conf = ("vserver!1!rule!2!handler!env!LARGE = " +
                    ("X" * 30000))

        with run_fcgi ("ok", directory=DIR, check_file=0,
                       extra_conf=env_conf, read_delay=1.0,
                       recv_buffer=RECV_BUFFER, timeout=20) as (srv, backend):
            sock = connect (srv.port, timeout=15.0)
            try:
                head = (b"POST %s/upload HTTP/1.1\r\nHost: localhost\r\n"
                        b"Content-Length: %d\r\nConnection: close\r\n\r\n"
                        % (DIR.encode (), len (payload)))
                try:
                    sock.sendall (head + payload)
                except OSError as exc:
                    raise AssertionError ("sendall failed: %r" % (exc,))
                try:
                    reply_head, reply_body = read_response (sock)
                except OSError as exc:
                    raise AssertionError ("response read failed: %r" % (exc,))
                assert status_code (reply_head) == 200, \
                    (reply_head, reply_body)
            finally:
                sock.close ()

            recorded = backend.recorded ()
            assert len (recorded) == 1, recorded
            req = recorded[0]
            assert req.params_valid, req.records
            assert not req.bad_records (), req.records
            assert len (req.stdin) == len (payload), \
                (len (req.stdin), len (payload))
            assert req.stdin == payload
            assert req.params.get ("LARGE") == ("X" * 30000)

        # A single chunked upload decoded into one large final STDIN batch
        # forces a partial write of the batch that already contains the
        # terminal empty STDIN record.
        final_payload = (b"final-stdin-" * (48 * 1024))
        assert len (final_payload) >= 4 * RECV_BUFFER, \
            (len (final_payload), RECV_BUFFER)
        with run_fcgi ("ok", directory=DIR, check_file=0,
                       read_delay=1.0, recv_buffer=RECV_BUFFER,
                       timeout=20) as (srv, backend):
            sock = connect (srv.port, timeout=15.0)
            try:
                chunk = (b"%x\r\n" % len (final_payload) +
                         final_payload + b"\r\n0\r\n\r\n")
                head = (b"POST %s/final HTTP/1.1\r\nHost: localhost\r\n"
                        b"Transfer-Encoding: chunked\r\n"
                        b"Connection: close\r\n\r\n" % DIR.encode ())
                sock.sendall (head + chunk)
                reply_head, reply_body = read_response (sock)
                assert status_code (reply_head) == 200, \
                    (reply_head, reply_body)
            finally:
                sock.close ()

            req = backend.recorded ()[-1]
            assert req.params_valid, req.records
            assert not req.bad_records (), req.records
            assert req.stdin == final_payload, \
                (len (req.stdin), len (final_payload))
            empty = [rec for rec in req.stdin_records
                     if rec.content_length == 0]
            assert len (empty) == 1, req.stdin_records
            assert req.stdin_records[-1].content_length == 0

        return 0
