from base import *
from fcgi_backend import connect, read_response, status_code, run_fcgi

DIR = "/fcgi405"


def get_request (path="/x"):
    return (b"GET %s%s HTTP/1.1\r\nHost: localhost\r\n"
            b"Connection: close\r\n\r\n" % (DIR.encode (), path.encode ()))


class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name           = "FastCGI environment parameter limits"
        self.proxy_suitable = False
        self.private_server = True

    def Run (self, host, port):
        # Short name and value produce the smallest PARAMS record with
        # both length prefixes; it must not overrun the buffer.
        with run_fcgi ("ok", directory=DIR, check_file=0,
                       extra_conf="vserver!1!rule!2!handler!env!A = q") as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ())
                head, body = read_response (sock)
                assert status_code (head) == 200, head
            finally:
                sock.close ()
            req = backend.recorded ()[-1]
            assert req.params_valid, req.records
            assert not req.bad_records (), req.records
            assert req.params.get ("A") == "q", req.params

        # A configured SCRIPT_FILENAME overrides the automatic mapping.
        with run_fcgi ("ok", directory=DIR, check_file=0,
                       extra_conf="vserver!1!rule!2!handler!env!SCRIPT_FILENAME = /custom/script.php") as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ())
                head, body = read_response (sock)
                assert status_code (head) == 200, head
            finally:
                sock.close ()
            req = backend.recorded ()[-1]
            assert req.params_valid, req.records
            assert req.params.get ("SCRIPT_FILENAME") == "/custom/script.php", \
                req.params.get ("SCRIPT_FILENAME")

        # A parameter larger than one FCGI record is rejected instead of
        # being silently truncated in the record header.
        biggest = ("Y" * 70000)
        big_conf = ("vserver!1!rule!2!handler!env!BIG = " + biggest)
        with run_fcgi ("ok", directory=DIR, check_file=0,
                       extra_conf=big_conf) as (srv, backend):
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ())
                head, body = read_response (sock)
                assert status_code (head) == 500, (head, body)
            finally:
                sock.close ()
            assert backend.recorded () == []

            # The worker stays healthy after the rejected request.
            sock = connect (srv.port)
            try:
                sock.sendall (get_request ("/again"))
                head, body = read_response (sock)
                assert status_code (head) == 500, head
            finally:
                sock.close ()

        return 0
