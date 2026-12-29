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

import CTK
import consts
from CTK.i18n import _, N_
import os
from util import first_command_arg, CommandLineError

class Error:
    def __init__ (self, title='', url=''):
        self.title = title[:]
        self.url   = url[:]


def _interpreter_exists (cfg, source, chroot, executable):
    if '/' in executable:
        if chroot:
            return os.path.exists(chroot + executable)
        return os.path.exists(executable)

    path = cfg.get_val(f'source!{source}!env!PATH')
    if not path:
        path = os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin')

    for directory in path.split(':'):
        if not directory.startswith('/'):
            continue
        candidate = os.path.join(directory, executable)
        if chroot:
            candidate = chroot + candidate
        if os.path.exists(candidate):
            return True

    return False


def check_config(cfg=CTK.cfg):
    errors = []

    #
    # Empty balancers
    #
    for v in cfg['vserver'] or []:
        for r in cfg[f'vserver!{v}!rule'] or []:
            handler_name  = cfg.get_val (f'vserver!{v}!rule!{r}!handler')
            balancer_name = cfg.get_val (f'vserver!{v}!rule!{r}!handler!balancer')

            if handler_name and \
               handler_name in consts.HANDLERS_WITH_BALANCER:
                srcs = cfg.keys (f'vserver!{v}!rule!{r}!handler!balancer!source')
                if not srcs:
                    errors.append (Error(_('Balancer without any source'),
                                         f'/vserver/{v}/rule/{r}#2'))

    #
    # Sources without interpreter
    #
    for s in cfg['source'] or []:
        sourcetype = cfg.get_val (f'source!{s}!type')
        interpreter = cfg.get_val (f'source!{s}!interpreter')
        chroot = cfg.get_val (f'source!{s}!chroot')

        if sourcetype == 'interpreter':
            if (not cfg.get_val (f'source!{s}!interpreter') or \
                interpreter.strip() == ''):
                errors.append (Error(_('Source without Interpreter'),
                                       f'/source/{s}'))
                continue

            try:
                executable = first_command_arg(interpreter)
            except CommandLineError as e:
                errors.append (Error(_('Invalid interpreter command: %s') %(str(e)),
                                       f'/source/{s}'))
                continue

            if chroot:
                if chroot[0] != '/':
                    errors.append (Error(_('Chroot folder is not an absolute path'),
                                           f'/source/{s}'))
                else:
                    if not os.path.exists(chroot):
                        errors.append (Error(_('Chroot folder does not exist'),
                                               f'/source/{s}'))

                    elif not _interpreter_exists(cfg, s, chroot, executable):
                        errors.append (Error(_('Interpreter does not exist inside chroot'),
                                               f'/source/{s}'))

            elif not _interpreter_exists(cfg, s, '', executable):
                 errors.append (Error(_('Interpreter does not exist'),
                                        f'/source/{s}'))

    #
    # Validators without Realm
    #
    for v in cfg['vserver'] or []:
        for r in cfg[f'vserver!{v}!rule'] or []:
            if cfg.get_val (f'vserver!{v}!rule!{r}!auth'):
                if not cfg.get_val (f'vserver!{v}!rule!{r}!auth!realm'):
                    errors.append (Error(_('Authentication rule without Realm'),
                                         f'/vserver/{v}/rule/{r}#5'))

    #
    # Virtual server without document_root, nick or no wildcard match
    #
    for v in cfg['vserver'] or []:
        if not cfg.get_val (f'vserver!{v}!document_root'):
            errors.append (Error(_('Virtual Server without document root'),
                                 f'/vserver/{v}#1'))

        if not cfg.get_val (f'vserver!{v}!nick'):
            errors.append (Error(_('Virtual Server without nickname'),
                                 f'/vserver/{v}#2'))

        if cfg.get_val (f'vserver!{v}!match') == 'wildcard':
            wildcards = cfg.keys (f'vserver!{v}!match!domain')
            if not wildcards:
                errors.append (Error(_('Virtual Server without wildcard string'),
                                     f'/vserver/{v}#2'))

    #
    # Broken rule matches
    #
    for v in cfg['vserver'] or []:
        for r in cfg[f'vserver!{v}!rule'] or []:
            match = cfg.get_val (f'vserver!{v}!rule!{r}!match')

            if match == 'directory' and \
               not cfg.get_val (f'vserver!{v}!rule!{r}!match!directory'):
                errors.append (Error(_('Directory match without a directory'),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'extensions' and \
                 not cfg.get_val (f'vserver!{v}!rule!{r}!match!extensions'):
                errors.append (Error(_('Extensions match without any extension'),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'request' and \
                 not cfg.get_val (f'vserver!{v}!rule!{r}!match!request'):
                errors.append (Error(_('RegEx match without a RegEx entry'),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'header':
                if not cfg.get_val (f'vserver!{v}!rule!{r}!match!header'):
                    errors.append (Error(_('Header match without a defined header'),
                                         f'/vserver/{v}/rule/{r}#1'))
                if cfg.get_val (f'vserver!{v}!rule!{r}!match!type') == 'regex' and \
                   (not cfg.get_val (f'vserver!{v}!rule!{r}!match!match') or \
                        cfg.get_val (f'vserver!{v}!rule!{r}!match!match').strip() == ''):
                    errors.append (Error(_('Header match without a matching expression'),
                                         f'/vserver/{v}/rule/{r}#1'))

            elif match == 'exists':
                any = int (cfg.get_val (f'vserver!{v}!rule!{r}!match!match_any', "0"))
                if not any and not cfg.get_val (f'vserver!{v}!rule!{r}!match!exists'):
                    errors.append (Error(_("File exists rule without a file or 'Any file'"),
                                         f'/vserver/{v}/rule/{r}#1'))

            elif match == 'method' and \
                 not cfg.get_val (f'vserver!{v}!rule!{r}!match!method'):
                errors.append (Error(_('Method match without a defined method'),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'bind' and \
                 not cfg[f'vserver!{v}!rule!{r}!match!bind']:
                errors.append (Error(_("Empty 'Incoming IP/Port' match"),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'fullpath' and \
                 not cfg[f'vserver!{v}!rule!{r}!match!fullpath']:
                errors.append (Error(_("Empty 'Full path' rule match"),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'from' and \
                 not cfg[f'vserver!{v}!rule!{r}!match!from']:
                errors.append (Error(_("Empty 'Connected from' rule match"),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'url_arg' and \
                (not cfg.get_val (f'vserver!{v}!rule!{r}!match!arg') or \
                 not cfg.get_val (f'vserver!{v}!rule!{r}!match!match')):
                errors.append (Error(_("Incomplete 'URL Argument' rule match"),
                                     f'/vserver/{v}/rule/{r}#1'))

            elif match == 'geoip' and \
                 not cfg[f'vserver!{v}!rule!{r}!match!countries']:
                errors.append (Error(_("GeoIP match rule with no countries"),
                                     f'/vserver/{v}/rule/{r}#1'))

    #
    # Incomplete regular expressions
    #
    for v in cfg['vserver'] or []:
        for r in cfg[f'vserver!{v}!rule'] or []:
            handler = cfg.get_val (f'vserver!{v}!rule!{r}!handler')

            if handler == 'proxy':
                for x in cfg[f'vserver!{v}!rule!{r}!handler!in_rewrite_request'] or []:
                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!in_rewrite_request!{x}!regex'):
                        errors.append (Error(_("Request URL Rewriting rule list has a missing Regular Expression"),
                                            f'/vserver/{v}/rule/{r}#2'))

                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!in_rewrite_request!{x}!substring'):
                        errors.append (Error(_("Request URL Rewriting rule list has a missing Substitution"),
                                            f'/vserver/{v}/rule/{r}#2'))

                for x in cfg[f'vserver!{v}!rule!{r}!handler!out_rewrite_request'] or []:
                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!out_rewrite_request!{x}!regex'):
                        errors.append (Error(_("Reply URL Rewriting rule list has a missing Regular Expression"),
                                            f'/vserver/{v}/rule/{r}#2'))

                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!out_rewrite_request!{x}!substring'):
                        errors.append (Error(_("Reply URL Rewriting rule list has a missing Substitution"),
                                            f'/vserver/{v}/rule/{r}#2'))

            elif handler == 'redir':
                for x in cfg[f'vserver!{v}!rule!{r}!handler!rewrite'] or []:
                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!rewrite!{x}!regex'):
                        errors.append (Error(_("Redirection rule list has a missing Regular Expression"),
                                            f'/vserver/{v}/rule/{r}#2'))

                    if not cfg.get_val (f'vserver!{v}!rule!{r}!handler!rewrite!{x}!substring'):
                        errors.append (Error(_("Redirection rule list has a missing Substitution"),
                                            f'/vserver/{v}/rule/{r}#2'))
    return errors
