# -*- coding: utf-8 -*-

# CTK: Cherokee Toolkit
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

import builtins
import gettext
import os

active_lang = ''


def _(value):
    return builtins._(value)


def N_(value):
    return value


# CTK applications may also use the translation markers as builtins.
builtins.__dict__.setdefault('_', N_)
builtins.__dict__.setdefault('N_', N_)


def install(domain, localedir):
    global active_lang
    gettext.install(domain, localedir)
    active_lang = next((os.environ[key] for key in
                        ('LANGUAGE', 'LC_ALL', 'LC_MESSAGES', 'LANG')
                        if os.environ.get(key)), '')


def install_translation(domain, localedir, languages, *args, **kwargs):
    global active_lang
    translation = gettext.translation(domain, localedir, languages, *args, **kwargs)
    translation.install()
    if languages:
        active_lang = languages[0]
