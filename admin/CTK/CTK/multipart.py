"""Stream the file field sent by CTK's browser upload widgets."""

from email import policy
from email.message import Message
from email.parser import BytesHeaderParser


_CHUNK = 64 * 1024
_MAX_HEADERS = 64 * 1024


class _Body:
    """Read exactly one SCGI body, retaining split delimiters across reads."""

    def __init__(self, stream, length):
        self.stream = stream
        self.remaining = length
        self.buffer = bytearray()

    def read_more(self):
        if self.remaining <= 0:
            raise EOFError('Incomplete multipart body')
        chunk = self.stream.read(min(_CHUNK, self.remaining))
        if not chunk:
            raise EOFError('Incomplete upload body')
        self.remaining -= len(chunk)
        self.buffer.extend(chunk)

    def headers(self):
        while (end := self.buffer.find(b'\r\n\r\n')) < 0:
            if len(self.buffer) > _MAX_HEADERS + 3:
                raise ValueError('Upload headers too large')
            self.read_more()
        if end > _MAX_HEADERS:
            raise ValueError('Upload headers too large')
        raw = bytes(self.buffer[:end])
        del self.buffer[:end + 4]
        return BytesHeaderParser(policy=policy.default).parsebytes(raw)

    def copy_part(self, marker, output):
        while True:
            pos = self.buffer.find(marker)
            if pos == -1:
                # The last bytes may be the beginning of a delimiter.
                count = max(0, len(self.buffer) - len(marker) + 1)
            else:
                end = pos + len(marker)
                while len(self.buffer) < end + 2:
                    self.read_more()
                suffix = self.buffer[end:end + 2]
                if suffix == b'--':
                    while self.remaining and len(self.buffer) < end + 4:
                        self.read_more()
                final = suffix == b'--' and (len(self.buffer) == end + 2 or
                                             self.buffer[end + 2:end + 4] == b'\r\n')
                if final or suffix == b'\r\n':
                    if output is not None:
                        output.write(self.buffer[:pos])
                    del self.buffer[:end + 2]
                    return final
                # A similar byte sequence inside the file is ordinary data.
                count = pos + 2

            if output is not None:
                output.write(self.buffer[:count])
            del self.buffer[:count]
            if pos == -1:
                self.read_more()


def read_upload(stream, environ, output):
    """Write a single file to output and return its client-side basename."""
    content = Message(policy=policy.default)
    content['Content-Type'] = environ.get('CONTENT_TYPE', '')
    boundary = content.get_boundary()
    if content.get_content_type() != 'multipart/form-data' or not boundary or len(boundary) > 70:
        raise ValueError('Invalid upload boundary')
    marker = b'\r\n--' + boundary.encode('ascii')
    body = _Body(stream, int(environ.get('CONTENT_LENGTH', '0')))
    # The first delimiter has no leading CRLF.
    body.buffer.extend(b'\r\n')
    if body.copy_part(marker, None):
        raise ValueError('Missing upload field')

    filename = None
    while True:
        headers = body.headers()
        selected = headers.get_param('name', header='content-disposition') == 'file'
        if selected:
            if filename is not None:
                raise ValueError('Multiple upload files')
            filename = (headers.get_filename() or '').replace('\\', '/').rsplit('/', 1)[-1]
            if filename in ('', '.', '..'):
                raise ValueError('Missing upload filename')
        if body.copy_part(marker, output if selected else None):
            break

    # Consume any epilogue and detect short bodies before publishing the file.
    while body.remaining:
        body.buffer.clear()
        body.read_more()
    if filename is None:
        raise ValueError('Missing upload field')
    return filename
