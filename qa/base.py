# -*- coding: utf-8 -*-

# Cherokee QA Tests
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2001-2026 Alvaro Lopez Ortega
# This file is distributed under the GPL license.

import os
import sys
import time
import socket
import importlib.util
import errno

from hashlib import md5

BASE_DIR = os.path.dirname (os.path.abspath (__file__))

from conf import *
from util import *
from tls_helpers import client_context
import wrappers

DEFAULT_READ = 8192

def _to_bytes (value):
    if isinstance (value, bytes):
        return value
    if isinstance (value, bytearray):
        return bytes (value)
    if isinstance (value, str):
        return value.encode ('utf-8')
    raise TypeError ("Expected str or bytes, got %s" % (type(value).__name__))

def _fs_path (path):
    if isinstance (path, bytes):
        return path
    return os.fsdecode (path.encode ('utf-8', 'surrogateescape'))

def _display (value):
    if isinstance (value, bytes):
        return value.decode ('latin-1')
    if isinstance (value, str):
        return value
    return str (value)

def importfile(path):
    filename = os.path.basename(path)
    name, ext = os.path.splitext(filename)

    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("Could not load test module: %s" % path)

    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise

    return module


class TestBase:
    def __init__ (self, file):
        self.file                    = os.path.basename (file)    # 001-basic.py
        self.name                    = None    # Test 01: Basic functionality
        self.conf                    = None    # Directory /test { .. }
        self.private_server          = False   # True: test runs its own worker
        self.keep_files              = False   # -c keeps external fixtures too
        self.wrapper_sensitive       = False   # True: timing assumptions break under wrappers
        self.request                 = ""      # GET / HTTP/1.0
        self.proxy_suitable          = True
        self.post                    = None
        self.expected_error          = None
        self.expected_content        = None
        self.forbidden_content       = None
        self.disabled                = False
        self._initialize()

    def NeedsSharedServer (self):
        """Whether the test talks to the runner's shared server.

        Tests that start their own worker (LocalServer in tls_helpers)
        set `private_server` and must not contribute to or depend on the
        shared configuration.  The runner uses this to skip starting the
        shared server when no selected test needs it.
        """
        return not self.private_server

    def SupportsWrapper (self):
        """Whether the test is meaningful while under a server wrapper.

        Timing assertions and wall-clock bounds can fail under Valgrind
        or sanitizer overhead even when the server is correct.  Such
        tests set `wrapper_sensitive`.
        """
        return not self.wrapper_sensitive

    def _initialize (self):
        self.ssl                     = None
        self.is_ssl                  = False
        self.reply                   = b""     # "200 OK"..
        self.version                 = None    # HTTP/x.y: 9, 0 or 1
        self.reply_err               = None    # 200

    @staticmethod
    def _ssl_context ():
        return client_context ()

    def OpenSocket (self, host, port, timeout=5):
        timeout = wrappers.scale_timeout (timeout)
        s = socket.create_connection((host, port), timeout)
        s.settimeout(timeout)
        if self.is_ssl:
            try:
                s = self._ssl_context().wrap_socket (s)
            except Exception:
                s.close()
                raise
        return s

    def _safe_read (self, s):
        while True:
            try:
                if self.ssl:
                    return self.ssl.recv (DEFAULT_READ)
                return s.recv (DEFAULT_READ)
            except OSError as e:
                if e.errno in (errno.EAGAIN,
                               errno.EWOULDBLOCK,
                               errno.EINPROGRESS):
                    continue
                raise

    def _do_request (self, host, port):
        s = None
        for res in socket.getaddrinfo (host, port, socket.AF_UNSPEC, socket.SOCK_STREAM):
            af, socktype, proto, canonname, sa = res

            try:
                s = socket.socket(af, socktype, proto)
            except OSError:
                continue

            try:
                s.connect(sa)
            except OSError:
                s.close()
                s = None
                continue
            break

        if s is None:
            raise Exception("Couldn't connect to the server")

        if self.is_ssl:
            try:
                self.ssl = self._ssl_context().wrap_socket (s)
            except Exception as e:
                s.close()
                raise Exception("Couldn't handshake SSL: "+str(e))

        request = _to_bytes (self.request) + b"\r\n"
        if self.post is not None:
            request += _to_bytes (self.post)

        conn = self.ssl if self.ssl else s
        try:
            conn.sendall (request)

            while True:
                try:
                    d = self._safe_read (s)
                except Exception:
                    d = b''

                if not len(d):
                    break
                self.reply += d
        finally:
            conn.close()

    def _parse_output (self):
        if not len(self.reply):
            raise Exception("Empty header")

        # Protocol version
        reply = self.reply.split(b'\r', 1)[0]
        if reply[:8] == b"HTTP/0.9":
            self.version = 9
        elif reply[:8] == b"HTTP/1.0":
            self.version = 0
        elif reply[:8] == b"HTTP/1.1":
            self.version = 1
        else:
            raise Exception("Invalid header, len=%d: '%s'" % (len(reply), _display(reply)))

        # Error code
        reply = reply[9:]
        try:
            self.reply_err = int (reply[:3])
        except Exception:
            raise Exception("Invalid header, version=%d len=%d: '%s'" % (self.version, len(reply), _display(reply)))

    def _check_result_expected_item (self, item):
        if isinstance(item, bytes):
            prefix = b"file:"
        elif isinstance(item, str):
            prefix = "file:"
        else:
            raise Exception("Syntax error")

        if item.startswith(prefix):
            filename = item[len(prefix):]
            with open(_fs_path(filename), 'rb') as f:
                data = f.read()
            if data not in self.reply:
                return -1
        else:
            if _to_bytes(item) not in self.reply:
                return -1

        return 0

    def _check_result_forbidden_item (self, item):
        if isinstance(item, bytes):
            prefix = b"file:"
        elif isinstance(item, str):
            prefix = "file:"
        else:
            raise Exception("Syntax error")

        if item.startswith(prefix):
            filename = item[len(prefix):]
            with open(_fs_path(filename), 'rb') as f:
                data = f.read()
            if data in self.reply:
                return -1
        else:
            if _to_bytes(item) in self.reply:
                return -1

        return 0

    def _check_result (self):
        if self.reply_err != self.expected_error:
            return -1

        if self.expected_content is not None:
            if isinstance(self.expected_content, (str, bytes)):
                r = self._check_result_expected_item (self.expected_content)
                if r == -1:
                    return -1
            elif isinstance(self.expected_content, list):
                for entry in self.expected_content:
                    r = self._check_result_expected_item (entry)
                    if r == -1:
                        return -1
            else:
                raise Exception("Syntax error")


        if self.forbidden_content is not None:
            if isinstance(self.forbidden_content, (str, bytes)):
                r = self._check_result_forbidden_item (self.forbidden_content)
                if r == -1:
                    return -1
            elif isinstance(self.forbidden_content, list):
                for entry in self.forbidden_content:
                    r = self._check_result_forbidden_item (entry)
                    if r == -1:
                        return -1
            else:
                raise Exception("Syntax error")

        r = self.CustomTest()
        if r == -1:
            return -1

        return 0

    def Clean (self):
        self._initialize()

    def Precondition (self):
        return True

    def Prepare (self, www):
        None

    def JustBefore (self, www):
        None

    def JustAfter (self, www):
        None

    def CustomTest (self):
        return 0

    def Run (self, host, port):
        self._do_request(host, port)
        self._parse_output()
        return self._check_result()

    def __str__ (self):
        # Figure the test number
        tmp = self.file.split("-")
        if len(tmp) and tmp[0].isdigit():
            num = tmp[0]
        else:
            num = "???"

        # Render the string
        src  = "\tName     = %s\n" % (self.name)
        src += "\tNumber   = %s\n" % (num)

        if self.version == 9:
            src += "\tProtocol = HTTP/0.9\n"
        elif self.version == 0:
            src += "\tProtocol = HTTP/1.0\n"
        elif self.version == 1:
            src += "\tProtocol = HTTP/1.1\n"

        if self.conf is not None:
            src += "\tConfig   = %s\n" % (self.conf)

        reply_text  = _display (self.reply)
        header_full = reply_text.split ("\r\n\r\n")[0]
        headers     = header_full.split ("\r\n")
        requests    = _display (self.request).split ("\r\n")

        src += "\tRequest  = %s\n" % (requests[0])
        for request in requests[1:]:
            if len(request) > 1:
                src += "\t\t%s\n" %(request)

        if self.post is not None and not self.nobody:
            src += "\tPost     = %s\n" % (_display(self.post))

        if self.expected_error is not None:
            src += "\tExpected = Code: %d\n" % (self.expected_error)
        else:
            src += "\tExpected = Code: UNSET!\n"

        if self.expected_content is not None:
            src += "\tExpected = Content: %s\n" % (self.expected_content)

        if self.forbidden_content is not None:
            src += "\tForbidden= Content: %s\n" % (self.forbidden_content)

        src += "\tReply    = %s\n" % (headers[0])
        for header in headers[1:]:
            src += "\t\t%s\n" %(header)

        if not self.nobody:
            body = reply_text[len(header_full)+4:]
            src += "\tBody len = %d\n" % (len(body))
            src += "\tBody     = %s\n" % (body)

        return src

    def Mkdir (self, www, dir, mode=0o777):
        fulldir = _fs_path (os.path.join (www, dir))
        os.makedirs(fulldir, mode)
        return fulldir

    def WriteFile (self, www, filename, mode=0o444, content=''):
        assert(type(mode) == int)

        fullpath = _fs_path (os.path.join (www, filename))
        with open (fullpath, 'wb') as f:
            f.write (_to_bytes(content))
        os.chmod(fullpath, mode)
        return fullpath

    def SymLink (self, source, target):
        os.symlink (_fs_path(source), _fs_path(target))

    def CopyFile (self, src, dst):
        src_path = _fs_path(src)
        if not os.path.isabs(src_path) and not os.path.exists(src_path):
            alt = os.path.join (BASE_DIR, src_path)
            if os.path.exists(alt):
                src_path = alt
        with open (src_path, 'rb') as f:
            data = f.read()
        with open (_fs_path(dst), 'wb') as f:
            f.write (data)

    def Remove (self, www, filename):
        fullpath = _fs_path (os.path.join (www, filename))
        if os.path.isfile(fullpath):
            os.unlink (fullpath)
        else:
            from shutil import rmtree
            try:
                rmtree (fullpath)
            except: pass

    def WriteTemp (self, content):
        while True:
            name = self.tmp + "/%s" % (letters_random(40))
            if not os.path.exists(name): break

        name = _fs_path(name)
        with open (name, "wb") as f:
            f.write (_to_bytes(content))
        return name

    class Digest:
        def __init__ (self):
            self.response = None
            self.vals     = {}

        def ParseHeader (self, reply):
            reply = _display (reply)
            ret = {"cnonce":"",
                   "nonce":"",
                   "qop":"",
                   "nc":""}

            pos1 = reply.find ("WWW-Authenticate: Digest ") + 25
            pos2 = reply.find ("\r", pos1)
            line = reply[pos1:pos2]

            for item in line.split(", "):
                pos   = item.find("=")
                name  = item[:pos]
                value = item[pos+1:]

                if value[0] == '"':
                    value = value[1:]
                if value[-1] == '"':
                    value = value[:-1]

                ret[name] = value
            return ret

        def CalculateResponse (self, user, realm, passwd, method, url, nonce, qop, cnonce, nc):
            md5obj = md5()
            md5obj.update(_to_bytes("%s:%s:%s" % (user, realm, passwd)))
            a1 = md5obj.hexdigest()

            md5obj = md5()
            md5obj.update(_to_bytes("%s:%s" % (method, url)))
            ha2 = md5obj.hexdigest()

            md5obj = md5()
            md5obj.update(_to_bytes("%s:%s:" % (a1, nonce)))

            if qop is not None:
                md5obj.update(_to_bytes("%s:" %(nc)))
                md5obj.update(_to_bytes("%s:" %(cnonce)))
                md5obj.update(_to_bytes("%s:" %(qop)))

            md5obj.update(_to_bytes(ha2))
            final = md5obj.hexdigest()

            return final

    def Precondition_UserHome (self, home_subdir="public_html"):
        try:
            user = os.getlogin()
        except OSError:
            return False

        home = os.path.expanduser("~")
        if not home:
            return False

        public_html = os.path.join (home, home_subdir)

        # Look for the public_html directory
        if not os.path.exists(public_html):
            return False

        return public_html, user


class TestCollection (TestBase):
    def __init__ (self, file):
        TestBase.__init__(self, file)

        self.tests    = []
        self.num      = 0
        self.disabled = False
        self.delay    = 0

    def NeedsSharedServer (self):
        # Collections can fill their test list at run time (JustBefore), so
        # an empty one falls back to its own flag instead of looking like a
        # private-server test.
        if not self.tests:
            return not self.private_server
        return any (t.NeedsSharedServer () for t in self.tests)

    def SupportsWrapper (self):
        if not self.tests:
            return not self.wrapper_sensitive
        return ((not self.wrapper_sensitive) and
                all (t.SupportsWrapper () for t in self.tests))

    def Add (self, test):
        self.num += 1

        if (test.name == None) or len(test.name) == 0:
            test.name = self.name + ", Part %d" % (self.num)

        test.tmp            = self.tmp
        test.keep_files     = self.keep_files
        test.nobody         = self.nobody
        test.php_conf       = self.php_conf
        test.proxy_suitable = self.proxy_suitable
        test.is_ssl         = self.is_ssl

        self.tests.append (test)
        return test

    def Empty (self):
        self.tests = []
        self.num   = 0

    def Clean (self):
        for t in self.tests:
            self.current_test = t
            t.Clean()

    def Precondition (self):
        for t in self.tests:
            self.current_test = t
            if t.Precondition() == False:
                return False
        return True

    def Prepare (self, www):
        for t in self.tests:
            self.current_test = t
            t.Prepare(www)

    def JustBefore (self, www):
        for t in self.tests:
            self.current_test = t
            t.JustBefore(www)

    def JustAfter (self, www):
        current = self.current_test

        for t in self.tests:
            self.current_test = t
            t.JustAfter(www)

        self.current_test = current

    def Run (self, host, port):
        for t in self.tests:
            self.current_test = t
            r = t.Run(host, port)
            if r == -1: return r

            if self.delay > 0:
                time.sleep (self.delay)
        return r

    def __str__ (self):
        return str(self.current_test)
