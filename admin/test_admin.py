"""Exercise the source admin and CTK with the build's configured.py."""

import importlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ADMIN = Path(__file__).resolve().parent
# Make runs this from the build admin directory. Wizards locate their
# resources relative to the application directory, just as in server.py.
sys.path[:0] = [os.getcwd(), str(ADMIN), str(ADMIN / 'CTK')]
os.chdir(ADMIN)

import CTK
from CTK.Server import ServerHandler, get_scgi
from CTK.Uploader import UploadRequest
import config_version
import configured
import popen


def setUpModule():
    CTK.add_plugin_dir(str(ADMIN))
    # Importing Cherokee normally consults ps and the installed worker.
    with patch.object(popen, 'popen_sync', return_value={'stdout': ''}):
        for path in sorted(ADMIN.glob('*.py')):
            if path.stem != 'test_admin':
                importlib.import_module(path.stem)
        for directory in ('plugins', 'wizards'):
            for path in sorted((ADMIN / directory).glob('*.py')):
                if path.name != '__init__.py' and not CTK.load_module(path.stem, directory):
                    raise ImportError(path)


class AdminTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = tmp.name
        self.path = Path(self.temp) / 'test.conf'
        CTK.cfg.file = str(self.path)
        CTK.cfg.load()

    def request(self, uri, data=None, content_type='application/x-www-form-urlencoded'):
        method = 'POST' if data is not None else 'GET'
        data = data or b''
        env = (f'CONTENT_LENGTH\0{len(data)}\0SCGI\0' '1\0'
               f'REQUEST_METHOD\0{method}\0REQUEST_URI\0{uri}\0'
               f'CONTENT_TYPE\0{content_type}\0').encode()
        client, backend = socket.socketpair()
        with client, backend:
            client.settimeout(3)
            backend.settimeout(3)
            client.sendall(str(len(env)).encode() + b':' + env + b',' + data)
            client.shutdown(socket.SHUT_WR)
            errors = []
            def handle():
                try:
                    ServerHandler(backend, None, None)
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    try:
                        backend.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
            thread = threading.Thread(target=handle)
            thread.start()
            with client.makefile('rb') as stream:
                head, body = stream.read().split(b'\r\n\r\n', 1)
            thread.join(3)
            self.assertFalse(thread.is_alive(), 'admin handler did not finish')
            if errors:
                raise errors[0]
        headers = dict(line.split(': ', 1) for line in head.decode().split('\r\n'))
        self.assertEqual(int(headers['Content-Length']), len(body))
        with self.assertRaises(RuntimeError):
            get_scgi()
        return headers, body

    def test_widget_and_tls_settings(self):
        import PageAdvanced
        field = CTK.TextField({'name': 'title', 'value': 'café'.encode()})
        self.assertIn('value="café"', field.Render().html)
        CTK.cfg['server!tls!groups'] = 'X25519:P-256'
        html = PageAdvanced.TLSWidget().Render().html
        self.assertIn('X25519:P-256', html)
        self.assertIn('server!tls!security_level', html)
        self.assertIn('server!tls!ticket_key_file', html)

    def test_form_round_trip(self):
        def echo():
            return '|'.join([CTK.request.path, CTK.request.url, CTK.post.pop('blank'),
                             *CTK.post.get_all('tag'), CTK.post['literal']])

        route = r'^/form$'
        CTK.publish(route, echo, method='POST')
        self.addCleanup(CTK.unpublish, route)
        headers, body = self.request('/form/?tab=1', b'tag=caf%C3%A9&blank=&tag=b&literal=%252F')
        self.assertEqual(headers['Status'], '200')
        self.assertEqual(body.decode(), '/form|/form/?tab=1||café|b|%2F')

    def test_admin_routes(self):
        for uri, target in [('/vserver/12/rule/?tab=1', '/vserver'),
                            ('/vserver/12/rule/content/23/?tab=1', '/vserver/12')]:
            headers, _ = self.request(uri)
            self.assertEqual(headers['Status'], '307')
            self.assertEqual(headers['Location'], target)
        headers, _ = self.request('/vserver/invalid/rule/')
        self.assertEqual(headers['Status'], '404')

        # The specific header operation must win over the generic apply route.
        headers, body = self.request('/vserver/12/rule/content/23/apply/header_op/?tab=1',
                                     b'new_header_op_type=add&new_header_op_name=X-Test&'
                                     b'new_header_op_value=hello')
        self.assertEqual(headers['Content-Type'], 'application/json')
        self.assertEqual(json.loads(body)['ret'], 'ok')
        self.assertEqual(CTK.cfg.get_val('vserver!12!rule!23!header_op!1!value'), 'hello')

    def test_binary_upload(self):
        payload = b'\x00\xff\r\nplain text'
        data = (b'--boundary\r\nContent-Disposition: form-data; name="file"; '
                b'filename="example.bin"\r\nContent-Type: application/octet-stream\r\n\r\n'
                + payload + b'\r\n--boundary--\r\n')

        def receive(filename, directory, target, params):
            return {'filename': filename, 'saved': (Path(directory) / target).read_bytes() == payload}

        for direct in (True, False):
            CTK.publish('^/upload$', UploadRequest, handler=receive, target_dir=self.temp,
                        params=None, direct=direct)
            self.addCleanup(CTK.unpublish, '^/upload$')
            _, body = self.request('/upload', data, 'multipart/form-data; boundary=boundary')
            self.assertEqual(json.loads(body), {'filename': 'example.bin', 'saved': True})

    def test_binary_download(self):
        from CTK.Downloader import DownloadEntry
        payload = b'\x00\xff' * 1025
        self.path.write_bytes(payload)
        with patch.object(tempfile, 'tempdir', self.temp):
            entry = DownloadEntry(self.path.as_uri())
            entry.run()
        self.assertEqual(entry.status, 'finished')
        self.assertEqual(entry.downloaded, len(payload))
        self.assertEqual(Path(entry.target_path).read_bytes(), payload)

    def test_process_output(self):
        result = popen.popen_sync([sys.executable, '-c',
                                   "import sys; print('café'); print('err', file=sys.stderr); sys.exit(7)"],
                                  env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        self.assertEqual(result['retcode'], 7)
        self.assertEqual(result['stdout'], 'café\n')
        self.assertEqual(result['stderr'], 'err\n')

    def test_configuration(self):
        original = b'# Original\r\nserver!timeout = 15\r\nserver!tls!groups = X25519:P-256\r\n'
        self.path.write_bytes(original)
        cfg = CTK.Config(str(self.path))
        self.assertFalse(cfg.has_changed())
        cfg['server!timeout'] = '27'
        self.assertTrue(cfg.has_changed())
        cfg['server!timeout'] = '15'
        cfg['tmp!wizard'] = 'in progress'
        cfg['source!3!nick'] = 'new'
        del cfg['source!3!nick']
        self.assertFalse(cfg.has_changed())
        cfg.apply_chunk('vserver!1!nick = café = 1')
        cfg.clone('vserver!1', 'vserver!2')
        cfg['vserver!2!nick'] = 'copy'
        cfg.save()
        self.assertFalse(cfg.has_changed())
        self.assertEqual(Path(cfg.file + '.backup').read_bytes(), original)
        self.assertNotIn('tmp!', self.path.read_text(encoding='utf-8'))
        cfg['stale'] = 'discard'
        cfg.load()
        self.assertIsNone(cfg['stale'])
        self.assertEqual(cfg.get_val('vserver!1!nick'), 'café = 1')
        self.assertEqual(cfg.get_val('server!tls!groups'), 'X25519:P-256')

    def test_upgrade_twice(self):
        cfg = CTK.cfg
        cfg.apply_chunk('config!version = 001000007\n'
                        'vserver!1!rule!10!match = default\n'
                        'vserver!1!rule!10!encoder!gzip = 1')
        self.assertTrue(config_version.config_version_update_cfg(cfg))
        cfg.save()
        cfg.load()
        self.assertEqual(cfg.get_val('vserver!1!rule!10!encoder!gzip'), 'allow')
        self.assertFalse(config_version.config_version_update_cfg(cfg))
        self.assertFalse(cfg.has_changed())

    def test_manual_index(self):
        import PageHelp
        links = ['basics', 'basics', 'basics_one_two', 'other_topic']
        html = ''.join(f'<a href="{name}.html">{name}</a>' for name in links)
        (Path(self.temp) / 'index.html').write_text(
            f'<body>{html}<div id="footer">footer</div></body>', encoding='utf-8')
        with patch.object(configured, 'DOCDIR', self.temp):
            parser = PageHelp.Parser('index.html')
        self.assertNotIn('footer', parser.body)
        sections = parser.get_sections()['children']
        self.assertEqual([s['text'] for s in sections], ['basics', 'other_topic'])
        self.assertEqual(sections[0]['children'][0]['text'], 'basics_one_two')


if __name__ == '__main__':
    unittest.main()
