# Cherokee architecture and convention checklist (strict)

This is the checklist for lenses L3 (architecture) and L4 (coding standards). It is
a verification aid, not the source of truth: the authoritative documents are the
repository `AGENTS.md`, `doc/dev_code.txt`, `doc/dev_qa.txt`, and the surrounding
code. If this list and those documents disagree, they win — and this list should be
fixed.

## Sources of truth to read before judging

- `AGENTS.md` (repository root) — durable architecture invariants, subsystem traps,
  build/test recipes, C style and buffer rules, commit message rules.
- `doc/dev_code.txt` — code layout, request flow, buffer rules, modules.
- `doc/dev_qa.txt` — QA bench conventions, helpers, test registration.
- Workspace-level `AGENTS.md` (if present) — workflow, approval, and disclosure
  rules that apply in addition to the repository ones.
- The surrounding code for the subsystem being changed: its existing patterns are
  the convention.

## Architecture

- **Layering.** Core lives in `cherokee/` and builds into `libcherokee-base.la`,
  `libcherokee-client.la`, `libcherokee-server.la`. Feature backends are plugin
  modules (`libplugin_<name>.la`). Core code must not learn plugin internals;
  generic interfaces (`cryptor.h`, `handler.h`, `logger.h`, …) must not leak backend
  types (for example OpenSSL types); vserver config keys belong to the config
  owner (`virtual_server.c` parses vserver certificate, key, and OCSP keys into
  data fields; the TLS backend consumes those fields and parses only its own
  `server!tls` options; no OpenSSL types leave the plugin).
- **Plugin types and registration.** Plugin types are bits in
  `cherokee_plugin_type_t` (`plugin.h`). A module exports
  `cherokee_<name>_info` (built with `PLUGIN_INFO_*` macros) and
  `cherokee_plugin_<name>_init(loader)` (the empty-init macro for ordinary types).
  Static builds register the same info through `loader.autoconf.inc`
  (`add_static_entry` in `plugin_loader.c`).
- **Base objects.** A type is a `cherokee_module_t`-based struct with an explicit
  method table of function pointers, a `*_init_base()` that nulls/initialises it,
  and wrappers named `cherokee_<type>_<op>()` that check the method pointer before
  calling. Constructor/free conventions mirror the existing types.
- **Lifecycle order.** Configuration parsing, validation, startup, runtime and
  teardown happen in the order the subsystem documents; new steps are placed at
  the designed point, not where convenient. Shutdown ordering is part of the
  architecture (what outlives what is deliberate).
- **State ownership.** One owner per piece of state. Duplicated copies of state
  that already has an owner, or two sources of truth, are architecture findings.
- **Names.** No new symbol, type, file, config key, or plugin name that collides
  with or looks like an existing subsystem (for example the existing
  `services.h`/`cherokee_services_*` helper channel).
- **Public surface.** Installed headers (`libcherokeeinclude_HEADERS` in
  `cherokee/Makefile.am`) and plugin headers are a long-term contract. New public
  types/functions must be deliberate; internal symbols stay in non-installed
  headers.
- **Durable invariants.** Architecture facts recorded in `AGENTS.md` and
  `doc/dev_code.txt` (for example the TLS renewal model, the OCSP main-loop model,
  the thread/joinability rules, buffer ownership rules) bind the change. If the
  design changes one, the document is updated in the same change with the reason.

## Build and module registration

- New `.c`/`.h` files go into the right `SOURCES` list of the library in
  `cherokee/Makefile.am` (`libcherokee_base_la_SOURCES`,
  `libcherokee_client_la_SOURCES`, `libcherokee_server_la_SOURCES`). Automake
  distributes files listed in a `_SOURCES` or `_HEADERS` variable; files that no
  automake variable references (for example `#include`d `.c` files, `.deps`
  files, fixtures) need an entry in `EXTRA_DIST` or in a `*_dist` variable listed
  from it; `make distcheck` must still pass.
- New installed headers are added to `libcherokeeinclude_HEADERS`.
- A new plugin module needs all of: the name in the `modules` list in
  `configure.ac`, its dependency-based `sed` filter if optional, an
  `AM_CONDITIONAL(STATIC_<...>, grep ...)` line, per-module variable blocks in
  `cherokee/Makefile.am` named after the source-list prefix (`<prefix>`,
  `static_<prefix>_src`, `static_<prefix>_lib`, `static_<prefix>_flags`,
  `dynamic_<prefix>_lib`; the prefix is the source variable block such as
  `rule_directory`, `handler_file`, or `cryptor_libssl` and may differ from the
  module name), the plugin target (`libplugin_<name>.la`) in the appropriate
  `*_LTLIBRARIES`/plugin lists, and inclusion in the static/dynamic library
  variable assignments.
- Generated files (`configure`, `Makefile.in`, `Makefile`, `config.h`,
  `cherokee/errors*.h`, `loader.autoconf.*`, docs HTML) are never committed or
  hand-edited.
- Small helper scripts and generated headers keep their generator authoritative:
  `cherokee/errors.py` + `error_list.py` generate `errors.h` and `errors_defs.h`;
  do not edit the generated files.

## C style and idioms

- Tabs, 8-column indentation; for function definitions the return type is on its
  own line, the function name plus argument list starts at column 1 with a space
  before `(`, and the opening brace is on its own line; control statements keep
  the brace on the same line (`if (...) {`, `list_for_each (...) {`).
- Declarations at the top of the block; early return on error; `unlikely()` /
  `likely()` for branch hints where the tree uses them.
- Types: `ret_t` (`ret_ok == 0`; negative failures `ret_no_sys`, `ret_nomem`,
  `ret_deny`, `ret_error`; positive statuses `ret_eof`, `ret_eof_have_data`,
  `ret_not_found`, `ret_file_not_found`, `ret_eagain`, `ret_ok_and_sent`),
  `cuint_t`, `cint_t`, `cullong_t`, `cherokee_boolean_t` (`true`/`false`),
  `cherokee_buffer_t`, `cherokee_list_t`.
- `CHEROKEE_NEW_STRUCT` allocates with `malloc` and does not zero: initialise every
  field explicitly in the `*_new()` function, including enum defaults and method
  pointers left unset on purpose.
- Buffers and sizes: `cherokee_buffer_t` sizes and lengths are `cuint_t`. Treat size
  arithmetic as overflow-prone: prefer remaining-byte subtraction over
  `ptr + untrusted_size`, cap untrusted lengths, check every `cherokee_buffer_*`,
  `cherokee_buffer_ensure_size()`, `cherokee_buffer_ensure_addlen()` and
  allocation result.
- `cherokee_atoi()` / `cherokee_atou()` reject a string with no numeric conversion;
  `strtol()` sets `errno = EINVAL` for that case on macOS/BSD but not glibc, so
  never rely on `errno` alone for numeric config validation.
- Shared flags between threads or signal handlers use `CHEROKEE_ATOMIC_LOAD` /
  `CHEROKEE_ATOMIC_STORE` (relaxed load/store only; do not use them for refcounts or
  anything needing ordering). Mutexes use `CHEROKEE_MUTEX_*` and compile out under
  `--disable-pthread`; code paths must remain correct single-threaded.
- `TRACE(ENTRIES, ...)` for optional tracing; `SHOULDNT_HAPPEN` / `RET_UNKNOWN()`
  for impossible states; `UNUSED()` for intentionally unused parameters.
- Header conventions: `CHEROKEE_<NAME>_H` guard with `CHEROKEE_BEGIN_DECLS` /
  `CHEROKEE_END_DECLS`.
- No C99-only features the tree avoids; no debug leftovers, no dead code, no
  commented-out code; TODOs only with an owner and reason.

## Errors and logging

- All error messages use IDs defined in `cherokee/error_list.py` and generated into
  `cherokee/errors_defs.h`; unknown IDs fail the `errors.py` check.
- New entries go **at the end** of `error_list.py`: numeric IDs are assigned by
  position, so inserting mid-file renumbers every later error and breaks existing
  error numbering.
- Parameter count and types in the `title` must match every `LOG_ERROR` /
  `LOG_WARNING` / `LOG_CRITICAL` / `LOG_ERRNO` call site; the checker greps call
  sites and parameter counts.
- Choose severity deliberately (`LOG_CRITICAL` for startup-fatal, `LOG_ERROR` for
  runtime failures, `LOG_WARNING` for recoverable surprises); descriptions are
  written for an operator and match the actual behaviour.
- Set the `admin` hint field where the surrounding errors use it.
- Throttle repeated runtime failures; never log secrets (passphrases, key material,
  ticket keys).

## Config conventions

- Keys are `!`-separated paths in the config tree (`cherokee_config_node_*`
  helpers); nested children carry sub-options; the owning subsystem parses and
  validates its keys.
- Invalid or unknown values fail configuration loudly with an error ID, matching
  the existing parsers' pattern; strictness for new keys is expected, not optional
  ignoring.
- New keys that affect a subsystem are reflected in the operator docs and examples
  where that subsystem documents them.

## QA bench conventions

- Tests live in `qa/NNN-Name.py`, subclass `TestBase`, numbered with the next free
  number, and are registered in `qa/Makefile.am` under `EXTRA_DIST` (otherwise they
  are not packaged).
- The bench concatenates `CONF` blocks of selected tests into one shared server
  config: every test must use globally unique rule IDs (convention `${testnum}0`),
  vserver IDs / Host nicknames, and prepared file/directory names under the shared
  `www` root. A test needing a server-wide setting starts a private worker
  (`self.private_server = True`, `qa/tls_helpers.py::LocalServer` /
  `LocalSupervisor`) and must not also set `self.conf`.
- Prefer `TestBase` fields (`self.request`, `self.post`, `self.expected_error`,
  `self.expected_content`, `self.forbidden_content`) so tests work in plain, SSL
  and proxy modes; override `Run()` with raw sockets only for protocol cases the
  base cannot express, and set `proxy_suitable = False` where the proxy could mask
  the origin's behaviour.
- Python 3.14+; avoid PHP dependence; fixture files written in binary mode; tests
  that need root/chroot/user switching skip cleanly when not privileged.
- Valgrind/ASan/TSan: use the wrappers and small thread counts per `AGENTS.md` /
  `doc/dev_qa.txt`; `wrapper_sensitive = True` for wall-clock assertions.
- Hand-written worker configs set `server!themes_dir` in addition to
  `server!module_dir` and `server!module_deps` so clean builds without `make
  install` work.

## Change hygiene

- Complete commit messages: imperative subject ≤72 characters with no trailing
  period; blank line; body paragraphs covering problem, root cause, change and
  trade-offs, and validation (what tests ran, what could not be tested).
- One logical change per commit; fold review refinements into the original commit.
- Follow workspace `AGENTS.md` for approval, disclosure, and external-state rules;
  keep repository history free of confidential coordination details before
  publication is allowed.
- Before committing: build, run the relevant tests, `git diff --check`, and leave
  the working tree clean.
