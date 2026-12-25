#!/usr/bin/env python3
"""Build the Cherokee manual with the vendored AsciiDoc.

By default every doc/*.txt page is rendered with doc.conf (the layout used
by `make -C doc` and `make install`). Pass --site to render with web.conf,
the layout of the project website, and --base-url to also write a
sitemap.xml for the site. Any asciidoc warning fails the build.

Examples:
    python3 build.py                       # all pages, doc.conf, into doc/
    python3 build.py --site --base-url https://example.com/doc/
    python3 build.py basics_php.txt        # a single page
"""

import argparse
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOCDIR = os.path.dirname(HERE)


def build_page(src, conf, outdir):
    out = os.path.join(outdir, os.path.basename(src)[:-4] + '.html')
    env = dict(os.environ)
    env['PYTHONPATH'] = HERE
    proc = subprocess.run(
        [sys.executable, '-m', 'asciidoc.asciidoc',
         '--conf-file=' + conf, '-o', out, src],
        capture_output=True, text=True, env=env)
    if proc.returncode != 0 or proc.stderr.strip():
        sys.stderr.write('%s: %s' % (os.path.basename(src),
                                     proc.stderr.strip() or 'asciidoc failed'))
        sys.stderr.write('\n')
        return False
    return True


def write_sitemap(outdir, base_url, pages):
    base = base_url if base_url.endswith('/') else base_url + '/'
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for page in pages:
        lines.append('  <url><loc>%s%s.html</loc></url>' % (
            base, os.path.basename(page)[:-4]))
    lines.append('</urlset>')
    with open(os.path.join(outdir, 'sitemap.xml'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


def main():
    ap = argparse.ArgumentParser(description='Build the Cherokee manual.')
    ap.add_argument('files', nargs='*', help='pages to build (default: all)')
    ap.add_argument('--conf', default=None,
                    help='asciidoc conf file (default: doc.conf, or web.conf with --site)')
    ap.add_argument('--site', action='store_true',
                    help='render with web.conf, the website layout')
    ap.add_argument('--out', default=DOCDIR, help='output directory')
    ap.add_argument('--base-url', default=None,
                    help='write sitemap.xml with this URL prefix')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    conf = args.conf or os.path.join(
        HERE, 'web.conf' if args.site else 'doc.conf')
    if not os.path.isabs(conf):
        conf = os.path.abspath(conf)
    outdir = os.path.abspath(args.out)
    os.makedirs(outdir, exist_ok=True)

    if args.files:
        pages = [os.path.abspath(f) for f in args.files]
    else:
        pages = sorted(glob.glob(os.path.join(DOCDIR, '*.txt')))

    ok = True
    for src in pages:
        if not build_page(src, conf, outdir):
            ok = False
    if args.base_url and ok:
        write_sitemap(outdir, args.base_url, pages)

    if not args.quiet:
        print('built %d page(s) into %s' % (len(pages), outdir))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
