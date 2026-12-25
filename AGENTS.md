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

Cherokee is a C web server and framework built with autotools. Core code lives in `cherokee/`; the main processes are `cherokee` (launcher/tweak helper) and `cherokee-worker` (actual server), with `cherokee-admin` as a separate legacy Python 2 admin UI in `admin/`.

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

- Source builds use autotools: `autoconf` ≥ 2.71, `automake`, `libtool`, and the project macros in `m4/` (`aclocal -I m4`; `ACLOCAL_AMFLAGS = -I m4`). `./autogen.sh` handles bootstrapping, generates `po/admin/POTFILES.in`, runs configure, and requires **Python 3.8 or newer**.
- Build-time scripts and QA (`cherokee/errors.py`, `po/admin/generate_POTFILESin.py`, vendored `doc/build/asciidoc` 10.2.1, and `qa/`) are Python 3.8+. Cherokee-admin remains a legacy Python 2 component: configure detects an optional `ADMIN_PYTHON` (`--with-admin-python`), auto-disables admin with a warning if Python 2 is absent, and errors only when `--enable-admin` is explicit. Do not port admin incidentally.
- For C builds with newer clang/autoconf, add `-std=gnu11` to `CFLAGS` if `cherokee/common.h` conflicts with C23 `false`/`true` keywords. This is a toolchain workaround, not a source change.
- Useful configure flags: `--enable-internal-pcre`; `--prefix=/tmp/...`; `--enable-static-module=all` (self-contained worker without dynamic plugin loading); disable optional integrations not under test (`--disable-nls --disable-pam --without-ldap --without-mysql --without-geoip --without-ffmpeg --with-libssl=...`). `--with-python=/path` is the Python 3 option; `--with-admin-python=/path` selects Python 2 for admin. `configure.ac` version macros `cherokee_major/minor/micro_version` drive `PACKAGE_VERSION`, `VERSION`, `cherokee.pc`, `cherokee-config --version` and worker banners.
- Generated files (`configure`, `config.h`, `Makefile`, `Makefile.in`, `cherokee/errors*.h`, generated plugin loader files, docs HTML) are untracked build products; never commit them. `po/admin/*.po` version headers track the release version.
- Before committing: build, run the relevant QA tests or targeted raw protocol tests, run `git diff --check`, and ensure the tree is clean. Modern clang/OpenSSL 3 may emit deprecation warnings (legacy DH APIs, `readdir_r`); do not disable TLS to silence them. TLS smoke test = self-signed cert + `server!tls = libssl` + `vserver!1!ssl_certificate_*`, then HTTPS GET and POST.
- OpenSSL detection probes `CRYPTO_malloc`/`SSL_accept` and requires OpenSSL >= 1.0.1 (LibreSSL is accepted). `--with-libssl=DIR` applies include/library paths to every probe; an explicit request that cannot be satisfied fails configure, while the default `auto` builds without TLS with a warning. To build against Homebrew OpenSSL on macOS, pass `--with-libssl=/opt/homebrew/opt/openssl@3` (add its lib dir to `LDFLAGS` via rpath for running binaries).
- Dynamic plugin loading depends on `server!module_dir` (contains `libplugin_*.so`) and `server!module_deps` (contains `<mod>.deps`, installed under `share/cherokee/deps`). A wrong `module_deps` path causes misleading `dlopen ... symbol not found` errors (especially on macOS) because dependencies like `dirlist` are not loaded before `common`; check the `.deps` wiring before blaming linker flags.

## QA test bench

- The bench lives in `qa/`; `run-tests.py` and tests require Python 3.8+. `TestBase.reply` is raw `bytes`; requests, posts and expected strings are UTF-8 encoded at the wire boundary, while `file:` checks and binary tests use bytes directly. Fixture files are written in binary mode. Test files are named `NNN-Name.py`, subclass `TestBase`, and are registered in `qa/Makefile.am` under `EXTRA_DIST` (otherwise they are not packaged). `make test`/`test-ssl` invoke the runner with Python 3.
- **Critical config rule:** `qa/run-tests.py` concatenates the `CONF` blocks of every selected test into one server configuration sharing `vserver!1` and one document root. Every test must use globally unique:
  - rule IDs — convention `${testnum}0` (e.g. test `316` → `vserver!1!rule!3160`), directory match paths and files (e.g. `/cgi-bin316`);
  - vserver IDs and Host nicknames when defining its own vserver (`vserver!318`, `318_test`);
  - prepared directory/file names under the shared `www` root.
- Prefer `TestBase` fields (`self.request`, `self.post`, `self.expected_error`, `self.expected_content`, `self.forbidden_content`) so tests work in plain, SSL and proxy modes and match the bench conventions. Override `Run()` with raw sockets only for protocol cases the base cannot express (fragmentation, malformed framing, connection close); then consider SSL/proxy.
- Avoid PHP dependence for new tests: shell CGI scripts written via `self.WriteFile(..., 0o755, CGI_BASE)` and `cat` to echo request bodies are sufficient. Use Python 3 syntax and bytes literals for binary payloads. Embedded Python CGI/SCGI/FastCGI fixture scripts are launched with `look_for_python()`, which points at the Python 3 interpreter running the harness.
- A test that needs a server-wide setting of its own starts a private worker (see `qa/tls_helpers.py::LocalServer`) and sets `self.private_server = True`; it must not also set `self.conf`, since everything in `CONF` is concatenated into the shared server. The runner skips the shared server when no selected test needs it. `LocalServer` handles port allocation, temp dirs, startup-failure capture, graceful stop and restart-on-same-port; prefer it over hand-rolled `subprocess` plumbing.
- For manual checks, install into a temporary prefix and run a minimal config; use `server!module_dir` and `server!module_deps` points matching that install. For protocol tests, check boundary values, over-limit/cumulative sizes, split reads, truncated bodies/EOF, and worker liveness with a follow-up request. Raw-socket tests should use `TestBase.OpenSocket()` and guard SSL with `Precondition()` when half-close/EOF semantics are plain-socket specific. Some failure modes are bitness-specific (32-bit pointer/size wraparound); a 64-bit build alone does not prove them — validate arithmetic or use a 32-bit environment.
- Note that `po/Makefile.am` has `SUBDIRS = admin` conditional on `NLS_ENABLED`; `--disable-nls` skips the translation admin subtree cleanly.

## Runtime architecture and invariants

- Config keys are `!`-separated paths; `vserver!N!rule!M` rules are evaluated by `rule_list.c`/rule modules. `post_max_len` is a vserver setting; the `Content-Length` check happens in `connection.c:cherokee_connection_get_request()` after vhost resolution, and chunked bodies enforce the same limit in `post.c:process_chunk()` using `post->max_len` and `post->chunked.processed`. Semantics: `> limit` is 413, equal is allowed, `<= 0` disables the limit.
- Handler callbacks and the thread state machine:
  - Most POST-consuming handlers implement `read_post` and are driven from `thread.c` `phase_reading_post`; error returns there normally become `http_internal_error` unless `conn->post.too_large` is set, which maps to 413.
  - `handler_proxy` reads the client body from inside `send_post()` during proxy handler init and retries upstream errors; it must check `post->too_large` before its retry/reconnect logic or limit errors turn into upstream retries/502s.
  - SCGI/uWSGI set `http_bad_gateway`, admin sets `http_bad_request` on post errors, but the thread mapping based on `post->too_large` overrides those with 413.
- Per-request state must be reset for keep-alive reuse: `cherokee_post_clean()`/`cherokee_connection_clean()` reset post fields and buffers; new per-request fields in `cherokee_post_t` belong in `cherokee_post_init()` and `cherokee_post_clean()`.
- `process_chunk()` (chunked decoder) invariants: parse a bounded hex chunk-size field, validate CRLF, preserve incomplete chunk-size lines/data across reads by trimming only the already-processed prefix (do not discard buffered tail bytes), count decoded payload in `post->chunked.processed`, enforce `post->max_len` before copying a chunk, reject oversized declared chunk sizes early with `post->too_large`, and propagate allocation/copy failures. Terminal `0` chunks carry no payload and must remain accepted.
- `handler_common` depends on `file` and `dirlist`; static builds need those module sources plus `common.deps`/other `.deps` wiring.
- TLS policy lives in `cryptor.c`/`cryptor_libssl.c`. Protocol versions and TLS 1.3 cipher suites are server-wide (`server!tls!protocol!TLSv1_3`, `server!tls!ciphersuites`); defaults allow TLS 1.2/1.3 only and disable SSLv2/v3. Per-vserver `ssl_protocol`/`ssl_ciphersuites` keys must not be added: OpenSSL selects the version and TLS 1.3 suite before the SNI callback runs. Per-vserver cipher lists, verification mode and verification depth are re-applied in `cherokee_cryptor_libssl_find_vserver()`. Default DH uses OpenSSL automatic selection on 1.1+; 512/1024-bit parameters were removed.
- TLS socket methods report the poll direction required after WANT_READ/WANT_WRITE through `cherokee_socket_t.blocking`; the thread loop applies it with `conn_set_mode_from_socket()`. Failed handshakes and shutdown paths rely on this; keep the generic cryptor read/write/shutdown signatures in sync across `cryptor.h`, `cryptor.c`, `socket.c`, `cryptor_libssl.c` and `thread.c`. `phase_shutdown` skips its FD check unless `conn_op_tls_shutdown_wait` is set, so when `SSL_shutdown` returns WANT_READ/WRITE set that option and the poll mode before continuing.
- Worker threads must stay joinable; `cherokee_thread_wait_end()` joins and marks the thread with the `joined` flag so the graceful-restart path and server cleanup can both call it safely. Do not self-detach worker threads or free thread state before the join completes.
- Client-side TLS (`cryptor_client*`, `downloader.c`) is not used by upstream handlers yet and still sets `SSL_VERIFY_NONE`; do not enable it for proxy/backend use without implementing verification (see the offline TLS plan).
- The kqueue fd-poll backend caches readiness in `fdevents[]`. `_watch()` must discard the previous watch's event bits even when `kevent()` returns 0 (timeout); otherwise polling connections are reactivated on stale readiness and their timeouts are continuously refreshed. `event_fds` tracks the last watch's fds so this clear is O(events), not a full `system_nfiles` memset.

## C style and buffer rules

- Follow local C style: tabs with 8-column indentation, declarations near top of block, `ret_t` returns (`ret_ok == 0`; errors negative such as `ret_nomem`, `ret_error`), `unlikely()`/`likely()` for branch hints, early returns on errors, `TRACE(ENTRIES, ...)` for optional tracing, and `SHOULDNT_HAPPEN`/`RET_UNKNOWN` conventions.
- `cherokee_buffer_t` (`buffer.h`) tracks `size` and `len` as `cuint_t` (32-bit unsigned). Treat all size arithmetic as overflow-prone: prefer subtraction/remaining-byte checks over `ptr + untrusted_size`, cap untrusted lengths, and check every `cherokee_buffer_add*`, `ensure_size`, `ensure_addlen` and allocation helper return. Allocation helpers (`realloc_inc_bufsize`, `realloc_new_bufsize`, `ensure_size`, `ensure_addlen`) enforce `UINT_MAX` bounds; keep new callers overflow-safe too.
- Do not assume 32-bit/64-bit equivalence for pointer arithmetic, `size_t`, `unsigned long` (`strtoul` width) or struct field truncation. Use explicit casts and range checks.
- Security-sensitive changes: keep commits focused with neutral messages, avoid confidential report details in repository history until coordinated publication allows it, and add regression tests for every changed behavior (or state clearly why a branch cannot be tested automatically, e.g. allocation-failure injection).
