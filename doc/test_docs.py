#!/usr/bin/env python3

# Cherokee Doc: manual checks
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#      Taher Shihadeh <taher@unixwars.com>
#
# Copyright (C) 2001-2026 Alvaro Lopez Ortega
# This file is distributed under the GPL2 license.

"""Checks the AsciiDoc manual: links, images, page structure, the HTML
build (no asciidoc warnings, one h1 per page, no literal markup) and a
short list of common misspellings."""

import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD_CONF = os.path.join('build', 'doc.conf')

TYPO_WORDS = [
    'Acces', 'Additionaly', 'Cheroee', 'Everytime', 'Hierearchy',
    'PostreSQL', 'Pyton', 'Remeber', 'Transofmration', 'incomming',
    'modifiying', 'pettitions', 'refferences', 'recieve', 'seperate',
    'occured', 'untill', 'explicitely', 'neccessary', 'paramter',
    'adress', 'descripton', 'identation', 'excuting',
]

def read(name):
    with open(name, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def strip_blocks(text):
    """Drop listing/literal/comment blocks, keep the prose lines."""
    out = []
    inblock = None
    for line in text.split('\n'):
        st = line.strip()
        if inblock:
            if st and len(st) >= 4 and set(st) == {inblock[0]}:
                inblock = None
            continue
        if st and len(st) >= 4 and len(set(st)) == 1 and st[0] in '/-.+=_*':
            inblock = st
            continue
        out.append(line)
    return '\n'.join(out)


def strip_code(text):
    text = re.sub(r'`[^`\n]*`', '', text)
    text = re.sub(r'\+\+\+.*?\+\+\+', '', text, flags=re.S)
    return text


def check_links(pages):
    errors = []
    if not pages:
        return ["nothing to check"]

    page_set = set(pages)
    anchors = {}
    for page in pages:
        anchors[page] = set(re.findall(r'\[\[([A-Za-z0-9_-]+)\]\]', read(page)))

    linked = set()
    for page in pages:
        text = read(page)
        for m in re.finditer(r'link:([^#\s\]]+\.html)(?:#([A-Za-z0-9_-]+))?\[', text):
            if '://' in m.group(1) or m.group(1).startswith('mailto:'):
                continue
            target = m.group(1)[:-5] + '.txt'
            linked.add(target)
            if target not in page_set:
                errors.append("%s: broken link to %s" % (page, m.group(1)))
            elif m.group(2) and m.group(2) not in anchors[target]:
                errors.append("%s: anchor #%s not found in %s" % (page, m.group(2), target))
        if page != 'index.txt' and 'index.html' not in text:
            errors.append("%s: does not link to the index" % page)

    for page in pages:
        if page not in linked and page != 'index.txt':
            errors.append("%s: no page links to it" % page)

    makefile = read('Makefile.am')
    listed = re.findall(r'^([A-Za-z0-9_.-]+\.html)\s*\\?$', makefile, re.M)
    for page in pages:
        html = page[:-4] + '.html'
        if html not in listed:
            errors.append("%s: missing from doc/Makefile.am" % page)
        elif listed.count(html) > 1:
            errors.append("%s: listed more than once in doc/Makefile.am" % page)
    return errors


def check_images(pages):
    errors = []
    refs = {}
    for page in pages:
        for line in read(page).split('\n'):
            if 'image:' in line:
                name = line.replace('::', ':').strip()[6:]
                pos = name.rfind('[')
                if pos > 0:
                    name = name[:pos]
                refs[name] = page

    files = ['media/images/' + x for x in os.listdir('media/images')
             if x.endswith(('.jpg', '.jpeg', '.png'))]
    for ref, page in refs.items():
        if ref not in files:
            errors.append("%s: image %s not found" % (page, ref))
    for img in files:
        if '-CENSORED' in img:
            plain = img.replace('-CENSORED', '')
            if plain not in files:
                errors.append("%s: uncensored variant missing" % plain)
            img = plain
        if img not in refs:
            errors.append("%s: image not used by any page" % img)
        if img not in read('Makefile.am'):
            errors.append("%s: image missing from doc/Makefile.am" % img)
    return errors


def check_structure(pages):
    errors = []
    for page in pages:
        text = read(page)
        lines = text.split('\n')
        if not lines or not lines[0].startswith('= '):
            errors.append("%s: does not start with a '= Title' line" % page)
        if page != 'index.txt' and '[role="breadcrumb"]' not in text:
            errors.append("%s: missing breadcrumb paragraph" % page)
        if re.search(r'(?ms)^/{4,}$.*?Last check.*?^/{4,}$', text):
            errors.append("%s: stale 'Last checked' comment block" % page)

        # old style two-line headings, outside code and comment blocks
        inblock = None
        incomment = False
        for i in range(len(lines)):
            st = lines[i].strip()
            prev = lines[i - 1].strip() if i > 0 else ''
            if incomment:
                if st and len(st) >= 4 and set(st) == {'/'}:
                    incomment = False
                continue
            if inblock:
                if st and len(st) >= 4 and len(set(st)) == 1 and st[0] == inblock:
                    inblock = None
                continue
            if st and len(st) >= 4 and len(set(st)) == 1 and st[0] == '/':
                incomment = True
                continue
            if (i > 0 and re.fullmatch(r'[-~^+]{3,}', st) and len(prev) >= 3
                    and abs(len(st) - len(prev)) <= 2
                    and not lines[i - 1].startswith(' ')
                    and not prev.startswith(('.', '//'))):
                errors.append("%s:%d: two-line heading, use == Title" % (page, i + 1))
                continue
            if st and len(st) >= 4 and len(set(st)) == 1 and st[0] in '-.+=_*':
                inblock = st[0]
                continue
    return errors


def check_build(pages):
    errors = []
    env = dict(os.environ)
    env['PYTHONPATH'] = os.path.abspath('build')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    for page in pages:
        proc = subprocess.run(
            [sys.executable, '-B', '-m', 'asciidoc.asciidoc',
             '--conf-file=' + BUILD_CONF, '-o', '-', page],
            capture_output=True, text=True, env=env)
        if proc.returncode != 0:
            errors.append("%s: asciidoc failed: %s" % (page, proc.stderr.strip()))
            continue
        if proc.stderr.strip():
            errors.append("%s: asciidoc: %s" % (page, proc.stderr.strip().splitlines()[0]))
        html = proc.stdout
        if html.count('<h1>') != 1:
            errors.append("%s: expected one <h1>, found %d" % (page, html.count('<h1>')))
        body = html[html.find('<body'):]
        plain = re.sub(r'<[^>]+>', '', body)
        if re.search(r'\[\[[A-Za-z0-9_]+\]\]', plain):
            errors.append("%s: literal [[anchor]] in the output" % page)
        if re.search(r'link:[A-Za-z0-9_./-]+\.html\[', plain):
            errors.append("%s: literal link: macro in the output" % page)
    return errors


def check_spelling(pages):
    errors = []
    words = '|'.join(TYPO_WORDS)
    typo_re = re.compile(r'\b(%s)\b' % words)
    double_re = re.compile(r'\b(the the|a a|an an|to to|of of|and and|is is|in in|it it)\b', re.I)
    for page in pages:
        text = strip_code(strip_blocks(read(page)))
        for lineno, line in enumerate(text.split('\n'), 1):
            for m in typo_re.finditer(line):
                errors.append("%s: possible typo '%s'" % (page, m.group(1)))
            for m in double_re.finditer(line):
                errors.append("%s: doubled word '%s'" % (page, m.group(1)))
    return errors


def main():
    os.chdir(HERE)
    pages = sorted(os.path.basename(p) for p in glob.glob('*.txt'))
    errors = []
    for check in (check_links, check_images, check_structure,
                  check_build, check_spelling):
        errors += check(pages)

    for err in errors:
        print("ERROR:", err)
    print("%d page(s) checked, %d error(s)" % (len(pages), len(errors)))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
