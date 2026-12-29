"""Exercise the source admin and CTK with the build's configured.py."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from contextlib import redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from unittest.mock import Mock, patch

ADMIN = Path(__file__).resolve().parent
# Make runs this from the build admin directory. Wizards locate their
# resources relative to the application directory, just as in server.py.
sys.path[:0] = [os.getcwd(), str(ADMIN), str(ADMIN / 'CTK')]
os.chdir(ADMIN)

import CTK
from CTK.Server import ServerHandler, get_scgi, get_server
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
        lock_patch = patch.object(get_server(), 'post_lock', CTK.cfg.lock)
        lock_patch.start()
        self.addCleanup(lock_patch.stop)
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

    def test_literal_percent_in_saved_page(self):
        import Cherokee
        self.request('/advanced')
        for name in ('café%2Fworker.pid', 'a%20b.pid', '100%', 'x%%y', '%(title)s'):
            with self.subTest(name=name):
                value = str(Path(self.temp) / name)
                post = urlencode({'server!pid_file': value}).encode()
                _, result = self.request('/advanced/apply', post)
                self.assertEqual(json.loads(result)['ret'], 'ok')
                with patch.object(Cherokee.server, 'is_alive', return_value=False):
                    self.assertEqual(self.request('/save')[0]['Status'], '200')
                CTK.cfg.load()
                self.assertEqual(CTK.cfg.get_val('server!pid_file'), value)
                headers, page = self.request('/advanced')
                self.assertEqual(headers['Status'], '200')
                self.assertIn(f'value="{value}"', page.decode())
                self.assertIn('/help/config_advanced.html', page.decode())
                self.assertEqual(CTK.RawHTML(value).Render().toStr(), value)
                self.assertEqual(json.loads(CTK.RawHTML(value).Render().toJSON())['html'], value)

    def test_concurrent_apply_during_save(self):
        import Cherokee
        self.request('/advanced')
        CTK.cfg['server!timeout'] = '27'
        writing = threading.Event()
        resume = threading.Event()
        replace = os.replace

        def delayed_replace(src, dest):
            if os.path.realpath(dest) == os.path.realpath(self.path):
                writing.set()
                self.assertTrue(resume.wait(5))
            replace(src, dest)

        with patch.object(Cherokee.server, 'is_alive', return_value=False), \
             patch('os.replace', delayed_replace), ThreadPoolExecutor(2) as pool:
            save = pool.submit(self.request, '/save')
            try:
                self.assertTrue(writing.wait(3))
                apply = pool.submit(self.request, '/advanced/apply', b'server!timeout=31')
                self.assertEqual(json.loads(apply.result(3)[1])['ret'], 'ok')
            finally:
                resume.set()
            self.assertEqual(save.result(3)[0]['Status'], '200')

        self.assertEqual(CTK.Config(str(self.path)).get_val('server!timeout'), '27')
        self.assertEqual(CTK.cfg.get_val('server!timeout'), '31')
        self.assertTrue(CTK.cfg.has_changed())
        self.assertIn('modified', json.loads(self.request('/save/apply/none', b'')[1]))
        CTK.cfg.save()
        self.assertFalse(CTK.cfg.has_changed())
        self.assertEqual(CTK.Config(str(self.path)).get_val('server!timeout'), '31')

    def test_atomic_save(self):
        original = b'server!timeout = 15\n'
        self.path.write_bytes(original)
        self.path.chmod(0o640)
        alias = Path(self.temp) / 'alias.conf'
        alias.symlink_to(self.path.name)
        cfg = CTK.Config(str(alias))
        cfg['server!timeout'] = '27'
        self.assertEqual(cfg.save(validate=lambda snapshot: ['reject']), ['reject'])
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(Path(str(alias) + '.backup').exists())

        for operation in ('fsync', 'replace'):
            for failure in (1, 2):
                with self.subTest(operation=operation, failure=failure):
                    normal = getattr(os, operation)
                    calls = 0

                    def fail(*args):
                        nonlocal calls
                        calls += 1
                        if calls == failure:
                            raise OSError('Simulated disk failure')
                        return normal(*args)

                    with patch.object(os, operation, fail), self.assertRaises(OSError):
                        cfg.save()
                    self.assertEqual(self.path.read_bytes(), original)
                    self.assertTrue(cfg.has_changed())
                    self.assertTrue(alias.is_symlink())
                    self.assertLessEqual({p.name for p in Path(self.temp).iterdir()},
                                         {'test.conf', 'alias.conf', 'alias.conf.backup'})

        cfg.save()
        self.assertTrue(alias.is_symlink())
        self.assertEqual(self.path.read_bytes(), b'server!timeout = 27')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(Path(str(alias) + '.backup').read_bytes(), original)

    def test_configuration_recovery(self):
        import server
        import PageNewConfig
        filename = str(self.path)
        self.assertIsInstance(server._load_configuration(filename), PageNewConfig.Render)
        self.assertIn('directory', server._load_configuration(self.temp)())
        self.path.write_bytes(b'# caf\xe9\nserver!timeout = 15\n')
        self.assertIn('UTF-8', server._load_configuration(filename)())
        self.assertIn(b'\xe9', self.path.read_bytes())
        with patch('builtins.open', side_effect=PermissionError(13, 'Permission denied')):
            page = server._load_configuration(filename)
        self.assertIn('Permission denied', page())

        self.path.write_text('config!version = 1.3.8\n', encoding='utf-8')
        self.assertIn('version', server._load_configuration(filename)())
        self.path.write_text('config!version = 001000007\nvserver!1!rule!10!handler = common\n',
                             encoding='utf-8')
        self.assertIsNone(server._load_configuration(filename))
        self.path.write_bytes(b'# caf\xe9\n')

        def repair():
            self.path.write_text('server!timeout = 31\n', encoding='utf-8')
            self.assertEqual(self.request('/recovery-test')[0]['Status'], '307')

        with patch.object(CTK, 'step', side_effect=repair) as step:
            server.wait_for_configuration(filename)
            step.assert_called_once()
        self.assertEqual(CTK.cfg.get_val('server!timeout'), '31')
        self.assertEqual(CTK.cfg.get_val('config!version'), config_version.config_version_get_current())

    def test_plugin_initialization(self):
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader.exec_module
        entered = threading.Event()
        resume = threading.Event()
        second = threading.Event()
        name = 'ctk_test_plugin'
        path = str(ADMIN / 'plugins' / 'file.py')
        self.addCleanup(CTK.unload_module, name)

        def delayed_exec(source, module):
            if module.__name__ == name:
                entered.set()
                self.assertTrue(resume.wait(5))
            return loader(source, module)

        def lookup():
            second.set()
            return CTK.load_module_pyc(path, name).Plugin_file

        with patch.object(SourceFileLoader, 'exec_module', delayed_exec), ThreadPoolExecutor(2) as pool:
            first = pool.submit(CTK.load_module_pyc, path, name)
            try:
                self.assertTrue(entered.wait(3))
                other = pool.submit(lookup)
                self.assertTrue(second.wait(3))
                self.assertFalse(other.done())
            finally:
                resume.set()
            self.assertIs(other.result(3), first.result(3).Plugin_file)

        CTK.unload_module(name)
        with patch.object(SourceFileLoader, 'exec_module', side_effect=ImportError), \
             self.assertRaises(ImportError):
            CTK.load_module_pyc(path, name)
        self.assertNotIn(name, sys.modules)
        self.assertIsNotNone(CTK.load_module_pyc(path, name).Plugin_file)

    def test_freebsd_cpu_info(self):
        import SystemStats
        import SystemStatsWidgets
        for cpus, virtual, expected in ((4, 8, '2'), (4, 4, '1'), (4, None, '4'),
                                        (0, 8, '8'), (None, 8, '8')):
            values = {'hw.ncpu': cpus, 'kern.threads.virtual_cpu': virtual}

            def sysctl(command):
                key = command.split()[-1]
                val = values.get(key)
                return {'stdout': f'{key}: {val}\n' if val is not None else ''}

            stats = SystemStats.System_stats()
            with patch.object(popen, 'popen_sync', sysctl), \
                 patch.object(SystemStats, 'get_system_stats', return_value=stats):
                SystemStats.System_stats__FreeBSD._read_info_cpu_and_mem(stats)
                self.assertEqual(stats.cpu.num, expected)
                self.assertTrue(SystemStatsWidgets.CPU_Info().Render().html)

    def test_save_during_reorder(self):
        import PageVServers
        cfg = CTK.cfg
        cfg.apply_chunk('vserver!1!nick = first\nvserver!2!nick = second')
        route = '^/test/reorder$'
        CTK.publish(route, PageVServers.reorder, arg='order', method='POST')
        self.addCleanup(CTK.unpublish, route)
        paused = threading.Event()
        resume = threading.Event()
        rename = cfg.rename

        def delayed_rename(src, dst):
            paused.set()
            self.assertTrue(resume.wait(5))
            return rename(src, dst)

        with patch.object(cfg, 'rename', delayed_rename), ThreadPoolExecutor(2) as pool:
            reorder = pool.submit(self.request, '/test/reorder', b'order=1,2')
            try:
                self.assertTrue(paused.wait(3))
                save = pool.submit(cfg.save)
                with self.assertRaises(FutureTimeoutError):
                    save.result(0.1)
            finally:
                resume.set()
            self.assertEqual(reorder.result(3)[0]['Status'], '200')
            save.result(3)

        saved = CTK.Config(str(self.path))
        self.assertEqual(saved.get_val('vserver!10!nick'), 'second')
        self.assertEqual(saved.get_val('vserver!20!nick'), 'first')
        self.assertFalse(cfg.has_changed())

    def test_streamed_upload(self):
        from CTK.multipart import read_upload
        payload = bytes(range(256)) * 8192 + b'\r\n--part-X\r\n--part--extra\r\n'
        data = (b'--part\r\nContent-Disposition: form-data; name="note"\r\n\r\ntext\r\n'
                b'--part\r\nContent-Disposition: form-data; name="file"; filename="demo.bin"\r\n'
                b'\r\n' + payload + b'\r\n--part--\r\n')
        env = {'CONTENT_TYPE': 'multipart/form-data; boundary="part"', 'CONTENT_LENGTH': str(len(data))}

        class ShortReads(io.BytesIO):
            def read(stream, n):
                self.assertLessEqual(n, 65536)
                return super().read(min(n, 1019))

        with tempfile.TemporaryFile() as output:
            self.assertEqual(read_upload(ShortReads(data), env, output), 'demo.bin')
            output.seek(0)
            self.assertEqual(output.read(), payload)

        # Keep the error fixtures below the synchronous socketpair capacity.
        small = data.replace(payload, b'short')
        for direct in (True, False):
            CTK.publish('^/bad-upload$', UploadRequest, handler=self.fail, target_dir=self.temp,
                        params=None, direct=direct)
            self.addCleanup(CTK.unpublish, '^/bad-upload$')
            for invalid in (small[:-6], b'', small.replace(b'demo.bin', b'')):
                headers, _ = self.request('/bad-upload', invalid, env['CONTENT_TYPE'])
                self.assertEqual(headers['Status'], '400')
                self.assertEqual(list(Path(self.temp).iterdir()), [])

    def test_incomplete_download(self):
        from http.client import IncompleteRead
        from CTK.Downloader import DownloadEntry

        for length, failure in [('10', None), ('-2', None), ('10', IncompleteRead(b'ab', 8))]:
            response = io.BytesIO(b'abc')
            response.headers = {'Content-Length': length}
            if failure:
                response.read = Mock(side_effect=failure)
            with patch('urllib.request.urlopen', return_value=response), \
                 patch.object(tempfile, 'tempdir', self.temp):
                entry = DownloadEntry('offline')
                entry.run()
            self.assertEqual(entry.status, 'error')
            self.assertLess(entry.percent, 100)
            self.assertIsNone(entry.target_path)
            self.assertEqual(list(Path(self.temp).iterdir()), [])

        for cancel in (True, False):
            response = io.BytesIO(b'abc')
            response.headers = {}
            entry = DownloadEntry('offline')
            if cancel:
                response.read = Mock(side_effect=lambda size: entry.stop())
            with patch('urllib.request.urlopen', return_value=response), \
                 patch.object(tempfile, 'tempdir', self.temp):
                entry.run()
            if cancel:
                self.assertEqual(entry.status, 'stopped')
                self.assertEqual(list(Path(self.temp).iterdir()), [])
            else:
                self.assertEqual(entry.status, 'finished')
                self.assertEqual(Path(entry.target_path).read_bytes(), b'abc')

    def test_desktop_launcher(self):
        # A local child models the delayed authorization prompt and the
        # readiness announcement. No desktop or privileged process is used.
        launcher = ADMIN.parent / 'cherokee' / 'cherokee-admin-launcher.in'
        url = 'http://127.0.0.1:18432/'
        for scenario in ('slow', 'cancel', 'timeout', 'browser', 'silent'):
            with self.subTest(scenario=scenario):
                main = runpy.run_path(str(launcher))['main']
                ns = main.__globals__
                script = "import time\ntime.sleep(0.15)\n"
                if scenario != 'silent':
                    script += f"print('   URL: {url}', flush=True)\n"
                script += 'time.sleep(5)'
                browser = Mock(return_value=1 if scenario == 'browser' else 0)

                def ready(endpoint):
                    self.assertEqual(endpoint, url)
                    if scenario == 'cancel':
                        ns['exiting'] = True
                    return scenario != 'timeout'

                def open_browser(*args):
                    ns['exiting'] = True
                    return browser(*args)

                overrides = dict(find_cherokee_admin=lambda: None,
                                 figure_cherokee_admin_envs=lambda: None,
                                 build_command_as_root=lambda *a: ([sys.executable, '-c', script], os.environ),
                                 http_GET_admin=ready, launch_browser=open_browser,
                                 ADMIN_LAUNCH_TIMEOUT=0.05, report_error=Mock())
                with patch.dict(ns, overrides), patch.object(sys, 'argv', [str(launcher), '-u']), \
                     patch.object(os, 'getuid', return_value=0 if scenario == 'silent' else 1000), \
                     patch('subprocess.check_output', return_value=''), \
                     open(os.devnull, 'w') as discard, redirect_stdout(discard):
                    self.assertEqual(main(), 0 if scenario == 'slow' else 1)
                    self.assertEqual(browser.called, scenario in ('slow', 'browser'))
                    self.assertFalse(ns['runner'].is_alive())
                    self.assertIsNotNone(ns['runner'].popen.returncode)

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
