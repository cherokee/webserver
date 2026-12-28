# -*- coding: utf-8 -*-
"""Helpers for the streaming handler QA tests.

The media fixtures are generated with the local ffmpeg CLI so that the
tests do not carry binary blobs.  When ffmpeg (or one of the encoders the
fixtures need) is missing the tests skip cleanly.
"""

import json
import os
import shutil
import subprocess

_SRC_VIDEO = ['-f', 'lavfi', '-i',
              'testsrc=size=160x120:rate=10:duration=2']
_SRC_AUDIO = ['-f', 'lavfi', '-i',
              'sine=frequency=440:duration=2']
_PACE_VIDEO = ['-f', 'lavfi', '-i',
               'testsrc=size=160x120:rate=10:duration=8']
_PACE_AUDIO = ['-f', 'lavfi', '-i',
               'sine=frequency=440:duration=8']

_H264_AAC = ['-c:v', 'libx264', '-preset', 'ultrafast',
             '-pix_fmt', 'yuv420p', '-g', '10',
             '-c:a', 'aac', '-b:a', '64k', '-shortest']

MEDIA_FIXTURES = {
    'test.mp4':        _SRC_VIDEO + _SRC_AUDIO + _H264_AAC,
    'test-fast.mp4':   _SRC_VIDEO + _SRC_AUDIO + _H264_AAC +
                       ['-movflags', '+faststart'],
    'test-frag.mp4':   _SRC_VIDEO + _SRC_AUDIO + _H264_AAC +
                       ['-movflags', 'frag_keyframe+empty_moov'],
    'test.mkv':        _SRC_VIDEO + _SRC_AUDIO + _H264_AAC,
    'test.webm':       _SRC_VIDEO + _SRC_AUDIO +
                       ['-c:v', 'libvpx-vp9', '-b:v', '100k',
                        '-c:a', 'libopus', '-b:a', '48k', '-shortest'],
    'test.mp3':        _SRC_AUDIO + ['-vn', '-c:a', 'libmp3lame', '-b:a', '64k'],
    'test.opus.ogg':   _SRC_AUDIO + ['-vn', '-c:a', 'libopus', '-b:a', '48k'],
    'test.flac':       _SRC_AUDIO + ['-vn', '-c:a', 'flac'],
    'test.wav':        _SRC_AUDIO + ['-vn', '-c:a', 'pcm_s16le'],
    'test.aac':        _SRC_AUDIO + ['-vn', '-c:a', 'aac', '-b:a', '64k',
                                     '-f', 'adts'],
    'test.m4a':        _SRC_AUDIO + ['-vn', '-c:a', 'aac', '-b:a', '64k'],
    'test-pace.mp4':   _PACE_VIDEO + _PACE_AUDIO +
                       ['-c:v', 'libx264', '-preset', 'ultrafast',
                        '-pix_fmt', 'yuv420p', '-g', '20',
                        '-b:v', '500k', '-maxrate', '500k', '-bufsize', '1000k',
                        '-c:a', 'aac', '-b:a', '64k', '-shortest'],
}

NON_MEDIA_FIXTURES = {
    'notmedia.mp4': b'not a media file\n',
    'playlist.m3u8': b'#EXTM3U\n#EXTINF:1,\ntest.mp4\n',
}

REQUIRED_ENCODERS = (
    'libx264', 'aac', 'libvpx-vp9', 'libopus',
    'libmp3lame', 'flac', 'pcm_s16le',
)

_availability = None


def _encoders(ffmpeg):
    proc = subprocess.run([ffmpeg, '-hide_banner', '-encoders'],
                          stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,
                          universal_newlines=True)
    if proc.returncode != 0:
        return None
    names = set()
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6 and parts[0][0] in 'VAS':
            names.add(parts[1])
    return names


def plugin_available(mods_dir):
    """Whether the streaming handler was built (dynamic or static)."""
    if not mods_dir:
        return False
    candidates = (
        'libplugin_streaming.so',
        'libcherokee_server_la-handler_streaming.o',
    )
    return any (os.path.exists (os.path.join (mods_dir, name))
                for name in candidates)


def available():
    """Whether the ffmpeg CLI, ffprobe and the needed encoders exist."""
    global _availability
    if _availability is not None:
        return _availability

    ffmpeg = shutil.which('ffmpeg')
    ffprobe = shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        _availability = False
        return _availability

    encoders = _encoders(ffmpeg)
    _availability = bool(encoders) and all (e in encoders
                                            for e in REQUIRED_ENCODERS)
    return _availability


def prepare_fixtures(test, www, dirname, names):
    """Write (or generate) the named fixtures under www/dirname."""
    ffmpeg = shutil.which('ffmpeg')
    dirpath = os.path.join(www, dirname)
    os.makedirs(dirpath, exist_ok=True)

    paths = {}
    for name in names:
        path = os.path.join(dirpath, name)

        if name in NON_MEDIA_FIXTURES:
            with open(path, 'wb') as f:
                f.write(NON_MEDIA_FIXTURES[name])
            os.chmod(path, 0o444)
        elif name in MEDIA_FIXTURES:
            if not (os.path.isfile(path) and os.path.getsize(path) > 0):
                cmd = [ffmpeg, '-v', 'error', '-y'] + MEDIA_FIXTURES[name] + [path]
                proc = subprocess.run(cmd,
                                      stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE,
                                      universal_newlines=True)
                if proc.returncode != 0:
                    raise Exception("ffmpeg failed for %s: %s" %
                                    (name, proc.stderr.strip()))
            os.chmod(path, 0o444)
        else:
            raise Exception("unknown media fixture: %s" % name)

        paths[name] = path

    return paths


def probe_format(ffprobe, path):
    """Return (duration_us, bit_rate) from ffprobe's format section."""
    proc = subprocess.run([ffprobe, '-v', 'error',
                           '-show_entries', 'format=duration,bit_rate',
                           '-of', 'json', path],
                          stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,
                          universal_newlines=True)
    if proc.returncode != 0:
        raise AssertionError("ffprobe failed on %s: %s" %
                             (path, proc.stderr.strip()))
    fmt = json.loads(proc.stdout).get('format', {})
    duration = fmt.get('duration')
    bit_rate = fmt.get('bit_rate')
    try:
        duration_us = int(round(float(duration) * 1000000.0))
    except (TypeError, ValueError):
        duration_us = -1
    try:
        bit_rate = int(bit_rate)
    except (TypeError, ValueError):
        bit_rate = 0
    return duration_us, bit_rate


def expected_rates(ffprobe, path, factor=1.1, boost=5.0, rate_cap=0):
    """Mirror the handler's pacing calculation from ffprobe metadata.

    Returns a dict with size, avg_bps, pace (bytes/s), capacity (bytes)
    and bucket_max (bytes), using the same clamps as the C code.
    """
    size = os.path.getsize(path)
    duration_us, bit_rate = probe_format(ffprobe, path)

    avg_bps = 0.0
    if bit_rate > 0:
        avg_bps = float(bit_rate)
    if duration_us > 0 and size > 0:
        computed = float(size) * 8.0 * 1000000.0 / float(duration_us)
        if computed > avg_bps:
            avg_bps = computed

    pace = avg_bps / 8.0 * factor
    if pace < 1.0:
        pace = 1.0
    if pace > float(1024 ** 3):
        pace = float(1024 ** 3)
    if rate_cap > 0:
        cap_bytes = max(1, int(rate_cap) // 8)
        if pace > cap_bytes:
            pace = float(cap_bytes)
    pace = max(1, int(pace))

    capacity = boost * float(pace)
    if capacity < 0.0:
        capacity = 0.0
    if capacity > float(2 * 1024 ** 3):
        capacity = float(2 * 1024 ** 3)
    capacity = int(capacity)

    if capacity > 0:
        bucket_max = capacity
    else:
        bucket_max = max(1, pace // 20)
        if bucket_max > 16 * 1024 * 1024:
            bucket_max = 16 * 1024 * 1024

    return {'size': size, 'avg_bps': avg_bps, 'pace': pace,
            'capacity': capacity, 'bucket_max': bucket_max}


def check_offset_time(ffprobe, path, offset, target, tolerance=0.25):
    """Assert that `offset` does not land after the `target` media time.

    Uses the packet positions reported by ffprobe: the timestamp of the
    packet at `offset` (or the closest one before it) must not exceed the
    requested time by more than the tolerance.
    """
    proc = subprocess.run([ffprobe, '-v', 'error',
                           '-show_entries', 'packet=stream_index,pts_time,pos,flags',
                           '-of', 'csv=p=0', path],
                          stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,
                          universal_newlines=True)
    if proc.returncode != 0:
        raise AssertionError("ffprobe failed on %s: %s" %
                             (path, proc.stderr.strip()))

    packets = []
    for line in proc.stdout.splitlines():
        parts = line.split(',')
        if len(parts) < 4:
            continue
        try:
            pts = float(parts[1])
            pos = int(parts[2])
        except ValueError:
            continue
        packets.append((pos, pts))

    if not packets:
        raise AssertionError("ffprobe found no packets in %s" % path)

    at_offset = [pts for pos, pts in packets if pos == offset]
    if at_offset:
        ts = min(at_offset)
    else:
        before = [(pos, pts) for pos, pts in packets if pos < offset]
        if not before:
            raise AssertionError("offset %d precedes all packets in %s" %
                                 (offset, path))
        best_pos = max(pos for pos, _ in before)
        ts = min(pts for pos, pts in before if pos == best_pos)

    if ts > target + tolerance:
        raise AssertionError("offset %d in %s maps to %.3fs, after target %.3fs" %
                             (offset, path, ts, target))
    return ts


class Connection:
    """Minimal HTTP/1.1 client over a single (optionally keep-alive) socket."""

    def __init__(self, test, host, port):
        self.sock = test.OpenSocket(host, port, timeout=10)
        self.buf = b''
        self.eof = False

    def _recv(self):
        if self.eof:
            return False
        try:
            data = self.sock.recv(65536)
        except Exception:
            data = b''
        if not data:
            self.eof = True
            return False
        self.buf += data
        return True

    def request(self, method, path, headers=None, close=False):
        head = ['%s %s HTTP/1.1' % (method, path), 'Host: localhost']
        hdrs = {'Connection': 'close' if close else 'keep-alive'}
        if headers:
            hdrs.update(headers)
        head += ['%s: %s' % (k, v) for k, v in hdrs.items()]
        request = ('\r\n'.join(head) + '\r\n\r\n').encode('latin1')
        self.sock.sendall(request)

    def response(self, method='GET'):
        while b'\r\n\r\n' not in self.buf:
            if not self._recv():
                break
        if b'\r\n\r\n' not in self.buf:
            raise AssertionError("no response header: %r" % self.buf[:200])

        head, rest = self.buf.split(b'\r\n\r\n', 1)
        self.buf = rest
        lines = head.decode('latin1').split('\r\n')
        parts = lines[0].split(' ', 2)
        if len(parts) < 2:
            raise AssertionError("invalid response line: %r" % lines[0])
        status = int(parts[1])
        headers = {}
        for line in lines[1:]:
            if ':' in line:
                key, val = line.split(':', 1)
                headers[key.strip().lower()] = val.strip()

        if method == 'HEAD' or status in (204, 304) or 100 <= status < 200:
            body = b''
        elif 'content-length' in headers:
            length = int(headers['content-length'])
            while len(self.buf) < length:
                if not self._recv():
                    break
            if len(self.buf) < length:
                raise AssertionError("truncated body: %d of %d bytes" %
                                     (len(self.buf), length))
            body, self.buf = self.buf[:length], self.buf[length:]
        else:
            while self._recv():
                pass
            body, self.buf = self.buf, b''

        return status, headers, body

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def request(test, host, port, method, path, headers=None, close=True):
    conn = Connection(test, host, port)
    try:
        conn.request(method, path, headers, close=close)
        return conn.response(method)
    finally:
        conn.close()
