# -*- coding: utf-8 -*-
#
# Cherokee-admin's Icons' wizard
#
# Authors:
#      Taher Shihadeh <taher@unixwars.com>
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

#
# Tested:
# 2010/04/13: Cherokee 0.99.41
#

import re
import CTK
import Wizard
from CTK.i18n import _, N_
from util import *
from configured import *

NOTE_WELCOME_H1 = N_("Welcome to the Icons Wizard")
NOTE_WELCOME_P1 = N_("This wizard adds the /cherokee_icons and /cherokee_themes directories so Cherokee can use icons when listing directories.")
NOTE_WELCOME_ERR= N_("The /cherokee_icons and /cherokee_themes directories are already configured. There is nothing left to do.")

PREFIX    = 'tmp!wizard!icons'
URL_APPLY = r'/wizard/vserver/icons/apply'

CONFIG_ICONS = """
%(rule_pre_2)s!match = directory
%(rule_pre_2)s!match!directory = /cherokee_icons
%(rule_pre_2)s!handler = file
%(rule_pre_2)s!handler!iocache = 1
%(rule_pre_2)s!document_root = %(droot_icons)s
%(rule_pre_2)s!expiration = time
%(rule_pre_2)s!expiration!time = 1h
"""

CONFIG_THEMES = """
%(rule_pre_1)s!match = directory
%(rule_pre_1)s!match!directory = /cherokee_themes
%(rule_pre_1)s!handler = file
%(rule_pre_1)s!handler!iocache = 1
%(rule_pre_1)s!document_root = %(droot_themes)s
%(rule_pre_1)s!expiration = time
%(rule_pre_1)s!expiration!time = 1h
"""

def configured_dirs(vsrv_num):
    rules = f'vserver!{vsrv_num}!rule'
    return {(CTK.cfg.get_val(f'{rules}!{r}!match!directory') or '').rstrip('/')
            for r in CTK.cfg.keys(rules)
            if CTK.cfg.get_val(f'{rules}!{r}!match') == 'directory'}


class Commit:
    def __call__ (self):
        # The rules may have changed since the welcome page was shown.
        vsrv_num = CTK.post[f'{PREFIX}!vsrv_num']
        if vsrv_num not in CTK.cfg.keys('vserver'):
            return {'ret': 'unsatisfactory'}

        dirs = configured_dirs(vsrv_num)
        config_src = ''
        if '/cherokee_icons' not in dirs:
            config_src += CONFIG_ICONS
        if '/cherokee_themes' not in dirs:
            config_src += CONFIG_THEMES
        if not config_src:
            return CTK.cfg_reply_ajax_ok()

        vsrv_pre = f'vserver!{vsrv_num}'
        rule_n, rule_pre_1 = cfg_vsrv_rule_get_next(vsrv_pre)
        rule_pre_2 = f'{vsrv_pre}!rule!{rule_n + 1}'
        droot_icons = CHEROKEE_ICONSDIR
        droot_themes = CHEROKEE_THEMEDIR
        CTK.cfg.apply_chunk(config_src % locals())
        for directory, rule in (('/cherokee_icons', rule_pre_2), ('/cherokee_themes', rule_pre_1)):
            if directory not in dirs:
                Wizard.SetEncoder (rule, 'gzip', '0')
                Wizard.SetEncoder (rule, 'deflate', '0')
        CTK.cfg.normalize(f'{vsrv_pre}!rule')
        return CTK.cfg_reply_ajax_ok()


class Welcome:
    def __call__ (self):
        cont = CTK.Container()
        cont += CTK.RawHTML (f'<h2>{_(NOTE_WELCOME_H1)}</h2>')
        cont += Wizard.Icon ('icons', {'class': 'wizard-descr'})
        box = CTK.Box ({'class': 'wizard-welcome'})
        box += CTK.RawHTML (f'<p>{_(NOTE_WELCOME_P1)}</p>')
        cont += box

        vsrv_num = re.match(r'^/wizard/vserver/(\d+)/', CTK.request.path).group(1)
        if not {'/cherokee_icons', '/cherokee_themes'} <= configured_dirs(vsrv_num):
            submit = CTK.Submitter (URL_APPLY)
            submit += CTK.Hidden(f'{PREFIX}!vsrv_num', vsrv_num)
            submit += CTK.Hidden('final', '1')
            cont += submit
            cont += CTK.DruidButtonsPanel_Create()
        else:
            cont += CTK.RawHTML (f'<p>{_(NOTE_WELCOME_ERR)}</p>')
            cont += CTK.DruidButtonsPanel_Cancel()

        return cont.Render().toStr()


# Rule
CTK.publish ('^/wizard/vserver/(\\d+)/icons$',  Welcome)
CTK.publish (rf'^{URL_APPLY}', Commit, method="POST")
