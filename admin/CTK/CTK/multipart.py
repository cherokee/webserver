"""Decode the single file field sent by CTK's upload widgets."""

from email import policy
from email.parser import BytesParser


def read_upload(stream, environ):
    content_type = environ['CONTENT_TYPE']
    length = int(environ['CONTENT_LENGTH'])
    if length <= 0:
        raise ValueError('Missing upload body')
    body = stream.read(length)
    if len(body) != length:
        raise EOFError('Incomplete upload body')

    headers = f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'
    message = BytesParser(policy=policy.default).parsebytes(headers.encode() + body)
    for part in message.iter_parts():
        if part.get_param('name', header='content-disposition') != 'file':
            continue
        # Browsers may supply a full client-side path.
        name = (part.get_filename() or '').replace('\\', '/').rsplit('/', 1)[-1]
        if name in ('', '.', '..'):
            raise ValueError('Missing upload filename')
        return name, part.get_payload(decode=True) or b''
    raise ValueError('Missing upload field')
