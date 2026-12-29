# Contributing to Cherokee

Thanks for taking the time to help. Bug reports, fixes, tests and
documentation are all welcome.

The manual's `doc/dev_*.txt` pages cover the code and the test bench in
more detail; this file is the short version of what maintainers need
from a contribution.

## Table of contents

- [Reporting issues](#reporting-issues)
  - [Writing a good issue](#writing-a-good-issue)
  - [What to include](#what-to-include)
- [Security issues](#security-issues)
- [Building and testing](#building-and-testing)
- [Submitting a change](#submitting-a-change)
- [Branching and releasing](#branching-and-releasing)
- [Code style](#code-style)
- [Documentation](#documentation)

## Reporting issues

### Writing a good issue

Give your issue a title that is both descriptive and precise. A title
that says what is broken lets maintainers triage it quickly, and helps
the next person searching for the same problem.

Good examples:

- "Worker using 100% CPU with big files"
- "Information source ignoring Spawning Timeout"
- "Content-Encoding header not implemented for static files already compressed"

Not so good:

- "504 Gateway error". Too generic. Try: "Random 504 gateway errors in reverse proxy mode".
- "error message running cherokee-admin". Better: "`cherokee-admin -u` throws: could not create socket".

Keep stack traces and line numbers for the description. You can put
technical detail there; the title just needs to say what is wrong.

### What to include

- the Cherokee version (`cherokee-worker -V`) and how it was built
  (distribution package or configure flags);
- the operating system and architecture, and whether the build is
  32-bit or 64-bit. Some bugs only show up on one of them;
- the smallest configuration snippet that reproduces the problem;
- the exact request or command, and the response you expected and the
  one you got;
- relevant log lines. `CHEROKEE_TRACE` turns on tracing when Cherokee
  was built with `--enable-trace` (see `doc/dev_debug.txt`).

## Security issues

Please do not report security problems in the public issue tracker.
[SECURITY.md](SECURITY.md) explains how to reach the maintainers
privately.

## Building and testing

Building from a Git checkout needs autoconf 2.71 or newer, automake
1.11.2 or newer, libtool 2.4.2 or newer, a C11 compiler and Python 3.14
or newer. The README lists packages and optional dependencies. If your
default `python3` is older, pass `--with-python=/path/to/python3.14` to
`./autogen.sh` to select the interpreter for the build, QA, cherokee-admin and CTK.

    ./autogen.sh
    make
    make check

`make check` runs the deterministic build-system, documentation,
translation and admin checks plus the QA tool self-test. The full bench
lives in `qa/` and runs against a working build:

    make test

For an in-tree build, the following commands run the bench directly.
Substitute your Python executable if you use a newer version.

    cd qa
    python3.14 run-tests.py

Pass test file names to run a subset, add `-s` to run over TLS and `-q`
for less output. Run `python3.14 run-tests.py -h` for all options. If you
touch the core, run the whole suite before sending the change. For an
out-of-tree build, run `make check` or `make test` from the build
directory (or set `CHEROKEE_QA_BUILD_DIR` when invoking the QA tools
directly). The `doc/dev_qa.txt` page explains what the bench does and
how the tests are organised.

## Submitting a change

- One logical change per commit. Keep the fix, its test and the
  documentation together; do not mix reformatting with behaviour
  changes.
- Write the commit subject in the imperative and name the area first,
  for example `connection: reject bodies over the upload limit`. Use
  the body to explain why the change is needed.
- Credit reporters and co-authors with standard git trailers
  (`Reported-by:`, `Co-authored-by:`, `Helped-by:`) in a final block
  separated from the body by a blank line. Keep multiple reporters in
  the order requested, and do not use ad-hoc `Credit:` lines.
- Add a regression test for a bug fix or for new behaviour the bench
  can reach. If a branch cannot be exercised automatically, say so in
  the commit message.
- Before opening a pull request, check that `git diff --check` is clean
  and that no generated files are left in the working tree.
- In the pull request, describe what changed, how you tested it, and
  anything you could not verify.

## Branching and releasing

`master` is the trunk and stays releasable. Do not keep a long-lived
release branch.

- Each change goes on a short-lived topic branch off `master`, named
  for its area (`fix/`, `feat/`, `docs/`).
- Merge into `master` with a fast-forward as soon as `make check` and
  the relevant `make test` cases pass, push `master` and delete the
  topic branch.
- After a release, start the next one with a version bump on `master`
  (`configure.ac` and the `po/admin/` headers that track it), so builds
  identify the development line.
- A fix for a released version branches from its tag (for example
  `1.3` from `v1.3.0`) and never touches `master`.

To release `vX.Y.Z` from `master`:

1. Set the date and refresh the contents of `NEWS`.
2. In a clean clone, run `./autogen.sh` and `make dist-gzip`, then in the
   unpacked tarball `./configure`, `make`, `make check`, `make install`
   and `make test`.
3. Create an annotated tag `vX.Y.Z` on the release commit, then push
   `master` and the tag.
4. Publish the release with the tarball and its `.sha256` file, using
   the `NEWS` text as the release notes.

## Code style

Cherokee is plain C. Follow the file you are editing; the general
house style is:

- tabs with 8-column indentation for scope, spaces for alignment;
- declarations near the top of a block;
- `ret_t` returns: `ret_ok` is 0, errors are negative (`ret_error`,
  `ret_nomem`);
- `unlikely()` and `likely()` for branch hints, early returns on
  errors;
- `TRACE(ENTRIES, ...)` for optional tracing.

`<tab>` marks a tab and `<spaces>` marks padding in this example:

```
static ret_t
dbslayer_add_headers (cherokee_handler_dbslayer_t *hdl,
<spaces>              cherokee_buffer_t            *buffer)
{
<tab>   switch (HANDLER_DBSLAYER_PROPS(hdl)->lang) {
<tab>   case dwriter_json:
<tab><tab>      cherokee_buffer_add_str (buffer,
<tab><tab>      <spaces>                "Content-Type: "   \
<tab><tab>      <spaces>                "application/json" \
<tab><tab>      <spaces>                CRLF);
<tab><tab>      break;
<tab>   default:
<tab><tab>      SHOULDNT_HAPPEN;
<tab><tab>      return ret_error;
<tab>   }

<tab>   return ret_ok;
}
```

`cherokee_buffer_t` keeps its sizes in 32-bit unsigned fields
(`cuint_t`). Treat size arithmetic as overflow-prone, prefer checks
based on the bytes remaining over adding untrusted lengths to a
pointer, and check the return value of every buffer operation.

## Documentation

The manual is the AsciiDoc source under `doc/`. Every page is listed in
`doc/Makefile.am` (in `DOC_HTML`/`nodist_doc_DATA`) and linked from the index or from one
of the section pages: `basics.txt`, `config.txt`, `cookbook.txt`,
`modules.txt`, `other.txt`, `dev.txt`.

### Page shape

- Line 1 is the document title: `= Page Title`. It becomes the page's
  `<h1>` and the HTML `<title>`.
- Line 3 starts the breadcrumb paragraph:

      [role="breadcrumb"]
      link:index.html[Index] -> link:config.html[Configuration]

- Sections use `== Title`, subsections `=== Title`, and so on. Do not
  use the two-line underlined style (`Title` followed by `-----`): it
  breaks easily when the underline length is off and the heading is
  silently parsed as a paragraph.
- Code and command samples go in `----` blocks; command transcripts
  keep the `$` or `#` prompt as shown elsewhere in the manual.
- Tables use `[cols="...",options="header"]` and `|===` borders.
- Cross references are `link:page.html[text]`, optionally with
  `#anchor`. Anchors are `[[name]]` on their own line. Images are
  `image::media/images/name.png[Caption]`; the file must exist and be
  listed in `doc/Makefile.am`.
- Do not add "Last checked" stamps; `git log` already tells you when a
  page was last touched.
- The man pages are the reference for command-line flags. If you add
  or rename an option, update the man page and the matching
  `doc/other_bundle_*.txt` page together.

### Terminology

Keep these spellings so a search finds every mention:

| Use | Not |
| --- | --- |
| TLS, TLS/SSL | SSL on its own when TLS is meant |
| cherokee-admin | Cherokee-Admin, cherokee admin |
| cherokee-worker, cherokee-tweak | worker binary, tweak |
| virtual server, vserver | virtual host (except for SNI) |
| `cherokee.conf`, key names in `backticks` | bare key names in prose |
| WordPress, PostgreSQL, Git, Debian | Wordpress, PostreSQL, GIT, debian |

### Checking your changes

After editing a page, run the manual checks from the `doc` directory:

    cd doc
    python3.14 test_docs.py

The script checks that links and anchors resolve, that images exist
and are referenced, that every page starts with a title and a
breadcrumb and is listed in `Makefile.am`, that all pages build with
no asciidoc warnings and exactly one `<h1>`, and it flags a short list
of known misspellings and doubled words. A configured tree runs it
through `make -C doc test`.

To render the manual, use the build script:

    python3.14 doc/build/build.py              # doc/, doc.conf layout
    python3.14 doc/build/build.py --site       # website layout (web.conf)

Both modes write the HTML into `doc/` by default (ignored by git);
`--site --base-url URL` also writes a `sitemap.xml`.
