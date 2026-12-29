# CTK: Cherokee Toolkit
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2009-2026 Alvaro Lopez Ortega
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
import tempfile
from .multipart import read_upload
from .HTTP import HTTP_Error

from .Server import publish, get_scgi
from .Widget import Widget
from .PageCleaner import Uniq_Block


HEADERS = [
    '<script type="text/javascript" src="/CTK/js/jquery.uploadProgress.js"></script>'
]

CSS = """
<style type="text/css">
.bar {
  width: 300px;
}

#progress {
  background: #eee;
  border: 1px solid #222;
  margin-top: 20px;
}

#progressbar {
  width: 0px;
  height: 24px;
  background: #333;
}
</style>
"""

HTML = """
 <form id="%(id)s_form" enctype="multipart/form-data" action="%(upload_url)s" method="post">
   <input name="file" type="file"/>
   <input type="submit" value="Upload"/>
 </form>

 <div id="uploading_%(id)s">
    <div id="progress" class="bar">
       <div id="progressbar">&nbsp;</div>
    </div>
 </div>
 <div id="%(id)s_percents"></div>
"""

JS = """
$('#%(id)s_form').uploadProgress({
	/* scripts locations for safari */
	jqueryPath:         "/CTK/js/jquery-1.3.2.min.js",
	uploadProgressPath: "/CTK/js/jquery.uploadProgress.js",
        progressBar:        "#uploading_%(id)s #progressbar",
        progressUrl:        "/upload_report/",
	interval:           2000,
	uploading:          function(upload) {$('#%(id)s_percents').html(upload.percents+'&#37;');},
        start:              function(upload) {$('#%(id)s_form').hide('slow');},
        complete:           function(upload) {$('%(id)s_form').trigger ({'type':'upload_finished'});}
});
"""

class UploadRequest:
    def __call__ (self, handler, target_dir, params, direct):
        scgi = get_scgi()
        stream = tempfile.NamedTemporaryFile(prefix='CTK_upload_', dir=target_dir,
                                             delete=False)
        keep = False
        try:
            with stream:
                try:
                    filename = read_upload(scgi.rfile, scgi.env, stream)
                except (ValueError, EOFError):
                    return HTTP_Error(400, 'Invalid upload')
            target = stream.name
            if direct:
                os.replace(stream.name, os.path.join(target_dir, filename))
                target = filename
            keep = True
        finally:
            if not keep:
                os.unlink(stream.name)
        return handler(filename, target_dir, target, params)


# Uploader CTK widget
#
class Uploader (Widget):
    def __init__ (self, props=None, params=None, direct=True):
        Widget.__init__ (self)
        self._url_local = f'/uploader_widget_{int(self.uniq_id)}'

        if props:
            self.props = props
        else:
            self.props = {}

        self.id = f'uplodaer{int(self.uniq_id)}'
        handler    = self.props.get('handler')
        target_dir = self.props.get('target_dir')

        # Register the uploader path
        publish (self._url_local, UploadRequest,
                 handler=handler, target_dir=target_dir, params=params, direct=direct)

    def Render (self):
        props = {'id':         self.id,
                 'upload_url': self._url_local}

        raw_html  = Uniq_Block(CSS)
        raw_html += HTML

        render = Widget.Render (self)
        render.html    += raw_html %(props)
        render.js      += JS       %(props)
        render.headers += HEADERS

        return render
