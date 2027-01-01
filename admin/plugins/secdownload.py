# -*- coding: utf-8 -*-
#
# Cherokee-admin
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2001-2026 Alvaro Lopez Ortega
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

import re

import CTK
import Handler
from CTK.i18n import _, N_
import validations
from CTK.Plugin import instance_plugin

URL_APPLY = '/plugin/secdownload/apply'
HELPS     = [('modules_handlers_secdownload', N_("Hidden Download"))]

NOTE_SECRET          = N_("Shared secret between the server and the script that generates the URLs.")
NOTE_SECRET_PREVIOUS = N_("Optional previous secret kept during rotation. Remove it once old URLs have expired.")
NOTE_MAX_LIFETIME    = N_("Maximum number of seconds a signed URL may stay valid in the future. 0 disables the limit.")


def JS_generate (input_id):
    return ("(function(){"
            "if(!window.crypto||!window.crypto.getRandomValues){return;}"
            "var a=new Uint8Array(32);window.crypto.getRandomValues(a);"
            "var s='';for(var i=0;i<a.length;i++){s+=('0'+a[i].toString(16)).slice(-2);}"
            "var el=document.getElementById('%s');if(!el){return;}"
            "$(el).val(s).trigger($.Event('keypress',{keyCode:13,which:13}));"
            "})();" % input_id)


def validate_max_lifetime (value):
    try:
        val = int(str(value))
    except:
        raise ValueError(_('Malformed number'))

    if val < 0 or val > 2147483647:
        raise ValueError(_('Value must be between 0 and 2147483647'))

    return str(val)


class Plugin_secdownload (Handler.PluginHandler):
    def __init__ (self, key, **kwargs):
        Handler.PluginHandler.__init__ (self, key, **kwargs)
        Handler.PluginHandler.AddCommon (self)

        secret_id = 'secdownload-secret-' + re.sub(r'[^A-Za-z0-9_-]', '-', key)
        secret    = CTK.TextCfgPassword (f'{key}!secret', False, {'id': secret_id})
        generate  = CTK.RawHTML ('<button type="button" class="button" onclick="%s">%s</button>'
                                 %(JS_generate (secret_id), _('Generate')))
        secret_box = CTK.Container()
        secret_box += secret
        secret_box += generate

        table = CTK.PropsTable()
        table.Add (_('Secret'),          secret_box,
                   _(NOTE_SECRET))
        table.Add (_('Previous Secret'), CTK.TextCfgPassword(f'{key}!secret_previous', True),
                   _(NOTE_SECRET_PREVIOUS))
        table.Add (_('Max Lifetime'),    CTK.TextCfg(f'{key}!max_lifetime', True),
                   _(NOTE_MAX_LIFETIME))

        submit = CTK.Submitter (URL_APPLY)
        submit += table

        # Streaming
        self += CTK.RawHTML (f"<h2>{_('Covering Parameters')}</h2>")
        self += CTK.Indenter (submit)

        # File
        self += instance_plugin('file', key, show_document_root=False)

        # Publish. An empty secret_previous post removes the optional key
        # through CTK.Config.__setitem__, so it is not validated.
        VALS = [(f"{key}!secret",       validations.is_not_empty),
                (f"{key}!max_lifetime", validate_max_lifetime)]

        CTK.publish (f'^{URL_APPLY}', CTK.cfg_apply_post, validation=VALS, method="POST")
