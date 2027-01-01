# -*- coding: utf-8 -*-
#
# Cherokee-admin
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

import re
import os
import CTK
from CTK.i18n import _, N_
import configured

from CTK.consts import *

URL_BASE   = '/help'
TOC_TITLE  = N_('Table of Contents')

LINK_REGEX = r'<a href="([\w.-]+\.html)">(.+?)</a>'


class Parser:
    """Extract the installed manual and index its local pages."""
    def __init__ (self, filename):
        self.filename = filename
        with open(os.path.join(configured.DOCDIR, filename), encoding='utf-8') as stream:
            html = stream.read()
        body = html.partition('<body>')[2].partition('<div id="footer">')[0]
        self.body = body.replace('%', '%%')

    def get_sections (self):
        # The index can link to the same page more than once, and some
        # pages have no listed parent. Attach those to the nearest ancestor.
        pages = {}
        for link, title in re.findall(LINK_REGEX, self.body, re.DOTALL):
            if link != self.filename:
                pages.setdefault(link, {'link': link, 'text': title, 'children': []})
        root = {'link': self.filename, 'text': _(TOC_TITLE), 'children': []}
        for link, entry in pages.items():
            parent = link[:-5] if link.endswith('.html') else link
            while '_' in parent:
                parent = parent.rsplit('_', 1)[0]
                if parent + '.html' in pages:
                    pages[parent + '.html']['children'].append(entry)
                    break
            else:
                root['children'].append(entry)
        return root


class IndexBox (CTK.Box):
    def __init__ (self, link, **kwargs):
        CTK.Box.__init__ (self, {'class': 'help_toc'}, **kwargs)

        self.link     = link
        parser        = Parser ('index.html')
        self.sections = parser.get_sections()

        # Widget content (the index)
        self += self._process_entry (self.sections)

    def _process_entry (self, entry):
        props = {}
        if entry['link'] == self.link:
            props['class'] = 'help_selected'
        block  = CTK.Box (props)
        block += CTK.RawHTML (LINK_HREF %(entry['link'],entry['text']))

        spawn = entry.get('children')
        if spawn:
            children = CTK.Container()
            for child in spawn:
                children += self._process_entry (child)
            block += CTK.Indenter (children)

        return block


class HelpBox (CTK.Box):
    def __init__ (self, filename):
        CTK.Box.__init__ (self, {'class': 'help_content'})
        parser = Parser (filename)

        self += CTK.RawHTML (parser.body)


class Page (CTK.Page):
    def __init__ (self):
        # Look for the theme file
        srcdir = os.path.dirname (os.path.realpath (__file__))
        theme_file = os.path.join (srcdir, 'help.html')

        # Set up the template
        template = CTK.Template (filename = theme_file)

        template['title']      = _("Documentation")
        template['body_props'] = ' id="body-help"'

        # headers
        headers = ['<link rel="stylesheet" type="text/css" href="/static/css/cherokee-admin.css" />']

        # Parent's constructor
        CTK.Page.__init__ (self, template, headers)


class Render:
    def __call__ (self):
        # Content
        filename = CTK.request.path.split('/')[-1]
        left  = IndexBox(filename)
        right = HelpBox (filename)

        # Build the page
        page = Page ()
        page += left
        page += right

        return page.Render()


CTK.publish (rf'^{URL_BASE}/[\w.-]+\.html$', Render)
