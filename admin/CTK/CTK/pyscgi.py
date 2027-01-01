"""
pyscgi.py - Portable SCGI implementation

This module has been written as part of the Cherokee project:
               http://www.cherokee-project.com/
"""

# Copyright (c) 2006-2026, Alvaro Lopez Ortega <alvaro@alobbs.com>
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
# * Redistributions of source code must retain the above copyright
#   notice, this list of conditions and the following disclaimer.
# * Redistributions in binary form must reproduce the above copyright
#   notice, this list of conditions and the following disclaimer in
#   the documentation and/or other materials provided with the
#   distribution.
# * The name "Alvaro Lopez Ortega" may not be used to endorse or
#   promote products derived from this software without specific prior
#   written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# REGENTS OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

import socketserver
import socket

__version__   = '1.16.1'
__author__    = 'Alvaro Lopez Ortega'
__copyright__ = 'Copyright (C) 2011-2026 Alvaro Lopez Ortega'
__license__   = 'BSD'


class SCGIHandler (socketserver.StreamRequestHandler):
    def __init__ (self, request, client_address, server):
        self.env    = {}
        self.post   = None
        socketserver.StreamRequestHandler.__init__ (self, request, client_address, server)

    def _read_exactly (self, size):
        if size < 0:
            raise ValueError('Negative SCGI length')
        data = self.rfile.read(size)
        if len(data) != size:
            raise EOFError('Incomplete SCGI request')
        return data

    def send (self, buf):
        if isinstance(buf, str):
            buf = buf.encode('utf-8')
        self.wfile.write(buf)

    def __read_env (self):
        # Use the same buffered stream for headers, form data and uploads.
        size = bytearray()
        while (ch := self._read_exactly(1)) != b':':
            if not ch.isdigit():
                raise ValueError('Malformed SCGI netstring length')
            size.extend(ch)

        headers = self._read_exactly(int(size))
        if self._read_exactly(1) != b',' or not headers.endswith(b'\0'):
            raise ValueError('Malformed SCGI netstring')
        items = headers[:-1].decode('utf-8').split('\0')
        if len(items) % 2:
            raise ValueError('Malformed SCGI environment')
        self.env = dict(zip(items[::2], items[1::2]))

    def handle_post (self):
        if self.post is None and 'CONTENT_LENGTH' in self.env:
            self.post = self._read_exactly(int(self.env['CONTENT_LENGTH']))

    def handle (self):
        # StreamRequestHandler closes both streams and the server owns the
        # socket. Waiting here for the peer to close would tie up a thread.
        self.__read_env()
        self.handle_request()

    def handle_request (self):
        self.send('Status: 200 OK\r\n')
        self.send("Content-Type: text/plain\r\n\r\n")
        self.send("handle_request() should be overridden")


class ThreadingMixIn_Custom (socketserver.ThreadingMixIn):
    def set_synchronous (self, sync):
        assert type(sync) == bool
        self.syncronous = sync

    def process_request (self, request, client_address):
        if hasattr(self, 'syncronous') and self.syncronous:
            return self.process_request_thread (request, client_address)

        return socketserver.ThreadingMixIn.process_request (self, request, client_address)


class ThreadingUnixStreamServer_Custom (ThreadingMixIn_Custom, socketserver.UnixStreamServer):
    pass

class ThreadingTCPServer_Custom (ThreadingMixIn_Custom, socketserver.TCPServer):
    def server_bind (self):
        host = self.server_address[0]
        port = self.server_address[1]

        # Binding to a IP/host
        if host:
            return self.server_bind_multifamily()

        # Binding all interfaces
        return socketserver.TCPServer.server_bind (self)

    def server_bind_multifamily (self):
        # Loop over the different addresses of 'host'
        host = self.server_address[0]
        port = self.server_address[1]
        addresses = socket.getaddrinfo (str(host), int(port), socket.AF_UNSPEC,
                                        socket.SOCK_STREAM, 0, socket.AI_PASSIVE)

        # Find a suitable address
        s = None
        for res in addresses:
            af, socktype, protocol, canonicalname, sa = res

            # Create socket
            try:
                s = socket.socket (af, socktype, protocol)
            except socket.error:
                s = None
                continue

            # Bind
            try:
                if self.allow_reuse_address:
                    s.setsockopt (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(sa)
            except socket.error:
                s.close()
                s = None
                continue

            break

        # If none successfully bind report error
        if not s:
            raise socket.error("Could not create server socket")

        self.socket.close()
        self.socket = s

        # Finally, fix the server_address
        self.server_address = self.socket.getsockname()


# TCP port
#
class SCGIServer (ThreadingTCPServer_Custom):
    def __init__(self, handler_class=SCGIHandler, host="", port=4000):
        self.allow_reuse_address = True
        ThreadingTCPServer_Custom.__init__ (self, (host, port), handler_class)

class SCGIServerFork (socketserver.ForkingTCPServer):
    def __init__(self, handler_class=SCGIHandler, host="", port=4000):
        self.allow_reuse_address = True
        socketserver.ForkingTCPServer.__init__ (self, (host, port), handler_class)

# Unix socket
#
class SCGIUnixServer (ThreadingUnixStreamServer_Custom):
    def __init__(self, unix_socket, handler_class=SCGIHandler):
        self.allow_reuse_address = True
        ThreadingUnixStreamServer_Custom.__init__ (self, unix_socket, handler_class)

class SCGIUnixServerFork (socketserver.UnixStreamServer):
    def __init__(self, unix_socket, handler_class=SCGIHandler):
        self.allow_reuse_address = True
        socketserver.UnixStreamServer.__init__ (self, unix_socket, handler_class)


def ServerFactory (threading=False, *args, **kargs):
    unix_socket = kargs.get('unix_socket', None)

    if threading:
        if unix_socket:
            return SCGIUnixServer (*args, **kargs)
        else:
            return SCGIServer(*args, **kargs)
    else:
        if unix_socket:
            return SCGIUnixServerFork(*args, **kargs)
        else:
            return SCGIServerFork(*args, **kargs)
