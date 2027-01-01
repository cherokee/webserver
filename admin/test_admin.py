"""Exercise the source admin and CTK with the build's configured.py."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from contextlib import redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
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
            self.assertEqual(CTK.post['literal'], CTK.post.get_val('literal'))
            self.assertEqual(CTK.post.get_val('blank', '0'), '0')
            CTK.cfg['server!timeout'] = '15'
            self.assertEqual(CTK.cfg['server!timeout'].value, CTK.cfg.get_val('server!timeout'))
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

    def test_save_ownership_error(self):
        original = b'server!timeout = 15\n'
        self.path.write_bytes(original)
        cfg = CTK.Config(str(self.path))
        cfg['server!timeout'] = '27'
        config_module = importlib.import_module(CTK.Config.__module__)
        target = os.stat(self.path)
        real_fstat = os.fstat

        def mismatched_owner(fd):
            info = real_fstat(fd)
            if (info.st_ino, info.st_dev) == (target.st_ino, target.st_dev):
                return Mock(st_uid=target.st_uid + 1, st_gid=target.st_gid + 1)
            return info

        with patch.object(config_module.os, 'fstat', mismatched_owner), \
             patch.object(config_module.os, 'fchown',
                          side_effect=PermissionError(1, 'Operation not permitted')):
            with self.assertRaises(PermissionError) as caught:
                cfg.save()
        self.assertIn('file owner or root', str(caught.exception))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertTrue(cfg.has_changed())
        self.assertFalse(Path(str(self.path) + '.backup').exists())
        self.assertEqual({p.name for p in Path(self.temp).iterdir()}, {'test.conf'})

        cfg.save()
        self.assertFalse(cfg.has_changed())
        self.assertEqual(CTK.Config(str(self.path)).get_val('server!timeout'), '27')
        self.assertEqual(Path(str(self.path) + '.backup').read_bytes(), original)

    def test_new_config_save_outside_lock(self):
        import PageNewConfig
        route = f'^{PageNewConfig.URL_APPLY}'
        CTK.publish(route, PageNewConfig.apply, method='POST', post_lock=False)
        self.addCleanup(CTK.unpublish, route)
        if self.path.exists():
            self.path.unlink()
        CTK.cfg.file = str(self.path)
        CTK.cfg.load()
        real_save = CTK.cfg.save
        lock_free = []

        def checked_save(*args, **kwargs):
            acquired = []
            def attempt():
                got = CTK.cfg.lock.acquire(blocking=False)
                acquired.append(got)
                if got:
                    CTK.cfg.lock.release()
            worker = threading.Thread(target=attempt)
            worker.start()
            worker.join(2)
            lock_free.append(bool(acquired) and acquired[0])
            return real_save(*args, **kwargs)

        with patch.object(CTK.cfg, 'save', checked_save):
            headers, body = self.request('/create_config/apply', b'create=development')
        self.assertEqual(headers['Status'], '200')
        self.assertEqual(json.loads(body)['ret'], 'ok')
        self.assertTrue(lock_free and all(lock_free))
        self.assertFalse(CTK.cfg.has_changed())
        saved = CTK.Config(str(self.path))
        self.assertEqual(saved.get_val('server!bind!1!port'), '1234')
        self.assertEqual(saved.get_val('server!log_flush_lapse'), '0')
        self.assertEqual(saved.get_val('vserver!1!error_writer!type'), 'stderr')
        self.assertEqual(saved.get_val('source!2!host'), 'localhost:8000')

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

    def test_darwin_cpu_profiler(self):
        import SystemStats
        import SystemStatsWidgets
        samples = [
            ("apple", "Hardware Overview:\n\n"
             "      Chip: Apple M3 Pro\n"
             "      Total Number of Cores: 14 (10 performance and 4 efficiency)\n",
             '', '', '14'),
            ("intel", "Hardware Overview:\n\n"
             "      Processor Speed: 2.6 GHz\n"
             "      Number of Processors: 1\n"
             "      Total Number of Cores: 4\n",
             '2.6 GHz', '1', '4'),
            ("empty", '', '', '', '1'),
        ]
        for name, output, speed, num, cores in samples:
            with self.subTest(sample=name):
                stats = SystemStats.System_stats()
                with patch.object(popen, 'popen_sync', return_value={'stdout': output}):
                    SystemStats.System_stats__Darwin._read_profiler(stats)
                self.assertEqual(stats.cpu.speed, speed)
                self.assertEqual(stats.cpu.num, num)
                self.assertEqual(stats.cpu.cores, cores)
                self.assertTrue(SystemStatsWidgets.CPU_Info().Render().html)

    def test_language_selection(self):
        import PageIndex
        import consts
        self.assertIn('pt_BR', [code for code, _title in consts.AVAILABLE_LANGUAGES])
        self.assertNotIn('po_BR', [code for code, _title in consts.AVAILABLE_LANGUAGES])

        locale = Path(self.temp) / 'locale'
        for code in ('pt_BR', 'en'):
            catalog = locale / code / 'LC_MESSAGES'
            catalog.mkdir(parents=True)
            (catalog / 'cherokee.mo').write_bytes(b'')

        with patch.object(PageIndex, 'LOCALEDIR', str(locale)), \
             patch.object(PageIndex.CTK.i18n, 'active_lang', 'po_BR'):
            html = PageIndex.LanguageSelector().Render().html
        self.assertIn('<option value="pt_BR" selected="true"', html)
        self.assertNotIn('po_BR', html)

        with patch.object(PageIndex, 'LOCALEDIR', str(locale)), \
             patch.object(PageIndex.CTK.i18n, 'active_lang', 'en_US.UTF-8'):
            html = PageIndex.LanguageSelector().Render().html
        self.assertIn('<option value="en" selected="true"', html)

        with patch.object(PageIndex, 'LOCALEDIR', str(locale)), \
             patch.object(PageIndex.CTK.i18n, 'install_translation') as install:
            for code in ('po_BR', 'pt_BR'):
                with self.subTest(code=code):
                    self.assertTrue(PageIndex.language_set(code))
                    install.assert_called_with('cherokee', str(locale), ['pt_BR'])
            CTK.cfg['admin!lang'] = 'po_BR'
            self.assertTrue(PageIndex.language_set(CTK.cfg.get_val('admin!lang')))
            install.assert_called_with('cherokee', str(locale), ['pt_BR'])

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

    def test_xmlrpc_connection(self):
        from XMLServerDigest import CustomTransport
        origin = 'backend.example:8080'
        proxy = 'http://proxy.example:8888'
        for local, address, host, port, target in (
                (True, proxy, 'backend.example', 8080, '/RPC2'),
                (False, '', 'backend.example', 8080, '/RPC2'),
                (False, proxy, 'proxy.example', 8888, f'http://{origin}/RPC2')):
            with self.subTest(local=local, address=address):
                transport = CustomTransport({'http': address}, local=local)
                conn = transport.make_connection(origin)
                self.assertEqual((conn.host, conn.port), (host, port))
                with patch.object(conn, 'send') as send:
                    transport._send_post_request(conn, '/RPC2', b'')
                    transport.send_host(conn, origin)
                    conn.endheaders()
                lines = send.call_args.args[0].decode().split('\r\n')
                self.assertEqual(lines[0], f'POST {target} HTTP/1.1')
                self.assertEqual([s for s in lines if s.lower().startswith('host:')],
                                 [f'Host: {origin}'])

    def test_standalone_scgi_examples(self):
        # The standalone distribution has pyscgi.py but no CTK package.
        root = ADMIN / 'CTK'
        probe = ('import runpy, sys; sys.path.insert(0, sys.argv[1]); '
                 'runpy.run_path(sys.argv[2]); assert "pyscgi" in sys.modules')
        for script in ('test1_env.py', 'test2_post.py'):
            subprocess.run([sys.executable, '-IBS', '-c', probe,
                            root / 'CTK', root / 'tests' / script], check=True)

    def test_launcher_help_and_missing_admin(self):
        launcher = ADMIN.parent / 'cherokee' / 'cherokee-admin-launcher.in'
        with patch.object(sys, 'argv', [str(launcher), '--help']), \
             patch('subprocess.call') as call:
            with self.assertRaises(SystemExit):
                runpy.run_path(str(launcher), run_name='__main__')
        call.assert_called_once()
        self.assertTrue(call.call_args.args[0][0].endswith('cherokee-admin'))
        self.assertEqual(call.call_args.args[0][1], '--help')

        main = runpy.run_path(str(launcher))['main']
        ns = main.__globals__
        report = Mock()
        with patch.dict(ns, {'find_cherokee_admin': lambda: True,
                              'report_error': report}):
            self.assertEqual(main(), 1)
        report.assert_called_once()
        self.assertIn('Could not find cherokee-admin', report.call_args.args[0])

    def test_ctk_run_cli(self):
        generated = Path(configured.__file__).resolve().parent
        script = generated / 'CTK' / 'CTK-run'
        self.assertTrue(script.is_file())

        def run(*args):
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, timeout=30)

        result = run('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('SCGI_PORT', result.stdout)
        missing = str(Path(self.temp) / 'missing.py')
        result = run(missing)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No such application', result.stderr)
        app = Path(self.temp) / 'app.py'
        app.write_text('', encoding='utf-8')
        result = run('-s', '0', str(app))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('between 1 and 65535', result.stderr)

        captured = {}
        class FakeServer:
            def __init__(self, command, env=None):
                captured['command'] = command
                captured['env'] = env
                captured['config'] = Path(command[2]).read_text(encoding='utf-8')
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def terminate(self):
                pass
            def wait(self):
                return 0

        ctk_run = runpy.run_path(str(script))
        root = Path(self.temp) / 'ctk'
        root.mkdir()
        with patch.object(sys, 'argv', [str(script), '-d', str(root),
                                        '-s', '8125', str(app)]), \
             patch('subprocess.Popen', FakeServer), patch('signal.signal'):
            self.assertEqual(ctk_run['main'](), 0)
        self.assertTrue(captured['command'][0].endswith('/cherokee'))
        self.assertEqual(captured['command'][1], '-C')
        self.assertIn('source!1!host = 127.0.0.1:8125', captured['config'])
        self.assertIn(f'vserver!10!document_root = {root}', captured['config'])
        self.assertIn(str(root), captured['env']['PYTHONPATH'].split(os.pathsep))
        interpreter = [line for line in captured['config'].splitlines()
                       if line.startswith('source!1!interpreter = ')][0]
        argv = __import__('util').parse_command_line(
            interpreter.split(' = ', 1)[1])
        self.assertEqual(argv[:2], [sys.executable, str(app)])

    def test_desktop_paths(self):
        root = Path(os.path.realpath(self.temp))
        binary = root / 'custom-sbin' / 'cherokee-admin'
        library = root / 'lib64' / 'libcherokee.so'
        launcher = root / 'bin' / 'cherokee-admin-launcher'
        for path in (binary, library, root / 'sbin' / binary.name,
                     root / 'lib' / library.name):
            path.parent.mkdir()
            path.touch()
        launcher.parent.mkdir()
        source = (ADMIN.parent / 'cherokee' / (launcher.name + '.in')).read_text()
        source = source.replace('@CHEROKEE_PATH_SBINDIR@', str(binary.parent))
        source = source.replace('@CHEROKEE_PATH_LIBDIR@', str(library.parent))
        launcher.write_text(source)
        ns = runpy.run_path(str(launcher))['main'].__globals__
        variable = 'DYLD_LIBRARY_PATH' if sys.platform == 'darwin' else 'LD_LIBRARY_PATH'
        with patch.dict(os.environ, {variable: f'{root}/lib:{library.parent}'}):
            self.assertFalse(ns['find_cherokee_admin']())
            self.assertFalse(ns['figure_cherokee_admin_envs']())
            self.assertEqual(ns['cherokee_admin_path'], str(binary))
            self.assertEqual(ns['cherokee_admin_envs'][variable], f'{library.parent}:{root}/lib')
            local = launcher.parent / 'cherokee-admin'
            local.touch()
            local_lib = launcher.parent / '.libs'
            local_lib.mkdir()
            (local_lib / library.name).touch()
            makefile = launcher.parent / 'Makefile'
            makefile.touch()
            self.assertFalse(ns['find_cherokee_admin']())
            self.assertFalse(ns['figure_cherokee_admin_envs']())
            self.assertEqual(ns['cherokee_admin_path'], str(local))
            self.assertEqual(ns['cherokee_admin_envs'][variable].split(':')[0], str(local_lib))
            makefile.unlink()
            binary.unlink()
            library.unlink()
            self.assertFalse(ns['find_cherokee_admin']())
            self.assertFalse(ns['figure_cherokee_admin_envs']())
            self.assertEqual(ns['cherokee_admin_path'], str(root / 'sbin' / binary.name))
            self.assertEqual(ns['cherokee_admin_envs'][variable].split(':')[0], str(root / 'lib'))

    def test_generated_scripts_shebang(self):
        generated = Path(configured.__file__).resolve().parent
        makefile = (generated / 'Makefile').read_text(encoding='utf-8')
        match = re.search(r'^PYTHON = (.+)$', makefile, re.M)
        self.assertIsNotNone(match)
        python = match.group(1).strip()
        for name in ('server.py', 'upgrade_config.py', 'CTK/CTK-run'):
            with self.subTest(script=name):
                first = (generated / name).read_text(encoding='utf-8').splitlines()[0]
                self.assertEqual(first, f'#!{python}')
        import server
        self.assertEqual(Path(server.__file__).resolve().parent, generated)

    def test_missing_source_command(self):
        self.request('/advanced')
        original = b'server!timeout = 15\n'
        self.path.write_bytes(original)
        CTK.cfg.load()
        CTK.cfg['source!3!type'] = 'interpreter'
        for command in (None, '   '):
            for chroot in (None, self.temp):
                with self.subTest(command=command, chroot=chroot):
                    CTK.cfg['source!3!interpreter'] = command
                    CTK.cfg['source!3!chroot'] = chroot
                    headers, page = self.request('/save')
                    self.assertEqual(headers['Status'], '200')
                    self.assertIn(b'Source without Interpreter', page)
                    self.assertIn(b'/source/3', page)
                    self.assertEqual(self.path.read_bytes(), original)
                    self.assertTrue(CTK.cfg.has_changed())

    def test_alfresco_wizard(self):
        import Cherokee
        import SavingChecks
        self.request('/advanced')
        for directory, gzip_available in ((False, False), (True, True)):
            with self.subTest(directory=directory, gzip=gzip_available):
                CTK.cfg['vserver!10!nick'] = 'default'
                CTK.cfg['vserver!10!document_root'] = self.temp
                settings = {'new_src_host': '127.0.0.1', 'new_src_port': '8080'}
                if directory:
                    _, page = self.request('/wizard/vserver/10/alfresco/3')
                    self.assertIn(b'tmp!wizard!alfresco!vsrv_num', page)
                    settings.update(vsrv_num='10', new_webdir='/alfresco')
                else:
                    # An earlier rule wizard was cancelled before it finished.
                    CTK.cfg['tmp!wizard!alfresco!vsrv_num'] = '10'
                    settings['new_host'] = 'alfresco.example'
                data = {f'tmp!wizard!alfresco!{k}': v for k, v in settings.items()}
                data['final'] = '1'
                with patch.object(Cherokee.support, 'has_plugin', return_value=gzip_available):
                    headers, body = self.request('/wizard/vserver/alfresco/apply',
                                                 urlencode(data).encode())
                self.assertEqual(headers['Status'], '200')
                self.assertEqual(json.loads(body)['ret'], 'ok')
                self.assertEqual(SavingChecks.check_config(), [])
                with patch.object(Cherokee.server, 'is_alive', return_value=False):
                    self.assertIn(b'successfully saved', self.request('/save')[1])
                CTK.cfg.load()
                host = '10' if directory else '20'
                rule = f'vserver!{host}!rule!10'
                self.assertEqual(CTK.cfg.get_val(rule + '!match'),
                                 'directory' if directory else 'default')
                self.assertEqual(CTK.cfg.get_val(rule + '!encoder!gzip'),
                                 '1' if gzip_available else None)
                rewrite = rule + '!handler!in_rewrite_request!1!'
                pattern = CTK.cfg.get_val(rewrite + 'regex')
                template = CTK.cfg.get_val(rewrite + 'substring')
                for path in ('/', '/doc', '/doc/1?view=full'):
                    match = re.fullmatch(pattern, path)
                    self.assertEqual(template.replace('$1', match[1]), '/share' + path)

    def test_django_wizard_interpreter(self):
        import util
        django = CTK.load_module('django', 'wizards')
        self.assertIsNotNone(django)

        python_bin, python_bin_q = django.django_python()
        self.assertTrue(Path(python_bin).name.startswith('python3'))
        self.assertEqual(python_bin_q, util.quote_command_arg(python_bin))
        self.assertEqual(util.parse_command_line(python_bin_q), [python_bin])

        django_dir = Path(self.temp) / 'django'
        django_dir.mkdir()
        manage = django_dir / 'manage.py'
        manage.write_text('', encoding='utf-8')
        CTK.cfg.file = str(self.path)
        CTK.cfg['vserver!10!nick'] = 'default'
        CTK.cfg['tmp!wizard!django!vsrv_num'] = '10'
        CTK.cfg['tmp!wizard!django!webdir'] = '/project'
        CTK.cfg['tmp!wizard!django!django_dir'] = str(django_dir)
        with patch.object(django, 'path_find_binary', return_value='/opt/py 3/python3') as finder, \
             patch.object(django, 'cfg_source_get_next', return_value=(1, 'source!1')), \
             patch.object(django, 'cfg_source_find_free_port', return_value=8123), \
             patch.object(__import__('Cherokee').support, 'has_plugin', return_value=True):
            django.Commit().Commit_Rule()
        finder.assert_called_once_with(['python3', 'python3.*', 'python'], default='python3')
        interpreter = CTK.cfg.get_val('source!1!interpreter')
        self.assertTrue(interpreter.startswith("'/opt/py 3/python3' "))
        self.assertEqual(util.parse_command_line(interpreter), [
            '/opt/py 3/python3', str(manage), 'runfcgi', 'protocol=scgi',
            'host=127.0.0.1', 'port=8123'])

    def test_streaming_settings(self):
        CTK.cfg['vserver!10!nick'] = 'default'
        form = urlencode({'tmp!wizard!streaming!vsrv_num': '10', 'final': '1'})
        _, body = self.request('/wizard/vserver/streaming/apply', form.encode())
        self.assertEqual(json.loads(body)['ret'], 'ok')
        key = 'vserver!10!rule!10!handler'
        self.assertEqual(CTK.cfg.get_val(key), 'streaming')
        html = CTK.instance_plugin('streaming', key).Render().html
        for field, default in [('rate_factor', '1.1'), ('rate_boost', '5'), ('rate_cap', '0')]:
            self.assertIn(f'name="{key}!{field}"', html)
            self.assertEqual(CTK.cfg.get_val(f'{key}!{field}'), default)

        for field, value in [('rate_factor', '1e0'), ('rate_boost', '601'),
                             ('rate_cap', '2147483648')]:
            with self.subTest(field=field):
                name = f'{key}!{field}'
                _, body = self.request('/plugin/streaming/apply', urlencode({name: value}).encode())
                reply = json.loads(body)
                self.assertEqual(reply['ret'], 'unsatisfactory')
                self.assertIn(name, reply['errors'])

        settings = {f'{key}!rate_factor': '1.5', f'{key}!rate_boost': '0',
                    f'{key}!rate_cap': '128000'}
        _, body = self.request('/plugin/streaming/apply', urlencode(settings).encode())
        self.assertEqual(json.loads(body)['ret'], 'ok')
        CTK.cfg.save()
        CTK.cfg.load()
        for name, value in settings.items():
            self.assertEqual(CTK.cfg.get_val(name), value)

    def test_optional_encoder_settings(self):
        import Cherokee
        import PageEntry
        prefix = 'vserver!10!rule!20!encoder'
        options = {'brotli': {'quality': '6', 'lgwin': '20'}, 'zstd': {'level': '4'}}
        for encoder in options:
            CTK.cfg[f'{prefix}!{encoder}'] = 'allow'
        with patch.object(Cherokee.support, 'has_plugin', side_effect=options.__contains__):
            html = PageEntry.TransformsWidget('10', '20', '/apply').Render().html
        for encoder, fields in options.items():
            settings = {f'{prefix}!{encoder}!{k}': v for k, v in fields.items()}
            for name in settings:
                self.assertIn(f'name="{name}"', html)
            _, body = self.request(f'/plugin/{encoder}/apply', urlencode(settings).encode())
            self.assertEqual(json.loads(body)['ret'], 'ok')
        CTK.cfg.save()
        CTK.cfg.load()
        for encoder, fields in options.items():
            for name, value in fields.items():
                self.assertEqual(CTK.cfg.get_val(f'{prefix}!{encoder}!{name}'), value)

    def test_wizard_module_availability(self):
        import Cherokee
        import Wizard
        # A static build has no plugin directory. Use the worker's built-in list.
        with patch.object(Cherokee, 'CHEROKEE_PLUGINDIR', str(Path(self.temp) / 'missing')):
            for enabled in (False, True):
                modules = 'gzip deflate streaming' if enabled else 'file'
                with self.subTest(enabled=enabled), patch.object(
                        Cherokee.support, '_server_info', f' Built-in: {modules}\n'):
                    CTK.cfg.load()
                    CTK.cfg['vserver!10!nick'] = 'default'
                    headers, page = self.request('/wizard/vserver/10/streaming')
                    self.assertEqual(headers['Status'], '200')
                    self.assertEqual(b'media streaming plug-in is not installed' in page, not enabled)
                    headers, page = self.request('/wizard/vserver/10/flcache/2')
                    self.assertEqual(headers['Status'], '200')
                    self.assertEqual(b'value="encoded"' in page, enabled)
                    form = urlencode({'tmp!wizard!flcache!policy': 'encoded',
                                      'tmp!wizard!flcache!vsrv_num': '10',
                                      'tmp!wizard!flcache!encoded_exts': 'css', 'final': '1'})
                    _, body = self.request('/wizard/vserver/flcache/apply', form.encode())
                    self.assertEqual(json.loads(body)['ret'], 'ok' if enabled else 'unsatisfactory')
                    self.assertEqual(CTK.cfg.get_val('vserver!10!rule!10!encoder!gzip'),
                                     'allow' if enabled else None)
                    Wizard.AddUsualStaticFiles('vserver!10!rule!20')
                    for encoder in ('gzip', 'deflate'):
                        self.assertEqual(CTK.cfg.get_val(f'vserver!10!rule!20!encoder!{encoder}'),
                                         '0' if enabled else None)


    def test_icons_wizard(self):
        dirs = ('/cherokee_icons', '/cherokee_themes')
        form = urlencode({'tmp!wizard!icons!vsrv_num': '7', 'final': '1'}).encode()
        CTK.cfg['vserver!7!nick'] = 'example'
        rules = 'vserver!7!rule'
        for existing in ((), dirs[:1], dirs[1:], dirs, ('/cherokee_icons/',),
                         ('/cherokee_icons/', '/cherokee_themes//')):
            with self.subTest(existing=existing):
                del CTK.cfg[rules]
                for i, directory in enumerate(existing, 1):
                    CTK.cfg[f'{rules}!{i}!match'] = 'directory'
                    CTK.cfg[f'{rules}!{i}!match!directory'] = directory
                    CTK.cfg[f'{rules}!{i}!document_root'] = '/custom'
                headers, page = self.request('/wizard/vserver/7/icons')
                self.assertEqual(headers['Status'], '200')
                self.assertEqual(b'vsrv_num' in page, len(existing) < 2)
                for attempt in range(2):
                    before = str(CTK.cfg)
                    _, body = self.request('/wizard/vserver/icons/apply', form)
                    self.assertEqual(json.loads(body)['ret'], 'ok')
                    self.assertIsNone(CTK.cfg['final'])
                    if attempt or len(existing) == 2:
                        self.assertEqual(str(CTK.cfg), before)
                    values = []
                    for num in CTK.cfg.keys(rules):
                        key = f'{rules}!{num}'
                        directory = CTK.cfg.get_val(key + '!match!directory')
                        values.append(directory.rstrip('/'))
                        if directory in existing:
                            self.assertEqual(CTK.cfg.get_val(key + '!document_root'), '/custom')
                    self.assertCountEqual(values, dirs)

    def test_idle_server_stop(self):
        server = CTK.Server()
        server.init_server(host='127.0.0.1', port=0, threading=True,
                           handler_class=ServerHandler)
        waiting = threading.Event()
        handle = server._scgi.handle_request

        def wait_for_client():
            waiting.set()
            handle()

        import importlib
        server_module = importlib.import_module('CTK.Server')
        with patch.object(server_module, 'get_server', return_value=server), \
             patch.object(server._scgi, 'handle_request', wait_for_client), \
             redirect_stdout(io.StringIO()):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.assertTrue(waiting.wait(2))
            CTK.stop()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(server._scgi.fileno(), -1)

    def test_collapsible_titles(self):
        titles = ('Show <details>', 'Hide & close')
        for cls in (CTK.Collapsible, CTK.CollapsibleEasy):
            for widget in (cls(titles), cls(titles=titles, collapsed=False)):
                html = widget.Render().html
                self.assertIn('Show &lt;details&gt;', html)
                self.assertIn('Hide &amp; close', html)
                self.assertEqual('▼' in html, cls is CTK.CollapsibleEasy)
                self.assertIn(f"$('#{widget.content.id}').stop(true, true).hide()",
                              widget.title_hide.Render().js)
        widget = CTK.Collapsible((CTK.RawHTML('<b>Show</b>'), 'Hide'))
        self.assertIn('<b>Show</b>', widget.Render().html)

    def test_compatibility_modules(self):
        from decimal import Decimal
        from CTK import Init, json_embedded
        self.assertIsNone(Init.Init())
        self.assertTrue(Init.builtin_any([False, True]))
        self.assertFalse(Init.builtin_all([False, True]))
        value = {'café': ['東京', '🌍', '<&>']}
        for ascii_only in (True, False):
            for obj in ('café', value):
                encoded = json_embedded.dumps(obj, ensure_ascii=ascii_only)
                self.assertEqual(encoded, json.dumps(obj, ensure_ascii=ascii_only))
        self.assertEqual(json.loads(json_embedded.dumps([b'caf\xe9', 'café'],
                                                        encoding='latin-1')), ['café'] * 2)
        self.assertEqual(json_embedded.dumps({b'y': 2, 'x': 1}, sort_keys=True),
                         '{"x": 1, "y": 2}')
        html = json_embedded.JSONEncoderForHTML().encode(value)
        self.assertNotRegex(html, '[<>&]')
        self.assertEqual(json.loads(html), value)
        self.assertEqual(json_embedded.dumps(Decimal('0.120'), use_decimal=True), '0.120')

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

    def test_popen_su_fallback(self):
        import pwd
        entry = Mock(pw_name='alice', pw_uid=1234, pw_gid=4321)
        with patch('pwd.getpwnam', return_value=entry) as getpwnam:
            self.assertEqual(popen._resolve_user('alice'), ('alice', 1234, 4321))
            getpwnam.assert_called_once_with('alice')
        with patch('pwd.getpwuid', return_value=entry) as getpwuid:
            self.assertEqual(popen._resolve_user(1234), ('alice', 1234, 4321))
            getpwuid.assert_called_once_with(1234)
        with patch('pwd.getpwnam', side_effect=KeyError):
            with self.assertRaises(ValueError):
                popen._resolve_user('missing')
        with patch('pwd.getpwuid', side_effect=KeyError):
            with self.assertRaises(ValueError):
                popen._resolve_user(1234)
        with self.assertRaises(TypeError):
            popen._resolve_user(True)

        calls = []
        def initgroups(name, gid):
            calls.append(('initgroups', name, gid))
        def setgid(gid):
            calls.append(('setgid', gid))
        def setuid(uid):
            calls.append(('setuid', uid))

        with patch.object(popen.os, 'initgroups', initgroups), \
             patch.object(popen.os, 'setgid', setgid), \
             patch.object(popen.os, 'setuid', setuid):
            popen._make_preexec('alice', 1234, 4321)()
        self.assertEqual(calls, [('initgroups', 'alice', 4321),
                                 ('setgid', 4321), ('setuid', 1234)])

        calls.clear()
        with patch.object(popen.os, 'initgroups', lambda *args: None), \
             patch.object(popen.os, 'setgid', side_effect=PermissionError('denied')), \
             patch.object(popen.os, 'setuid', setuid):
            with self.assertRaises(PermissionError):
                popen._make_preexec('alice', 1234, 4321)()
        self.assertEqual(calls, [])

        with patch.object(popen.os, 'initgroups', side_effect=PermissionError('denied')), \
             patch.object(popen.os, 'getuid', return_value=0), \
             patch.object(popen.os, 'getgid', return_value=0):
            with self.assertRaises(PermissionError):
                popen._make_preexec('alice', 1234, 4321)()

        calls.clear()
        with patch.object(popen.os, 'initgroups', side_effect=PermissionError('denied')), \
             patch.object(popen.os, 'getuid', return_value=1234), \
             patch.object(popen.os, 'getgid', return_value=4321), \
             patch.object(popen.os, 'setgid', setgid), \
             patch.object(popen.os, 'setuid', setuid):
            popen._make_preexec('alice', 1234, 4321)()
        self.assertEqual(calls, [('setgid', 4321), ('setuid', 1234)])

        uid = os.getuid()
        try:
            pwd.getpwuid(uid)
        except KeyError:
            self.skipTest('current user id has no passwd entry')
        with patch.object(popen.sys, 'version_info', (3, 8, 20)):
            result = popen.popen_sync(
                [sys.executable, '-c', 'import os; print(os.getuid())'], su=uid)
        self.assertEqual(result['retcode'], 0)
        self.assertEqual(result['stdout'].strip(), str(uid))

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

    def test_unversioned_encoder_upgrade(self):
        prefix = 'vserver!1!rule!10!encoder!'
        settings = {'brotli': 'allow', 'brotli!quality': '6', 'zstd': 'forbid',
                    'deflate': 'deny', 'gzip': '1'}
        cfg = CTK.cfg
        cfg['vserver!1!rule!10!match'] = 'default'
        for key, value in settings.items():
            cfg[prefix + key] = value
        cfg['vserver!1!rule!20!encoder!gzip'] = '0'
        self.assertTrue(config_version.config_version_update_cfg(cfg))
        cfg.save()
        cfg.load()
        for key, value in ({**settings, 'gzip': 'allow'}).items():
            self.assertEqual(cfg.get_val(prefix + key), value, key)
        self.assertIsNone(cfg.get_val('vserver!1!rule!20!encoder!gzip'))
        self.assertFalse(config_version.config_version_update_cfg(cfg))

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

    def test_upgrade_config_cli(self):
        script = Path(configured.__file__).resolve().parent / 'upgrade_config.py'
        self.assertTrue(script.is_file())
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            filter(None, (str(ADMIN / 'CTK'), str(ADMIN), env.get('PYTHONPATH'))))

        def run(*args):
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, timeout=30,
                                  env=env)

        result = run()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Usage:', result.stderr)
        missing = str(Path(self.temp) / 'missing.conf')
        result = run(missing)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not found', result.stderr)

        bad = Path(self.temp) / 'bad.conf'
        bad.write_bytes(b'\xff\xfe')
        result = run(str(bad))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('UTF-8', result.stderr)

        bad.write_text('not a valid line\n', encoding='utf-8')
        result = run(str(bad))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('syntax', result.stderr)

        bad.write_text('config!version = abc\n', encoding='utf-8')
        result = run(str(bad))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid configuration version', result.stderr)

        original = b'config!version = 001000007\nvserver!1!rule!10!encoder!gzip = 1\n'
        self.path.write_bytes(original)
        result = run(str(self.path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Upgraded', result.stdout)
        self.assertEqual(Path(str(self.path) + '.backup').read_bytes(), original)
        upgraded = self.path.read_bytes()
        self.assertIn(b'gzip = allow', upgraded)
        result = run(str(self.path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Not upgraded', result.stdout)
        self.assertEqual(self.path.read_bytes(), upgraded)

        old_version = b'config!version = 001000007\nvserver!1!rule!10!encoder!gzip = 1\n'
        self.path.write_bytes(old_version)
        out = io.StringIO()
        with patch.object(CTK.Config, 'save', side_effect=OSError('disk full')), \
             patch.object(sys, 'argv', [str(script), str(self.path)]), redirect_stdout(out):
            with self.assertRaises(SystemExit) as caught:
                runpy.run_path(str(script), run_name='__main__')
        self.assertIn('Could not save', str(caught.exception))
        self.assertIn('disk full', str(caught.exception))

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
