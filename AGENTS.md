# Cherokee Web Server — Working Notes for Coding Agents

This file captures durable, non-obvious knowledge for working on this repository. Read it before changing code, build files or tests.

## Maintaining this file

This is a living document. The project is much larger than the areas currently described here, and you are expected to extend it as you learn.

- Add only verified, durable information: architecture, invariants, conventions, real traps, build/test recipes, and behavior that would surprise the next person. Do not dump raw logs, temporary debugging notes, commit hashes, line numbers, or `/tmp` paths.
- Put new knowledge under the closest existing section; add a new section when you cover a subsystem not yet represented.
- For traps, record the symptom, the real root cause, and the correct way to verify or fix it, plus the smallest command/test that demonstrates it when practical.
- When code or build behavior changes, update or delete stale guidance in the same change. Never leave two contradictory instructions.
- Every new subsystem summary should point to its entry files/functions and explain how to exercise it locally.
- Keep instructions repository-standalone and generic; do not paste session-specific disclosure, CVE coordination, or machine-specific state.

## Project shape

Cherokee is a C web server and framework built with autotools. Core code lives in `cherokee/`; the main processes are `cherokee` (launcher/tweak helper) and `cherokee-worker` (actual server), with a separate `cherokee-admin` web interface and the Cherokee Toolkit (CTK) under `admin/`.

Two pages in the manual carry the human-facing version of the notes below: `doc/dev_code.txt` (layout, request flow, buffer rules, modules) and `doc/dev_qa.txt` (test bench conventions). Keep them in sync when the conventions or the bench change.

Key areas inside `cherokee/`:

- **Server and request flow**: `server.c`, `thread.c`, `connection.c`, `connection-protected.h`, `virtual_server.c`, `bind.c`, `socket.c`, `header.c`. The thread loop is a phase state machine (`phase_*` in `thread.c`); `connection.c` handles parsing, routing, auth/validation and response building.
- **Handlers**: `handler_*.c` (`common`, `file`, `dirlist`, `cgi`, `fcgi`, `scgi`, `uwsgi`, `proxy`, `redir`, `admin`, `ssi`, `secdownload`, `streaming`, `empty_gif`, `render_rrd`, error handlers, etc.). Registered through plugin macros in `plugin.h` / `plugin_loader.c`; dynamic module dependencies are declared by `cherokee/*.deps` files (`common.deps` loads `file` and `dirlist` first).
- **Routing and request validation**: `rule_*.c` (match conditions and priorities configured under `vserver!N!rule!M`), `vrule_*.c`, `validator_*.c` (htpasswd/htdigest/authlist/plain/LDAP/PAM/MySQL), `config_*.c` for the `!`-separated config tree.
- **POST and body handling**: `post.c`/`post.h` (plain and chunked decoding, upload tracking/limits), `post_track.c`, `handler_post_report.c`. Chunked parsing lives in `process_chunk()`/`do_read_chunked()`; upload limits are configured by vserver `post_max_len`.
- **Buffers and utilities**: `buffer.c`/`buffer.h` (central growable buffer used everywhere), `avl*.c`, `dwriter.c`, `template.c`, `url.c`, `regex.c` (bundled PCRE in `cherokee/pcre/`, zlib in `cherokee/zlib/`), `bogotime.c`, `iocache.c`, `flcache.c`, `shm.c`, `md5.c`/`sha1.c`/`sha512.c`, `cryptor*.c` (TLS via libssl).
- **Response processing and observability**: `encoder_*.c` (gzip/deflate/chunked encoding), `logger_*.c`, `connection_info.c`, `rrd_tools.c`, `trace.c`, `error_log.c`/`errors.py`.
- **Plugins and build glue**: `module.c`, plugin registration via `plugin.h`, `plugin_loader.c`; `cget/` is a small config tool; `dbslayer/` is a separate optional component; `contrib/`, `doc/`, `packages/`, `po/`, `themes/`, `www/`, `icons/` and `qa/` complete the tree.

## Build and release facts

- Development uses short-lived topic branches merged into `master`; `master` stays releasable. Branching and release steps are in `contributing.md` ("Branching and releasing").

- Source builds use autotools: `autoconf` ≥ 2.71, `automake` ≥ 1.11.2, `libtool` ≥ 2.4.2 and the project macros in `m4/` (`aclocal -I m4`; `ACLOCAL_AMFLAGS = -I m4`). `./autogen.sh` checks tool versions, bootstraps, updates `po/admin/POTFILES.in` atomically, runs configure, and requires **Python 3.8 or newer**. Parse both `--with-python=PATH` and `--with-python PATH` in `autogen.sh`, resolve relative paths from the invocation directory, and pass the same resolved absolute interpreter to configure; otherwise bootstrap and configure can choose different versions. Both scripts use the same candidate order (`python3`, then `python3.16` down to `python3.8`) and validate the path before running probes: reject whitespace, control characters, double quotes and backslashes so shebangs and the `PATH_PYTHON3` C string stay valid. An explicit old interpreter must fail even with `--disable-admin`.
- The build scripts, documentation tools, QA, Cherokee-admin and CTK all use Python 3.8 or newer. Admin is installed by default. `--disable-admin` omits the admin application, CTK, launchers, the macOS prompt helper, private sample copies and admin man pages. The independent C server handler `handler_admin` and the normal configuration samples are still built, and general documentation HTML remains installed because it documents both the optional Admin UI and the server-side `handler_admin` and manual material. Admin translations default on when admin is enabled and `msgfmt` is available. An explicit `--enable-nls` requires `msgfmt`. `cherokee-tweak` is still a Python 2 script.
- Configure selects and verifies ISO C11 (`-std=c11` unless the user supplies a suitable `-std=` in `CFLAGS`) via `m4/cherokee_std.m4`, and enables feature-test macros with `AC_USE_SYSTEM_EXTENSIONS`. Do not add per-build `-std=gnu11` workarounds; `cherokee/common.h` includes `<stdbool.h>` and uses `cherokee_false`/`cherokee_true` enum names. Configured files come from tracked `.in` templates via `AC_CONFIG_FILES` (no `.pre` sed rules), and out-of-tree builds/`make dist`/`make distcheck` must stay source-tree write free. `make check` runs the deterministic build/docs/po/admin/tool checks; `make test` runs the full QA suite.
- Installed headers include the public/server header closure and a minimal generated `cherokee/cherokee-config.h` (no host paths, sizes or configure arguments, but it carries the `AC_USE_SYSTEM_EXTENSIONS` feature-test macros); internal `config.h`/`constants.h` are not installed. `common-internal.h` switches to the public config unless compiled with `-DCHEROKEE_BUILD`. Feature-test macros must be seen before any system header: include `common-internal.h`/`config.h` (or `cherokee-config.h`) first, since glibc locks its feature set on the first system header. Static module selection is token-based in `configure.ac`: repeated `--enable-static-module=MODULE`, exact `all`, unknown/unavailable fail; static helpers (handler_file/dirlist/redir, cgi_base, rrd_tools, validator_file, logger_ncsa, post_track, client library) are linked once in the server library, while installed `.deps` files only affect dynamic loading.
- Useful configure flags: `--enable-internal-pcre`; `--prefix=/tmp/...`; `--enable-static-module=all` (self-contained worker without dynamic plugin loading); disable optional integrations not under test (`--disable-nls --disable-pam --without-ldap --without-mysql --without-geoip --without-ffmpeg --with-libssl=...`). `--with-python=/path` selects the Python 3.8+ interpreter for the build, QA and the installed admin. `configure.ac` version macros `cherokee_major/minor/micro_version` drive `PACKAGE_VERSION`, `VERSION`, `cherokee.pc`, `cherokee-config --version` and worker banners.
- Generated files (`configure`, `config.h`, `Makefile`, `Makefile.in`, `cherokee/errors*.h`, generated plugin loader files, docs HTML, `admin/upgrade_config.py` and `cherokee/cherokee-admin-launcher`) are untracked build products; never commit them. `po/admin/*.po` version headers track the release version.
- Vendored m4 macros live in `m4/`: `pkg.m4` is pkgconf serial 16, `nls.m4`/`progtest.m4` are from gettext 1.0 (nls carries the Cherokee NLS default), and `po.m4` stays on serial 15 to match `po/admin/Makefile.in.in` (gettext 1.0's Makefile.in.in requires GNU make 4 `!=` syntax and would break the macOS make 3.81 default). Project macros are `cherokee_std.m4`, `network.m4` (getaddrinfo/getnameinfo, sockaddr checks, HYDRA TCP options), `mysql.m4`, `sendfile_samba.m4` and `pwd_grp.m4`; `acinclude.m4`, `etr_socket_nsl.m4` and `libwww.m4` were removed. Keep `m4/Makefile.am` `EXTRA_DIST` aligned and do not commit generated `configure`/`aclocal.m4`/`Makefile.in`/`config.h.in`.
- Before committing: build, run the relevant QA tests or targeted raw protocol tests, run `git diff --check`, and ensure the tree is clean. Modern clang/OpenSSL 3 may emit deprecation warnings (legacy DH APIs, `readdir_r`); do not disable TLS to silence them. TLS smoke test = self-signed cert + `server!tls = libssl` + `vserver!1!ssl_certificate_*`, then HTTPS GET and POST.
- OpenSSL detection probes `CRYPTO_malloc`/`SSL_accept` and requires OpenSSL >= 1.0.1 (LibreSSL is accepted). `--with-libssl=DIR` applies include/library paths to every probe; an explicit request that cannot be satisfied fails configure, while the default `auto` builds without TLS with a warning. To build against Homebrew OpenSSL on macOS, pass `--with-libssl=/opt/homebrew/opt/openssl@3` (add its lib dir to `LDFLAGS` via rpath for running binaries).
- Dynamic plugin loading depends on `server!module_dir` (contains `libplugin_*.so`) and `server!module_deps` (contains `<mod>.deps`, installed under `share/cherokee/deps`). A wrong `module_deps` path causes misleading `dlopen ... symbol not found` errors (especially on macOS) because dependencies like `dirlist` are not loaded before `common`; check the `.deps` wiring before blaming linker flags.

## Admin and CTK

- `cherokee/main_admin.c` runs the web front end and launches `admin/server.py` via SCGI using the interpreter selected by configure. `admin/server.py` is generated from `admin/server.py.in` by `AC_CONFIG_FILES` with `#!@PYTHON@`; do not track the generated script. The default back end listens on IPv4 loopback. `cherokee-admin -t` selects a Unix socket. The Python process changes into the application directory to discover plugins, wizards and templates. Resolve a relative config path before changing directories.
- `admin/CTK/CTK/Server.py` matches routes against `CTK.request.path`, which excludes the query and trailing slash. Use the same path for handler ID extraction. `CTK.request.url` retains the original URI for consumers of the query. `Post.py` decodes form fields once. `HTTP.py` counts UTF-8 bytes for the SCGI response length. `Config.py` excludes the top-level `tmp` subtree from saved data and change detection.
- CTK templates substitute widget values once. Register nested template source in `Template.fragments`. Reformatting rendered text breaks filenames containing literal percent sequences, and pre-escaping them corrupts AJAX fragments.
- Files without `config!version` go through all legacy migrations in `admin/config_version.py`. Only convert numeric encoder flags (`1` to `allow`, `0` to unset). Removing other values makes modern encoder controls disappear and discards their settings on save. Exercise this with `test_unversioned_encoder_upgrade` in `admin/test_admin.py`.
- With `--without-zlib`, an unconditional gzip rule makes the embedded Admin server fail to start. Guard its SCGI and static asset compression rules with `HAVE_ZLIB` in `cherokee/main_admin.c`. Use `Wizard.SetEncoder()` for wizard defaults and `Cherokee.support.has_plugin()` for module availability so static and dynamic builds both work. Verify with a private install, start Admin in normal mode, and check a wizard-generated file with `cherokee-worker -t -C FILE`.
- Darwin `SystemStats` parses optional `system_profiler` output: Apple Silicon reports no `Processor Speed`, `Number of Processors` or `Number of CPUs`, and missing `vm_stat` header text has no page size. Keep those fields optional instead of indexing `re.findall(...)[0]`; cover Apple Silicon, Intel and empty samples in `admin/test_admin.py`.
- Admin uses `CTK.cfg.lock` for compound edits. `Config.save()` validates and writes a single snapshot, serializes concurrent writers, and sets the saved baseline from that snapshot. Keep filesystem work outside the edit lock. The backup stays next to the selected path, and the active file is replaced atomically beside its resolved target. Both directories must be writable. `_replace_file()` preserves the original owner fail-closed: when `fchown` is denied it raises a `PermissionError` explaining that the file owner or root is required, before replacing the target or creating a backup. Startup recovery in `admin/server.py` retries after file or encoding errors.
- Run `make -C admin test` from the build directory. It uses generated `admin/configured.py` with the source modules and requires no installation. For a browser check, install to a private prefix, copy `cherokee.conf.sample` to a disposable file and run the installed `sbin/cherokee-admin -C FILE`. Use the printed login on loopback, edit General, save and reopen the same file. `cherokee-worker -t -C FILE` prints `OK` and returns `EXIT_OK_ONCE` (2) on success.

## QA test bench

- The bench lives in `qa/`; `run-tests.py` and tests require Python 3.8+. `TestBase.reply` is raw `bytes`; requests, posts and expected strings are UTF-8 encoded at the wire boundary, while `file:` checks and binary tests use bytes directly. Fixture files are written in binary mode. Test files are named `NNN-Name.py`, subclass `TestBase`, and are registered in `qa/Makefile.am` under `EXTRA_DIST` (otherwise they are not packaged). `make test`/`test-ssl` invoke the runner with Python 3.
- **Critical config rule:** `qa/run-tests.py` concatenates the `CONF` blocks of every selected test into one server configuration sharing `vserver!1` and one document root. Every test must use globally unique:
  - rule IDs — convention `${testnum}0` (e.g. test `316` → `vserver!1!rule!3160`), directory match paths and files (e.g. `/cgi-bin316`);
  - vserver IDs and Host nicknames when defining its own vserver (`vserver!318`, `318_test`);
  - prepared directory/file names under the shared `www` root.
- Prefer `TestBase` fields (`self.request`, `self.post`, `self.expected_error`, `self.expected_content`, `self.forbidden_content`) so tests work in plain, SSL and proxy modes and match the bench conventions. Override `Run()` with raw sockets only for protocol cases the base cannot express (fragmentation, malformed framing, connection close); then consider SSL/proxy.
- Avoid PHP dependence for new tests: shell CGI scripts written via `self.WriteFile(..., 0o755, CGI_BASE)` and `cat` to echo request bodies are sufficient. Use Python 3 syntax and bytes literals for binary payloads. Embedded Python CGI/SCGI/FastCGI fixture scripts are launched with `look_for_python()`, which points at the Python 3 interpreter running the harness.
- Hand-written worker configs (for example the `-t` test-mode check in `qa/346-TLS-Ticket-Key-Errors.py`) should set `server!themes_dir` in addition to `server!module_dir` and `server!module_deps`, as `LocalServer` and `run-tests.py` do; otherwise a clean build without `make install` fails to load the default theme.
- `-T<NUM>` applies to the shared server and to private workers (`LocalServer` picks up `set_default_server_threads()`).  Use a small value under sanitizers: the default 360-thread worker can exceed ThreadSanitizer's lock-table limit or make CGI forks fail under AddressSanitizer.
- Leak checking under AddressSanitizer/LSan is noisy with the system OpenSSL global init and CGI forks; use Valgrind memcheck for leak coverage and `ASAN_OPTIONS=detect_leaks=0` for the full sanitizer suites.
- A test that needs a server-wide setting of its own starts a private worker (see `qa/tls_helpers.py::LocalServer`) and sets `self.private_server = True`; it must not also set `self.conf`, since everything in `CONF` is concatenated into the shared server. The runner skips the shared server when no selected test needs it. `LocalServer` handles port allocation, temp dirs, startup-failure capture, `wait_for()` polling, graceful stop and restart-on-same-port; `LocalSupervisor` runs the `cherokee` launcher and exposes `reload()` (SIGHUP to the supervisor) for graceful worker replacement tests. Prefer them over hand-rolled `subprocess` plumbing.
- `qa/http_backend.py` is the plaintext recording HTTP back end used by `qa/357-Proxy-Chunked.py`; `qa/tls_backend.py` is its TLS counterpart, and `qa/fcgi_backend.py` is the raw FastCGI recording back end (plaintext or TLS upstream) used by `qa/401`-`qa/406` (record framing, response validation, backpressure, environment limits, upstream TLS). All are listed in `qa/Makefile.am` `EXTRA_DIST`, along with the other test helper modules.
- For manual checks, install into a temporary prefix and run a minimal config; use `server!module_dir` and `server!module_deps` points matching that install. For protocol tests, check boundary values, over-limit/cumulative sizes, split reads, truncated bodies/EOF, and worker liveness with a follow-up request. Raw-socket tests should use `TestBase.OpenSocket()` and guard SSL with `Precondition()` when half-close/EOF semantics are plain-socket specific. Some failure modes are bitness-specific (32-bit pointer/size wraparound); a 64-bit build alone does not prove them — validate arithmetic or use a 32-bit environment. Tests that send malformed protocol framing, inspect origin-side headers or rely on an origin-only parser set `proxy_suitable = False` so the QA proxy (`-P`) cannot mask the origin's behaviour; ordinary request tests can stay proxy-suitable.
- Server wrappers live in `qa/wrappers.py`.  The runner's `-v` option installs a Valgrind wrapper that applies to the shared server and to `LocalServer`/`LocalSupervisor` private workers; `/tmp`-style wrapper logs are per PID, parsed at shutdown, and errors raise `WrapperError` (the temporary directory is retained for inspection).  Valgrind must receive the real binary: `resolve_program()` resolves libtool shell wrappers to `.libs/<program>` and supplies the matching `LD_LIBRARY_PATH`/`DYLD_LIBRARY_PATH`; do not wrap the shell wrapper itself.  `LocalSupervisor` creates a private wrapper shim so the launcher still finds its worker while only the worker is instrumented.  Tests that assert wall-clock timing set `wrapper_sensitive = True` and are reported as `Skipped (wrapper)` when a wrapper is active.  Valgrind runs with `--child-silent-after-fork=yes`; without it, CGI forks leave header-only child logs with no `ERROR SUMMARY` and the parser cannot tell them apart from a truncated log.
- `qa/tools/stability.py` is an opt-in stability tool separate from the numbered tests (do not place tools beside `NNN-*.py`).  It uses the QA helpers, supports scenarios `http`, `chunked`, `tls`, `failures`, `reload`, `proxy`, `scgi`, and samples `/proc` resource growth after warm-up on Linux.  On OpenSSL builds with the `openssl` CLI available `make stress` builds the SSL fixtures and runs all scenarios; without OpenSSL (or without the CLI) it selects the non-TLS scenarios and `test-ssl` reports a clear skip.  `make check`/`test-tools` run the short tool self-tests `qa/tools/test_stability.py` and `qa/tools/test_build.py` (configure option, beta version, static-module selection and public-header checks); tool self-tests live under `qa/tools/`, not in the numbered functional bench.  Keep `doc/dev_qa.txt`, `qa/Makefile.am` `EXTRA_DIST`, and this note in sync when changing the tools.
- `po/Makefile.am` visits `po/admin` only with `NLS_ENABLED`. With gettext installed, verify `make distcheck DISTCHECK_CONFIGURE_FLAGS=--enable-nls` against the read-only distribution tree. Build the selected `CATALOGS` from the shipped `.po` files in the build directory. The old `stamp-po` dependency regenerated the template, rewrote translations and broke out-of-tree builds. Only `make update-po` should refresh translation sources.

## Runtime architecture and invariants

- Config keys are `!`-separated paths; `vserver!N!rule!M` rules are evaluated by `rule_list.c`/rule modules. `post_max_len` is a vserver setting; the `Content-Length` check happens in `connection.c:cherokee_connection_get_request()` after vhost resolution, and chunked bodies enforce the same limit in `post.c:process_chunk()` using `post->max_len` and `post->chunked.processed`. Semantics: `> limit` is 413, equal is allowed, `<= 0` disables the limit.
- Handler callbacks and the thread state machine:
  - Most POST-consuming handlers implement `read_post` and are driven from `thread.c` `phase_reading_post`; error returns there normally become `http_internal_error` unless `conn->post.too_large` is set, which maps to 413.
  - `handler_proxy` reads the client body from inside `send_post()` during proxy handler init and retries upstream errors; it must check `post->too_large` before its retry/reconnect logic or limit errors turn into upstream retries/502s. For a chunked request body (`post.has_info` and `post_enc_chunked`), `build_request()` emits a single `Transfer-Encoding: chunked` and sets `post->chunked.retransmit = true` so the raw chunk frames are forwarded; regular bodies keep the `Content-Length` path. The copied client headers skip the client's own `Transfer-Encoding:`/`Content-Length:` lines, so no duplicate or conflicting framing headers are forwarded. Only buffered bodies (`do_buf_sent`) are replayed on retry; bodies promoted to non-buffered mode fail the retry with 502.
  - SCGI/uWSGI set `http_bad_gateway`, admin sets `http_bad_request` on post errors, but the thread mapping based on `post->too_large` overrides those with 413.
- Per-request state must be reset for keep-alive reuse: `cherokee_post_clean()`/`cherokee_connection_clean()` reset post fields and buffers; new per-request fields in `cherokee_post_t` belong in `cherokee_post_init()` and `cherokee_post_clean()`.
- `process_chunk()` (chunked decoder) invariants: parse a bounded hex chunk-size field with at least one digit (at most `sizeof(unsigned long) * 2` digits) and validate the CRLF after it, after chunk data (bounds-check first: `remaining >= 2` and `content_size <= remaining - 2`), and after the terminal zero-size chunk (require both terminator bytes before setting `post->chunked.last`; incomplete input waits for more data). Reject an empty size field before calling `strtoul()`: a zero-digit parse returns 0 with `errno` unchanged on glibc but `EINVAL` on macOS/BSD, so the result is platform-dependent otherwise. Preserve incomplete chunk-size lines, data and terminators across reads by trimming only the already-processed prefix (never discard or advance past unread tail bytes), count decoded payload in `post->chunked.processed`, enforce `post->max_len` before copying a chunk, reject oversized declared chunk sizes early with `post->too_large`, and propagate allocation/copy failures. Terminal `0` chunks carry no payload and must remain accepted. When `post->chunked.retransmit` is set, copy the raw chunk frames to the output and emit exactly `"0\r\n\r\n"` for the terminal chunk. Reset `chunked.last`, `processed` and `retransmit` in both `cherokee_post_init()` and `cherokee_post_clean()`.
- Server-generated redirects populate `conn->redirect` and are written only by `build_response_header_location()` (`connection.c`), which percent-encodes every control byte (`c < 0x20` or `c == 0x7f`) as uppercase `%XX`, leaves all other bytes untouched and ends the header with CRLF. Do not add another raw `Location:` write for redirect paths; the proxy `out_rewrite_request` rewrite of an upstream `Location:` header is a separate path.
- `handler_dirlist.c`: `build_public_path()` builds the raw public path in a local `CHEROKEE_BUF_INIT` buffer and inserts it into the theme with `cherokee_buffer_add_escape_html()`; handle an empty raw path before the escape helper (it rejects unallocated buffers), check every `cherokee_buffer_add*` result and clean the local buffer on every return. In `cherokee_handler_dirlist_step()`, advance `dhdl->phase` after a successful header render and before the size-based early return; otherwise a header larger than `DEFAULT_READ_SIZE` repeats forever. Do not advance the phase on a render error.
- `gen_evhost.c`: `_render_document_root()` returns `ret_not_found` when `conn->host` is empty, before rendering host-based template tokens; `cherokee_connection_build_local_directory()` then cleans `local_directory` and falls back to the virtual server's default document root. `add_domain_md5()` releases the duplicated host buffer with `cherokee_buffer_free()` (not `cherokee_buffer_mrproper()`, which frees only its contents) on both the MD5 error and success paths and propagates add errors.
- `validator_ldap.c` handle/DN ownership: initialize `ldap->conn` to NULL; `cherokee_validator_ldap_check()` clears `ldap->conn` immediately after `ldap_unbind_s()` (before checking the result) so `cherokee_validator_ldap_free()` cannot unbind it twice; `validate_dn()` unbinds its temporary handle on success and error; `ldap_get_dn()` results are freed with `ldap_memfree()` on both outcomes; `cherokee_validator_ldap_free()` calls `cherokee_validator_free_base()` so the validator object and its buffers are released.
- `cherokee_validator_parse_digest()` (`validator.c`): every loop path must break or advance past the entry's following comma; never evaluate `comma + 1` when `comma` is NULL. A known key without `=` restores the saved comma and advances (or breaks at the last entry), and temporary NUL-termination is restored before reuse. Buffer-add failures propagate through the cleanup path.
- Information source spawning (`source_interpreter.c`, `services-client.c`, `services-server.c`): `source!N!interpreter` is parsed into argv at configuration load using the deterministic lexer in `source_interpreter.c`; it supports single quotes, double quotes (escaping only `"` and `\`) and backslash escapes, rejects unquoted shell metacharacters/control characters/unclosed quotes/`NAME=value` first tokens, and has no shell fallback. Executable resolution applies `source!N!chroot` and effective PATH (`source!N!env!PATH`, inherited PATH, or `/usr/local/bin:/usr/bin:/bin`) and stores the in-jail path; local and services spawns use the same chdir/chroot then user/group order and direct `execv`/`execve`. The services spawn request carries executable plus argv with bounded decoding, `SERVICES_MAX_ARGC` (256), and the 4096-byte datagram limit (`SERVICES_MESSAGE_MAX_SIZE`); do not raise it without reworking the socketpair/recv path. CGI spawner execution deliberately preserves `/bin/sh -c "exec <path>"` by sending an explicit `/bin/sh` argv from `handler_cgi.c`; only interpreter sources are direct. Admin must quote generated arguments with `cherokee_source_interpreter_quote_arg()` and the matching Python `quote_command_arg()`/`parse_command_line()` in `admin/util.py`; keep both grammars aligned. QA tests 394-396 cover argv execution, validation and CGI spawner compatibility.
- `handler_secdownload` (`handler_secdownload.c`): signed URLs carry a `secdownload=<expires>.<hex>` query token, HMAC-SHA512 over `secdownload-v1\nGET\n<expires>\n<full path>` (HEAD shares the GET signature; OPTIONS is answered unsigned; other methods are 405). The canonical path is the full URL path: when a custom rule `document_root` makes connection setup strip the matched `web_directory` prefix from `conn->request`, prepend `conn->web_directory` again. Missing/duplicate/malformed tokens answer 404, a MAC mismatch or expiry beyond `max_lifetime` answers 403, and expired tokens answer 410. Keep `max_lifetime` parsing overflow-safe on 32-bit `unsigned long`; empty `secret`/`secret_previous` checks are defensive because the config reader rejects empty values. The old MD5 path-prefix URLs and `timeout` key are gone. Front-line cache lookup runs before handlers, so signed rules must set `flcache = forbid` (documented in the handler manual). Tests 203-205 and 388-393 use `qa/secdownload_helpers.py`.
- `handler_common` depends on `file` and `dirlist`; static builds need those module sources plus `common.deps`/other `.deps` wiring.
- HSTS redirects and rules flagged `only_secure` answer plain HTTP with `308 Permanent Redirect` to the HTTPS URL (`build_https_redirect()` in `connection.c`). The port comes from `cherokee_bind_get_tls_port()`, which prefers the TLS bind on the request's interface and falls back to the first TLS bind (no port when the server has no TLS listener). Error-handler responses close the connection (`setup_error_handler` clears keepalive when the handler has no Content-Length support), so a redirect of a POST with an unread body never desynchronises a keep-alive stream. `hsts!max_age` is parsed strictly in `virtual_server.c`; `hsts!preload` adds the preload directive.
- TLS policy lives in `cryptor.c`/`cryptor_libssl.c`. Protocol versions and TLS 1.3 cipher suites are server-wide (`server!tls!protocol!TLSv1_3`, `server!tls!ciphersuites`), as are key-exchange groups, OpenSSL providers and the OpenSSL security level (`server!tls!groups`, `server!tls!providers`, `server!tls!security_level`); defaults allow TLS 1.2/1.3 only and disable SSLv2/v3, and leave groups/providers/security level at the TLS library defaults. `groups` and `security_level` are validated in `_configure()` and applied to every vserver and upstream client `SSL_CTX`; on libraries without the API they are a configuration error. `providers` is parsed, shape-checked (`CRYPTOR_PROVIDERS_MAX` = 16 names, up to 64 printable non-space bytes each, no empty names or paths) and loaded with `OSSL_PROVIDER_load(NULL, name)` in `_configure()` **before** `validate_groups()` and before any `SSL_CTX` exists, because a provider changes which groups/algorithms the probe context can see; handles (unique names only) live NULL-terminated on the cryptor object and are unloaded in `_free()`, a failed load is fatal (`CHEROKEE_ERROR_SSL_PROVIDER`), and the key is rejected with `CHEROKEE_ERROR_SSL_PROVIDER_UNSUPPORTED` where `CRYPTOR_HAS_PROVIDER` is 0 (i.e. not OpenSSL 3.0+; LibreSSL has no provider API). No module-path key exists: the system `openssl.cnf`/`OPENSSL_MODULES` decides paths. `_configure()` runs before daemonize/chroot/setuid, so a provider module must be reachable in the host filesystem at startup; `-t` also loads configured providers during config validation. Per-vserver `ssl_protocol`/`ssl_ciphersuites` keys must not be added: OpenSSL selects the version and TLS 1.3 suite before the SNI callback runs; per-vserver group, provider or security-level keys are not supported either. Per-vserver cipher lists, verification mode and verification depth are re-applied in `cherokee_cryptor_libssl_find_vserver()`. DH: default automatic selection calls `SSL_CTX_set_dh_auto()` on OpenSSL 1.1+ (legacy callback on older OpenSSL/LibreSSL); explicit `ssl_dh_length` 2048/4096 use configured `server!tls!dh_param*` PEM files or embedded parameters on OpenSSL 1.0.x/1.1.x and LibreSSL, while OpenSSL 3.0+ compiles out the embedded sets and deprecated `DH_*`/`SSL_CTX_set_tmp_dh*` calls and installs EVP_PKEY parameters with `SSL_CTX_set0_tmp_dh_pkey()` (reading configured PEMs with `PEM_read_bio_Parameters()` and using the ffdhe2048/ffdhe4096 groups when none is set). `OPENSSL_NO_DH` builds compile out all DH code and reject configured `dh_param*` files and explicit `ssl_dh_length` 2048/4096 at startup; 512/1024 still warn and fall back to automatic selection.
- LibreSSL compatibility in `cryptor_libssl.c`: enable `CRYPTOR_HAS_TLS13` when `LIBRESSL_HAS_TLS1_3` is defined (LibreSSL 3.4+ declares and implements `SSL_CTX_set_ciphersuites`); the manual upstream client session cache uses `SSL_SESSION_dup()` only on LibreSSL 4.3 and newer (older builds keep the library's internal cache) and skips `SSL_SESSION_is_resumable()` on LibreSSL because it always returns 0; LibreSSL sends no TLS 1.3 session tickets. `_verify_depth()` adds one on LibreSSL because its chain depth includes the leaf. Controlled handshake shutdown (0/`SSL_ERROR_ZERO_RETURN`) is logged as a handshake `eof` failure. On macOS, tests that run the `cherokee` launcher (`LocalSupervisor`, test 349) need the build installed to the configured prefix, because the launcher's worker version check goes through a shell that does not inherit `DYLD_LIBRARY_PATH`.
- TLS socket methods report the poll direction required after WANT_READ/WANT_WRITE through `cherokee_socket_t.blocking`; the thread loop applies it with `conn_set_mode_from_socket()`. Failed handshakes and shutdown paths rely on this; keep the generic cryptor read/write/shutdown signatures in sync across `cryptor.h`, `cryptor.c`, `socket.c`, `cryptor_libssl.c` and `thread.c`. `phase_shutdown` skips its FD check unless `conn_op_tls_shutdown_wait` is set, so when `SSL_shutdown` returns WANT_READ/WRITE set that option and the poll mode before continuing.
- Worker threads must stay joinable; `cherokee_thread_wait_end()` joins and marks the thread with the `joined` flag so the graceful-restart path and server cleanup can both call it safely. Do not self-detach worker threads or free thread state before the join completes.
- Client-side TLS (`cryptor_client*`) is configured per source by `cherokee_source_init_tls()` from the `source!N!tls*` keys, verifies the upstream by default (`SSL_VERIFY_PEER` plus host name/IP via `X509_VERIFY_PARAM`), offers ALPN `http/1.1` and caches one session per source; the client `SSL_CTX` disables OpenSSL's internal session store so repeated handshakes do not grow the worker without bound. Encrypted upstream client keys are refused there (no password source, no TTY prompt). `downloader.c` carries no TLS path.
- ALPN is HTTP/1.1 only, installed on every server context (`SSL_CTX_set_alpn_select_cb()` in `_vserver_new()`), with a `no_application_protocol` alert when the client offers ALPN without `http/1.1`. There is no config key; keep the offer identical across contexts so an SNI switch cannot change it, and do not advertise `h2` before an HTTP/2 handler exists.
- TLS session ticket keys (`cryptor_libssl.c`: `server!tls!ticket_key_file`, `ticket_key_generate`, `session_timeout`) are server-wide because OpenSSL builds TLS 1.3 tickets and reads the session timeout from `s->session_ctx`, which `SSL_set_SSL_CTX()` (SNI) does not change. Only settings are parsed in `_configure()`; the file is read or atomically created (temp 0600 + `link()`, never overwrite) once on the first `_vserver_new()` (after daemonize, before chroot/setuid); `-t` must not touch it. Query the key length with `SSL_CTX_get_tlsext_ticket_keys(ctx, NULL, 0)` (48 bytes on OpenSSL <= 3.1/LibreSSL, 80 on OpenSSL >= 3.2). A configured invalid file fails startup; keep ticket key bytes out of logs.
- TLS certificate and key lifecycle (`cryptor_libssl.c`: `_vserver_new()`). Server contexts install `no_passphrase_cb()` immediately: OpenSSL must never prompt on a terminal. An encrypted `ssl_certificate_key_file` needs `vserver!N!ssl_certificate_key_password_file`, a single-line regular file with no group/other bits (rejected, not warned; opened `O_NONBLOCK` then `fstat`, bounded, no NUL, optional trailing CRLF). The passphrase is read before chroot/setuid into a stack buffer, exposed through `key_password_cb()` only during `SSL_CTX_use_PrivateKey_file()`, then the callback resets to `no_passphrase_cb()` and the buffer is cleansed; never store or log it. A failing encrypted key with no password file logs `SSL_KEY_PASSWORD_NEEDED`; wrong passwords log the generic key error. There is deliberately no environment or inline password source. `warn_key_file_permissions()` warns (does not fail) for group/world readable server and client key files; `log_vserver_certificate_warnings()` logs expired, not-yet-valid, expiring-soon (30 days), missing-intermediate and invalid-intermediate warnings after the key loads, all non-fatal. All of this is backend-local: config parsing stays in `virtual_server.c` (data only), no OpenSSL types leak out of the plugin.
- `tls_group` (`conn->tls.group`, filled by `fill_tls_group()` in `cryptor_libssl.c`) follows the same lifecycle as the other `conn->tls.*` buffers: initialised in `cherokee_connection_new()`, cleaned in `connection_tls_clean()` on connection recycle (keep-alive reuse must not leak a stale group) and freed in `cherokee_connection_mrproper()`. It is reported in `connection_info` (`tls_group`, appended last in the installed `cherokee_connection_info_t`), the server-info/admin JSON and the `${tls_group}` log token. `SSL_get0_group_name()` is used on OpenSSL 3.2+ because it is the only API that names groups without an NID (the hybrid PQC groups); OpenSSL 3.0/3.1 fall back to `SSL_get_negotiated_group()` + `OBJ_nid2sn()`; older OpenSSL and LibreSSL leave it empty (never guess from the cipher). `prime256v1`/`secp384r1`/`secp521r1` are normalised to `P-256`/`P-384`/`P-521`, the `server!tls!groups` spelling; all other names pass through verbatim.
- TLS certificate reload is worker replacement, not an in-place `SSL_CTX` swap: SIGHUP to the `cherokee` launcher starts a new worker that re-reads config, certificates, keys, CA lists and ticket keys (including the password file) before chroot/setuid while the old worker drains in-flight connections on its old contexts. A standalone `cherokee-worker` exits on SIGHUP and relies on its supervisor to restart it. Do not add ad hoc context swapping or signal handling inside the libssl plugin; a graceful restart test needs `LocalSupervisor`.
- OCSP stapling (`ocsp.c`) runs from the server main loop tick, never from a thread or an fdpoll: nonblocking fetch, `cherokee_server_fdwatch_msecs()` caps the loop sleep while a fetch is in flight, and the TLS status callback only copies the cached DER under a `CHEROKEE_MUTEX` into an `OPENSSL_malloc` buffer (the `SSL` object takes ownership). No I/O or DNS in the callback; no valid staple means `SSL_TLSEXT_ERR_NOACK`. DNS resolves at startup and is re-resolved at most every 300 s after a failed fetch. The same code path must work with and without pthreads.
- FastCGI request framing (`handler_fcgi.c`): `build_header()` emits the empty `FCGI_STDIN` terminator only when there is no body (`!post.has_info` or a regular body with length 0) and records it in `stdin_finished`; chunked and regular bodies are streamed decoded by `send_post()` (never `retransmit`, never `CONTENT_TRANSFER_ENCODING`) and end with exactly one empty `FCGI_STDIN` record. `send_post()` adds the record header placeholder only when `cherokee_post_read()` produced body bytes or the body finished; an incomplete chunk read drops it and returns `ret_eagain`, so a zero-filled record is never sent. `stdin_finished` only suppresses `send_post()` once `write_buffer` is empty: a partial/EAGAIN write of the final body plus terminal STDIN record must stay in the write phase and drain on backend polling retries. `set_env_pair()` reserves header plus length prefixes plus key and value with `cherokee_buffer_ensure_addlen`, checks every buffer result through `cgi->env_error`, rejects parameters larger than `FCGI_MAX_LENGTH`, and `fixup_padding()` bounds-checks its header offset before writing padding. `SCRIPT_FILENAME` is the executable when known, otherwise document root plus request (including when `check_file = 0`), and the automatic value is skipped when a configured `env!SCRIPT_FILENAME` exists.
- Shared CGI base (`handler_cgi_base.c`): read callbacks set `got_eof` at stream end and may set `got_error`; FastCGI sets `got_end_request` only after an 8-byte `FCGI_END_REQUEST` with request id 1 and `FCGI_REQUEST_COMPLETE`, and treats backend EOF without it as an error (502 before headers, close after). `add_headers()` enforces `MAX_HEADER_LEN`, strictly parses status lines (bounds-checked) and `Content-Length` (invalid, negative, overflowing or conflicting values get 502), propagates buffer errors, and on failure after copying backend headers clears `header_buffer`, `conn->redirect`, `xsendfile` and response option bits so a generated 502 cannot reflect malformed upstream headers. `step()` counts emitted body bytes in `body_sent` and, when `hsupport_length` is set, refuses to emit past `content_length`, clears `conn->keepalive` on a short body at EOF, and never reuses the client connection after a mismatch; `got_error` returns `ret_error` (closing the client once headers are out). `thread.c` preserves an existing 5xx code (such as the 502 set by CGI/FastCGI upstream failures) in `phase_reading_post` and `phase_add_headers` instead of overwriting it with 500.
- FastCGI backend I/O and diagnostics: every path that leaves bytes unsent to the backend or gets `ret_eagain` from the backend socket deactivates to polling on the backend fd with the direction from `socket.blocking` (falling back to write/read; clear it after use) so client and backend wakeups do not stall. `process_package()` validates record version/type/request id, requires an 8-byte `END_REQUEST`, rejects non-complete protocol status, logs non-zero app status, stops at `END_REQUEST` ignoring trailing records, logs STDERR through a bounded sanitized NUL-terminated buffer, and only reads `SOURCE_INT(...)->debug` when the source type is `source_interpreter`.
- Front-line cache lookup (`avl_flcache.c`) is a single locked AVL walk: `cmp_encoding(..., skip_identity=true)` rejects unencoded nodes while searching for an encoded variant that matches `Accept-Encoding`, and `cherokee_avl_flcache_get()` remembers the first matching identity node as a fallback.  Do not restore the old immediate match for an unencoded node, which could serve the uncompressed cached entry while a compressed variant exists.  The node-to-node encoding ordering used by tree insertion stays unchanged.
- The kqueue fd-poll backend caches readiness in `fdevents[]`. `_watch()` must discard the previous watch's event bits even when `kevent()` returns 0 (timeout); otherwise polling connections are reactivated on stale readiness and their timeouts are continuously refreshed. `event_fds` tracks the last watch's fds so this clear is O(events), not a full `system_nfiles` memset.

## Streaming handler

- `cherokee/handler_streaming.c` is a media-aware wrapper over the
  `file` handler; `cherokee/media.c` owns probing, the probe cache and
  keyframe seek mapping. The design reference is `doc/dev_streaming.txt`.
- Probe and seek use a custom `pread()` AVIO over the handler's open
  `fd` with a private position; the probe AVIO must never `lseek()` or
  `dup()` the serving fd (the handler does `lseek()` once when starting a
  `?t=` or nonzero Range response). Demuxers are restricted to
  `mov,matroska,ogg,mp3,flac,wav,aac`, nested protocols are denied,
  `enable_drefs=0`, and probesize, analyzeduration and stream count are
  capped. No path string goes to FFmpeg.
- Streaming sets `fhdl->bypass_iocache`, and the file handler then opens
  the fd and derives `fhdl->info` from `fstat()` on it before ETag,
  conditional, Range and header decisions. That keeps the headers,
  `range_end` and media identity from the same open file description; do
  not reintroduce a path `stat()`/open mismatch.
- The probe cache is a mutex-protected LRU of value copies (512 entries,
  4 MiB) keyed by `(dev, ino, size, mtime seconds)`. Positive and
  negative results share the cache; `cherokee_media_probe()` returns
  `ret_ok` with `probed == false` for a cached negative result. FFmpeg
  calls never run under the cache lock; concurrent cold misses may
  duplicate one bounded probe.
- HTTP rules: a valid `Range` header wins over `?t=`; `?t=` uses a
  strict decimal seconds parser (malformed is 400, past duration or
  unmappable is 416), `OPTIONS`/304/plain `HEAD` never probe, and
  `HEAD ?t=` computes headers from the probe without a body. Media
  responses set `hsupport_no_encoding` and stay identity. Streaming
  always sets `fhdl->bypass_iocache` and sets `disable_sendfile` when
  `rate` or `?t=` is active; `rate = 0` without `?t=` keeps the normal
  file/sendfile path.
- Range parsing follows RFC 9110 and common server behaviour: the
  `bytes=` unit match is case-insensitive; an unsupported unit, a
  malformed specifier, or a multi-range header is ignored (200 full
  body); empty list elements (e.g. a trailing comma) are ignored so a
  single remaining range still answers 206; suffix length 0 is a valid
  but unsatisfiable specifier (416 `Content-Range: bytes */size`); a
  suffix longer than the file selects the whole representation (206).
  A 416 is only raised by the handler after the file size is known, so
  its `Content-Range` complete length is always the representation size;
  `cherokee_connection_parse_range()` never sets 416 itself.
- Shaping config: `rate` (boolean), `rate_factor` (1.0-10.0, default
  1.1), `rate_boost` (0-600 seconds of media, default 5, 0 means no
  burst), `rate_cap` (0..INT_MAX bits/s, default 0). Invalid values use
  the appended `CHEROKEE_ERROR_HANDLER_STREAMING_*` IDs and abort
  configuration. Pacing is a `uint64_t` token bucket with overflow-safe
  split multiply/divide; when tokens are insufficient the handler sets
  `conn->limit_blocked_until` and returns `ret_eagain` without sleeping a
  worker thread, letting the thread limiter retire and re-inject it.
  `cherokee_thread_inject_active_connection()` and the retirement path
  refresh the connection timeout so waiting is not treated as idle.
- The streaming QA suite is tests 360-364 plus `qa/media_helpers.py`.
  Fixtures need the `ffmpeg`/`ffprobe` CLI and skip cleanly when it or the
  streaming plugin is missing. Pacing tests use a one-thread private
  worker, set `wrapper_sensitive = True` and `proxy_suitable = False`.

## C style and buffer rules

- Follow local C style: tabs with 8-column indentation, declarations near top of block, `ret_t` returns (`ret_ok == 0`; errors negative such as `ret_nomem`, `ret_error`), `unlikely()`/`likely()` for branch hints, early returns on errors, `TRACE(ENTRIES, ...)` for optional tracing, and `SHOULDNT_HAPPEN`/`RET_UNKNOWN` conventions.
- `cherokee_buffer_t` (`buffer.h`) tracks `size` and `len` as `cuint_t` (32-bit unsigned). Treat all size arithmetic as overflow-prone: prefer subtraction/remaining-byte checks over `ptr + untrusted_size`, cap untrusted lengths, and check every `cherokee_buffer_add*`, `ensure_size`, `ensure_addlen` and allocation helper return. Allocation helpers (`realloc_inc_bufsize`, `realloc_new_bufsize`, `ensure_size`, `ensure_addlen`) enforce `UINT_MAX` bounds; keep new callers overflow-safe too.
- `cherokee_buffer_add_escape_html()` appends the HTML-escaped source (`< > & " ' #`). It returns `ret_error` and appends nothing when the source is unallocated or contains an embedded `\0`, so callers must check the result: for untrusted fragments (error pages, dirlist names) omit the fragment rather than reflect raw bytes; for generated text (`error_log.c`) fall back to placeholder text. Its `strpbrk()` fast path must test the same character set the escape loops rewrite.
- `CHEROKEE_NEW_STRUCT` allocates with `malloc` and does not zero the struct; initialize every field explicitly in the `*_new()` function (including enum defaults). Otherwise behavior depends on the allocator: glibc leaves stale bytes where macOS often returned zeros.
- `cherokee_atoi()`/`cherokee_atou()` reject strings with no numeric conversion (`endptr == str`). `strtol()` sets `errno = EINVAL` for that case on macOS/BSD but not glibc, so never rely on `errno` alone to validate numeric config values.
- Flags shared with signal handlers or between worker threads use `CHEROKEE_ATOMIC_LOAD`/`CHEROKEE_ATOMIC_STORE` (`common-internal.h`): `wanna_exit`, `wanna_reinit`, `thd->exit`, `srv->keepalive`/`keepalive_max` and the services `_fd`.  Do not add non-atomic writes to them.
- `cherokee_bogonow_now`/`cherokee_bogonow_msec` are deliberately plain `volatile` time approximations; ThreadSanitizer flags their lock-free reads, but protecting them is not worth the request-path cost.  Time structs and strings remain under the bogotime rwlock.
- Do not assume 32-bit/64-bit equivalence for pointer arithmetic, `size_t`, `unsigned long` (`strtoul` width) or struct field truncation. Use explicit casts and range checks.
- Security-sensitive changes: keep commits focused with neutral messages, avoid confidential report details in repository history until coordinated publication allows it, and add regression tests for every changed behavior (or state clearly why a branch cannot be tested automatically, e.g. allocation-failure injection).

## Commit messages

A complete commit message is a hard requirement for every commit, including small fixes and documentation updates. Subject-only commits are not acceptable.

- The subject line is one imperative sentence, at most 72 characters, with no trailing period.
- Leave a blank line, then write one or more body paragraphs wrapped near 72 columns.
- The body must explain, in this order or equivalently:
  - the observed problem, failure mode, or motivation;
  - the root cause if one was identified;
  - what changed, why this design or behaviour was chosen, and any tradeoffs or limits;
  - how the change was validated, including tests run and any branches that could not be tested automatically.
- Keep one logical change per commit. Fold review refinements into the original commit instead of appending one-line follow-ups.
- Credit contributors with standard git trailers in a final trailer
  block separated from the body by a blank line, one trailer per line:
  - `Reported-by: Name <email>` for people who reported the issue or
    supplied reproduction and analysis. Include a requested GitHub
    handle in parentheses, for example
    `Reported-by: Weicheng Lin (@ct5ctl) <lin1079314004@gmail.com>`,
    and keep the order requested by the reporters. Omit the email form
    only when no address is known.
  - `Co-authored-by: Name <email>` for authors of a ported or adapted
    patch. Prefer a full name and email; when only a GitHub handle is
    known, use `Co-authored-by: Name (https://github.com/handle)`.
  - `Helped-by: Name <email>` for disclosure coordination when a report
    names a coordinator.
  - Do not use ad-hoc `Credit:` trailers; standard trailers are parsed
    by git and preserved by tooling.
- Do not put confidential advisory or coordination details, CVE
  identifiers or trigger details in repository history before
  publication is allowed. Add reporter or coordinator credit trailers
  only after the owner approves them.

## Response compression

- Encoder plugins live in `encoder_*.c` and implement `encode()`,
  optional `sync_flush()` and `flush()` on `cherokee_encoder_t`.
  `encode()` processes input with no flush and may legitimately emit
  zero bytes; `sync_flush()` flushes pending compressed data without
  ending the stream; `flush()` finishes the stream and is called once.
  `cherokee_encoder_t` now carries `sync_flush` and `sync_pending`
  (appended in 1.4.0; the soname was bumped, external encoder plugins
  must be rebuilt).
- `connection.c:cherokee_connection_step()` sets `sync_pending` when
  non-empty input is consumed and clears it only after a successful
  `sync_flush()` or `flush()`.  On handler `ret_eagain` it calls
  `sync_flush()` once with empty input, sends any bytes through the
  normal chunked path, and then stops calling it until more input is
  consumed.  Zero-output encode results are handled by a bounded handler
  loop; never return `ret_ok` with an empty non-final buffer or build a
  zero-size chunk frame.  `thread.c` also ignores empty non-final
  buffers.
- Codec framing: gzip uses zlib's gzip wrapper (`windowBits = 15 + 16`)
  with a persistent zero-initialized `gz_header` and `deflateSetHeader()`;
  deflate deliberately stays raw DEFLATE (`-15`) for wire
  compatibility.  Encoder cleanup calls `deflateEnd()` exactly once
  (`initialized`/`ended` flags), including early connection close and
  init failure.
- `handler.h` has `hsupport_no_encoding` for handlers that always emit
  identity (streaming sets it); `create_encoder()` checks it before
  negotiation.  Range requests (`Range: bytes=`) set
  `conn_op_cant_encoder` and bypass encoding so `handler_file` keeps
  `Content-Range`/`Content-Length`.
- `compression_level` accepts integers 0..9 or an empty/absent value for
  the encoder's internal default; it is validated in the encoder
  `_configure()` functions and invalid values fail configuration load.
  The bundled zlib 1.1.3 copy is gone; gzip/deflate link the system zlib
  >= 1.2.12 and are omitted with `--without-zlib`.
- See `doc/dev_compression.txt` for the full pipeline description,
  `qa/tools/compress_bench.py` for benchmarks and `doc/dev_qa.txt` for
  the QA preconditions/configuration rules.
- Accept-Encoding negotiation lives in `accept_encoding.c`: allocation-free,
  bounded parsing over all `Accept-Encoding` header lines (header.c keeps
  earlier occurrences in `extras` and exposes `cherokee_header_known_count`/
  `get_known_at`).  Last explicit duplicate wins, `*` applies only without an
  explicit entry, only `x-gzip` is an alias, malformed q/tokens fall back to
  identity.  `get_encoding()` in `connection.c` walks all rule encoders,
  skips forbid/unset, chooses highest q then `props->priority`
  (`br > zstd > gzip > deflate`), and otherwise leaves identity: it never
  returns 406 for an acceptable-encoding failure, matching nginx, Apache
  and Caddy.  Multiple `Accept-Encoding` field lines are combined for the
  negotiator, CGI `HTTP_ACCEPT_ENCODING` and header-rule matching via
  `cherokee_header_copy_known_all()`.
- `Vary: Accept-Encoding` is centralised in
  `connection_add_vary_accept_encoding()` (called after handler headers are
  collected in `connection_build_header()`, before flcache header copy);
  encoder plugins only emit `Content-Encoding`.  Eligibility: rule has an
  allowed encoder and response is body 2xx (200-207 except 204/205) or 304;
  skip 1xx/204/205/3xx/4xx/5xx, `hsupport_no_encoding`,
  `conn_op_cant_encoder`, Range/206 and no-encoder rules.  Merge existing
  Vary without duplicates (keep one Accept-Encoding token) and leave
  `Vary: *` untouched.  HEAD responses carry the same negotiated
  `Content-Encoding` as GET (no body is sent); 304 responses carry `Vary`
  but no `Content-Encoding` (RFC 9110 says not to generate extra
  representation metadata on 304).  205 Reset Content has no body, so it
  is excluded from encoding and chunked framing.
- Front-line cache lookup (`avl_flcache.c`) keeps tree ordering
  `(request, query_string, content_encoding)` and prunes an in-order
  traversal to the exact `(request, query_string)` group under one read
  lock, releasing it before I/O; each variant is scored with
  `cherokee_accept_encoding_quality()` plus coding priority, with the
  cached identity variant as fallback when no encoded variant is
  acceptable.  `Vary` is stored in the cached header for both identity
  and encoded variants.  The cache is volatile (per-worker memory +
  PID-scoped temp files removed at shutdown), so no format migration is
  needed; document that assumption if persistence is ever added.
- Optional encoder plugins: `encoder_brotli.c` (`libbrotlienc` >= 1.0.9,
  quality 0..11 default 5, lgwin 10..24 default 22, generic mode only,
  priority 100) and `encoder_zstd.c` (`libzstd` >= 1.4.0, level default
  3 validated with `ZSTD_minCLevel()`/`ZSTD_maxCLevel()`, priority 90).
  Configure options are `--with-brotli`/`--with-zstd` auto/yes/no/DIR;
  auto missing warns and disables, explicit failure errors.  Brotli has
  no compile-time version macro, so configure requires pkg-config
  metadata (`libbrotlienc.pc` >= 1.0.9, including under a DIR prefix) to
  enforce the floor; zlib/zstd use their header version macros.  Both
  use the encode/sync_flush/flush state machine and destroy their codec
  context on free/init failure.  Their QA tests gate on
  `HAVE_BROTLI`/`HAVE_ZSTD` plus decoder availability.
- `qa/tools/compress_bench.py` measures static HTTP/1.0, HTTP/1.1
  keep-alive follow-up, chunked CGI keep-alive, identity and concurrent
  cases with decoded body bytes, wire body bytes, CPU/wall/RSS and
  first-body latency; it detects dynamic and static encoder modules.
  `qa/tools/test_runner.py` checks that skipped tests do not contribute
  their `CONF` to the shared server.

## Post-quantum readiness QA

- Configure probes in `configure.ac` (substituted into `qa/conf.py`,
  additive and optional: a missing feature only skips tests):
  `TLS_PROVIDER_API` (link probe for `&OSSL_PROVIDER_load`, False when
  TLS is absent), `TLS_HYBRID_GROUP` (`AC_RUN_IFELSE` probe of a throwaway
  `SSL_CTX_set1_groups_list()`/`set1_curves_list()` trying
  `X25519MLKEM768`, `SecP256r1MLKEM768`, `SecP384r1MLKEM1024` in order;
  empty on failure or cross-compiling) and `TLS_MLDSA` (`AC_RUN_IFELSE`
  `EVP_PKEY_CTX_new_from_name(NULL, "ML-DSA-65", NULL)` keygen probe;
  False on failure or cross-compiling). All three are initialised before
  `--without-libssl` handling so the `qa/conf.py` entry is always a
  defined `False`/empty value.
- `qa/pqc_helpers.py` (in `qa/Makefile.am` `EXTRA_DIST`): capability
  helpers (`has_hybrid_group()`, `has_mldsa()`, `has_provider_api()`,
  `capabilities()`, `require()`), `make_mldsa_cert()` for an ML-DSA-65
  fixture through the CLI, `cert_signature_algorithm()`, and
  `s_client_pqc()`/`run_pqc_s_client()` which prefer a library-matched
  `openssl` CLI (`OPENSSL_BIN` is whatever was first on PATH at configure
  time, often an old LibreSSL on macOS).
- Tests: `398-TLS-Provider-Config.py` (`server!tls!providers`),
  `399-TLS-Hybrid-Group.py` (hybrid group pin, canonical `tls_group`
  reporting, legacy pin, unset-list acceptance) and
  `400-TLS-PQC-Certificate.py` (ML-DSA certificate end to end). They use
  `Precondition()` capability checks so they are reported as skipped on
  libraries without the feature, set `private_server = True` and
  `proxy_suitable = False`, and must keep using unique rule/vserver IDs.
  `LocalServer.wait_tls()` probes the first TLS bind (`_tls_port()`), not
  necessarily `port` when `binds=` mixes plain and TLS listeners.
