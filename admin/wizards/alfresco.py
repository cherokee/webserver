# -*- coding: utf-8 -*-
#
# Cherokee-admin's Alfresco Community Edition Wizard
#
# Authors:
#      Taher Shihadeh <taher@unixwars.com>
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
# 2009/10/xx: Alfresco Community Edition / Cherokee 0.99.25
# 2010/04/15: Alfresco Community Edition / Cherokee 0.99.41
#

import re
import CTK
import Wizard
from CTK.i18n import _, N_
import validations
from util import *

NOTE_WELCOME_H1 = N_("Welcome to the Alfresco Wizard")
NOTE_WELCOME_P1 = N_('<a target="_blank" href="http://www.alfresco.com/">Alfresco Portal</a> is an enterprise web platform for building business solutions that deliver immediate results and long-term value.')
NOTE_WELCOME_P2 = N_('Get the benefits of packaged applications and an enterprise application framework in a single solution.')

NOTE_COMMON_H1  = N_("Alfresco Project")
NOTE_COMMON_SRC = N_('Hostname or IP of the server running Alfresco. You can add more later to have the load balanced.')
NOTE_COMMON_PRT = N_('Port running the service in said host. (Example: 8080)')

NOTE_HOST       = N_("Host name of the virtual server that is about to be created.")
NOTE_HOST_H1    = N_("New Virtual Server Details")

NOTE_WEBDIR     = N_("Public web directory to access the project.")
NOTE_WEBDIR_H1  = N_("Public Web Directory")

PREFIX          = 'tmp!wizard!alfresco'
URL_APPLY       = r'/wizard/vserver/alfresco/apply'

SOURCE = """
source!%(src_num)d!env_inherited = 0
source!%(src_num)d!type = host
source!%(src_num)d!nick = Alfresco %(src_num)d
source!%(src_num)d!host = %(src_host)s:%(src_port)d
"""

CONFIG_VSERVER = SOURCE + """
%(vsrv_pre)s!nick = %(new_host)s
%(vsrv_pre)s!document_root = /dev/null

%(vsrv_pre)s!rule!1!match = default

%(vsrv_pre)s!rule!1!handler = proxy
%(vsrv_pre)s!rule!1!handler!balancer = round_robin
%(vsrv_pre)s!rule!1!handler!balancer!source!1 = %(src_num)d
%(vsrv_pre)s!rule!1!handler!in_allow_keepalive = 1
%(vsrv_pre)s!rule!1!handler!in_preserve_host = 0
%(vsrv_pre)s!rule!1!handler!in_rewrite_request!1!regex = ^/?(.*)$
%(vsrv_pre)s!rule!1!handler!in_rewrite_request!1!substring = /share/$1
"""

CONFIG_DIR = SOURCE + """
%(rule_pre)s!handler = proxy
%(rule_pre)s!handler!balancer = round_robin
%(rule_pre)s!handler!balancer!source!1 = %(src_num)d
%(rule_pre)s!handler!in_allow_keepalive = 1
%(rule_pre)s!handler!in_preserve_host = 0
%(rule_pre)s!handler!in_rewrite_request!1!regex = ^/?(.*)$
%(rule_pre)s!handler!in_rewrite_request!1!substring = /share/$1
%(rule_pre)s!match = directory
%(rule_pre)s!match!directory = %(webdir)s
"""


class Commit:
    def Commit_VServer (self):
        # Incoming info
        new_host = CTK.cfg.get_val(f'{PREFIX}!new_host')
        src_host = CTK.cfg.get_val(f'{PREFIX}!new_src_host')
        src_port = int(CTK.cfg.get_val(f'{PREFIX}!new_src_port'))

        # Create the new Virtual Server
        vsrv_pre = CTK.cfg.get_next_entry_prefix('vserver')
        CTK.cfg[f'{vsrv_pre}!nick'] = new_host
        Wizard.CloneLogsCfg_Apply (f'{PREFIX}!logs_as_vsrv', vsrv_pre)

        # Locals
        src_num, src_pre = cfg_source_get_next ()

        # Add the new rules
        config = CONFIG_VSERVER %(locals())
        CTK.cfg.apply_chunk (config)
        Wizard.SetEncoder (f'{vsrv_pre}!rule!1', 'gzip', '1')

        # Clean up
        CTK.cfg.normalize (f'{vsrv_pre}!rule')
        CTK.cfg.normalize ('vserver')

        del (CTK.cfg[PREFIX])
        return CTK.cfg_reply_ajax_ok()


    def Commit_Rule (self):
        vsrv_num = CTK.cfg.get_val (f'{PREFIX}!vsrv_num')
        vsrv_pre = f'vserver!{vsrv_num}'

        # Incoming info
        webdir   = CTK.cfg.get_val(f'{PREFIX}!new_webdir')
        src_host = CTK.cfg.get_val(f'{PREFIX}!new_src_host')
        src_port = int(CTK.cfg.get_val(f'{PREFIX}!new_src_port'))

        # Locals
        rule_pre = CTK.cfg.get_next_entry_prefix(f'{vsrv_pre}!rule')
        src_num, src_pre = cfg_source_get_next ()

        # Add the new rules
        config = CONFIG_DIR %(locals())
        CTK.cfg.apply_chunk (config)
        Wizard.SetEncoder (rule_pre, 'gzip', '1')

        # Clean up
        CTK.cfg.normalize (f'{vsrv_pre}!rule')

        del (CTK.cfg[PREFIX])
        return CTK.cfg_reply_ajax_ok()


    def __call__ (self):
        if CTK.post.pop('final'):
            # Apply POST
            CTK.cfg_apply_post()

            # A cancelled wizard can leave stale values under PREFIX.
            # Use the final form to select the mode and target.
            if CTK.post[f'{PREFIX}!new_host']:
                return self.Commit_VServer()
            if CTK.post[f'{PREFIX}!new_webdir'] and \
               CTK.post[f'{PREFIX}!vsrv_num'] in CTK.cfg.keys('vserver'):
                return self.Commit_Rule()
            return {'ret': 'unsatisfactory'}

        return CTK.cfg_apply_post()


class WebDirectory:
    def __call__ (self):
        vsrv_num = re.match(r'^/wizard/vserver/(\d+)/', CTK.request.path).group(1)
        table = CTK.PropsTable()
        table.Add (_('Web Directory'), CTK.TextCfg (f'{PREFIX}!new_webdir', False, {'value': "/alfresco", 'class': 'noauto'}), _(NOTE_WEBDIR))

        submit = CTK.Submitter (URL_APPLY)
        submit += CTK.Hidden(f'{PREFIX}!vsrv_num', vsrv_num)
        submit += CTK.Hidden('final', '1')
        submit += table

        cont = CTK.Container()
        cont += CTK.RawHTML (f'<h2>{_(NOTE_WEBDIR_H1)}</h2>')
        cont += submit
        cont += CTK.DruidButtonsPanel_PrevCreate_Auto()
        return cont.Render().toStr()


class Host:
    def __call__ (self):
        table = CTK.PropsTable()
        table.Add (_('New Host Name'),    CTK.TextCfg (f'{PREFIX}!new_host', False, {'value': 'alfresco.example.com', 'class': 'noauto'}), _(NOTE_HOST))

        submit  = CTK.Submitter (URL_APPLY)
        submit += CTK.Hidden('final', '1')
        submit += table

        cont  = CTK.Container()
        cont += CTK.RawHTML (f'<h2>{_(NOTE_HOST_H1)}</h2>')
        cont += submit
        cont += CTK.DruidButtonsPanel_PrevCreate_Auto()
        return cont.Render().toStr()


class Common:
    def __call__ (self):
        table = CTK.PropsTable()
        table.Add (_('Source host'), CTK.TextCfg (f'{PREFIX}!new_src_host', False, {'value':'localhost'}), _(NOTE_COMMON_SRC))
        table.Add (_('Source port'), CTK.TextCfg (f'{PREFIX}!new_src_port', False, {'value':8080}),        _(NOTE_COMMON_PRT))

        submit = CTK.Submitter (URL_APPLY)
        submit += table

        cont = CTK.Container()
        cont += CTK.RawHTML (f'<h2>{_(NOTE_COMMON_H1)}</h2>')
        cont += submit
        cont += CTK.DruidButtonsPanel_PrevNext_Auto()
        return cont.Render().toStr()


class Welcome:
    def __call__ (self):
        cont = CTK.Container()
        cont += CTK.RawHTML (f'<h2>{_(NOTE_WELCOME_H1)}</h2>')
        cont += Wizard.Icon ('alfresco', {'class': 'wizard-descr'})
        box = CTK.Box ({'class': 'wizard-welcome'})
        box += CTK.RawHTML (f'<p>{_(NOTE_WELCOME_P1)}</p>')
        box += CTK.RawHTML (f'<p>{_(NOTE_WELCOME_P2)}</p>')
        box += Wizard.CookBookBox ('cookbook_alfresco')
        cont += box

        cont += CTK.DruidButtonsPanel_Next_Auto()
        return cont.Render().toStr()


VALS = [
    (f"{PREFIX}!new_host", validations.is_not_empty),
    (f"{PREFIX}!new_webdir", validations.is_not_empty),
    (f"{PREFIX}!new_src_port", validations.is_not_empty),
    (f"{PREFIX}!new_src_host", validations.is_not_empty),

    (f"{PREFIX}!new_host", validations.is_new_vserver_nick),
    (f"{PREFIX}!new_webdir", validations.is_dir_formatted),
    (f"{PREFIX}!new_src_port", validations.is_tcp_port),
]

# VServer
CTK.publish ('^/wizard/vserver/alfresco$',   Welcome)
CTK.publish ('^/wizard/vserver/alfresco/2$', Common)
CTK.publish ('^/wizard/vserver/alfresco/3$', Host)

# Rule
CTK.publish ('^/wizard/vserver/(\\d+)/alfresco$',   Welcome)
CTK.publish ('^/wizard/vserver/(\\d+)/alfresco/2$', Common)
CTK.publish ('^/wizard/vserver/(\\d+)/alfresco/3$', WebDirectory)

# Common
CTK.publish (rf'^{URL_APPLY}', Commit, method="POST", validation=VALS)
