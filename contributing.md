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

Building from a Git checkout needs autoconf 2.71 or newer, automake,
libtool and Python 3.8 or newer. The README has the package names for
the common distributions.

    ./autogen.sh
    make

The test bench lives in `qa/` and runs against a working build:

    cd qa
    ./run-tests.py

Pass test file names to run a subset, add `-s` to run over TLS and `-q`
for less output; `./run-tests.py -h` lists every option. If you touch
the core, run the whole suite before sending the change. The
`doc/dev_qa.txt` page explains what the bench does and how the tests
are organised.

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
`doc/Makefile.am` and linked from the index or a section page. After
editing a page, run the checks:

    cd doc
    python3 test_links.py
    python3 test_images.py

They verify that every page and image is referenced and that the
internal links resolve (a configured tree also runs them through
`make -C doc test`). Keep the page's existing shape: the breadcrumb
line, a short summary, then sections; use `----` for code samples and
`link:page.html[text]` for cross references.
