# CTK: Cherokee Toolkit

from __future__ import annotations
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2010-2026 Alvaro Lopez Ortega
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of version 2 of the GNU General Public
# License as published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA
# 02110-1301, USA.
#

import os
import time
from http.client import HTTPException
import urllib.request
import tempfile
import threading

from . import JS
from .Box import Box
from .ProgressBar import ProgressBar
from .Server import publish, request

JS_UPDATING = """
function update_progress_%(id)s() {
  /* Retrieve status
   */
  info = {};
  $.ajax ({type: 'GET', url: "%(url)s/info", async: false, dataType: "json",
           success: function (data) {
               for (i in data) {
                 info[i] = data[i];
               }

               if (info.status == 'init') {
                 $('#%(progressbar_id)s').progressbar ('option', 'value', 0);
               } else if ((info.status == 'downloading') ||
                          (info.status == 'finished')) {
                 $('#%(progressbar_id)s').progressbar ('option', 'value', info.percent);
               }
           }
          });

  /* Next step
   */
  if ((info.status == 'init') ||
      (info.status == 'downloading'))
  {
        $('#%(progressbar_id)s').trigger ( $.extend({'type':'update'}, info));
        window.setTimeout (update_progress_%(id)s, 1000);

  } else if (info.status == 'stopped') {
        $('#%(progressbar_id)s').trigger ({'type':'stopped'});

  } else if (info.status == 'finished') {
        $('#%(progressbar_id)s').trigger ({'type':'finished'});

  } else if (info.status == 'error') {
        $('#%(progressbar_id)s').trigger ({'type':'error'});
  }
}
"""

LAUNCH_DOWNLOAD_JS = """
$.ajax ({type: 'GET', url: "%(url)s/start", async: false,
   success: function (data) {
      window.setTimeout (update_progress_%(id)s, 1000);
   }
});
"""

STOP_DOWNLOAD_JS = """
$.ajax ({type: 'GET', url: "%(url)s/stop", async: false});
"""


# Current downloads
downloads = {}

class DownloadEntry (threading.Thread):
    def __init__ (self, url):
        threading.Thread.__init__ (self)

        self.url         = url
        self.size        = 0
        self.percent     = 0
        self.downloaded  = 0
        self.status      = 'init'
        self.wanna_exit  = False
        self.error       = None
        self.target_path = None

    def stop (self):
        if self.status in ('init', 'downloading'):
            self.wanna_exit = True
            self.status = 'stopped'

    def run (self):
        path = None
        try:
            if self.wanna_exit:
                return
            self.status = 'downloading'
            self.time_start = time.time()
            with urllib.request.urlopen(self.url) as response:
                length = response.headers.get('Content-Length')
                if length is not None and not (length.isascii() and length.isdecimal()):
                    raise ValueError('Invalid download length')
                self.size = int(length) if length is not None else -1
                with tempfile.NamedTemporaryFile(delete=False) as stream:
                    path = stream.name
                    while not self.wanna_exit:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        stream.write(chunk)
                        self.downloaded += len(chunk)
                        self.percent = (min(99, self.downloaded * 100 // self.size)
                                        if self.size > 0 else 50)
            if self.wanna_exit:
                return
            if self.size >= 0 and self.downloaded != self.size:
                raise ValueError(f'Expected {self.size} bytes, got {self.downloaded}')
            self.target_path = path
            self.percent = 100
            self.status = 'finished'
        except (OSError, ValueError, HTTPException) as exc:
            self.error = str(exc)
        finally:
            if self.status != 'finished':
                self.status = 'stopped' if self.wanna_exit else 'error'
                if path is not None:
                    os.unlink(path)


def DownloadEntry_Factory (url, *args, **kwargs):
    global downloads

    if not url in downloads:
        tmp = DownloadEntry (url, *args, **kwargs)
        downloads[url] = tmp
    return downloads[url]

def DownloadEntry_Exists (url):
    global downloads
    return url in downloads

class DownloadReport:
    lock = threading.RLock()

    def __call__ (self, url):
       if request.path.endswith('/info'):
           d = downloads[url]
           return (f'{{"status": "{d.status}", "percent": {d.percent}, '
                   f'"size": {d.size}, "downloaded": {d.downloaded}}}')

       elif request.path.endswith('/stop'):
           d = downloads[url]
           d.stop()
           return 'ok'

       elif request.path.endswith('/start'):
           self.lock.acquire()

           # Current Downloads
           d = downloads[url]
           if d.status == 'init':
               try:
                   d.start()
               except:
                   self.lock.release()
                   raise

           self.lock.release()
           return 'ok'


class Downloader (Box):
    url: str
    _url_local: str

    def __init__ (self: Downloader, name, url, props={}):
        Box.__init__ (self)
        self.url  = url
        self.name = name
        self.id   = f"downloader_{name}"

        # Other GUI components
        self.progressbar = ProgressBar()
        self += self.progressbar

        # Register the uploader path
        self._url_local = f"/downloader_{name}_report"
        publish (self._url_local, DownloadReport, url=url)

        download = DownloadEntry_Factory (self.url)

    def Render (self: Downloader):
        render = Box.Render(self)

        props = {'id':             self.id,
                 'url':            self._url_local,
                 'progressbar_id': self.progressbar.id}

        render.js += JS_UPDATING %(props)
        return render

    def JS_to_start (self):
        props = {'id':  self.id,
                 'url': self._url_local}

        return LAUNCH_DOWNLOAD_JS %(props)

    def JS_to_stop (self):
        props = {'id':  self.id,
                 'url': self._url_local}

        return STOP_DOWNLOAD_JS %(props)
