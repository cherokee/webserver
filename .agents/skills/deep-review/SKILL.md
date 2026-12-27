---
name: deep-review
description: >-
  Use when Cherokee work has just finished and the owner asks for a deep review,
  critical review, quality check, audit, or a pre-commit/pre-push sign-off; also
  when reviewing a diff, branch, commit series, or the implementation of a plan
  or design document. Runs the deepest possible multi-lens review of the finished
  work: architecture and chosen-design adherence, coding standards and
  conventions, correctness, concurrency, security, portability, performance,
  resource use, build files, tests, documentation, and change hygiene. Produces
  evidence-backed findings with a complete lens checklist and a verdict. Read-only
  unless the owner explicitly asks for fixes.
---

# Deep review of finished Cherokee work

This skill reviews work that is already done. Its question is "what is wrong with
this?", never "does this look fine?". Approval is the conclusion of evidence, not an
assumption to confirm. The review is complete only when every lens has been examined
against the actual code.

Referenced files below live in this skill's directory:

- `references/lenses.md` — full checkpoints for lenses L1–L19.
- `references/cherokee-conventions.md` — strict architecture and coding-standard checklist.
- `assets/report-template.md` — the mandatory output shape.

## 1. Identify the work and the baseline

The request names the work (a commit range, branch, description, or "the work just
finished"). If it does not, discover it: `git status`, `git diff`, `git diff --cached`,
`git log --oneline -20`, and any plan, design or notes document in the workspace that
describes it.

The baseline has two parts, and both bind:

1. The repository's architecture and conventions — from the `AGENTS.md` files that
   apply (repository and workspace), `doc/dev_code.txt`, `doc/dev_qa.txt`, and the
   surrounding code. If the work changes an invariant recorded there, the document
   must be updated in the same change; a contradiction without that update is a
   finding.
2. The design document or plan for this work, if one exists. The code must implement
   the chosen design. Any drift, shortcut, or "will fix later" is a finding, even
   when behaviour is correct.

Read in full, not just the diff hunks:

- every changed file;
- every caller and callee of changed functions, macros, types and config keys;
- headers, base objects, and plugin glue that were touched;
- `configure.ac`, `cherokee/Makefile.am`, and `qa/Makefile.am` when sources, modules,
  headers, or tests changed;
- `cherokee/error_list.py` (and the generated error headers, read-only) when error
  IDs changed;
- the affected QA tests and every test that exercises the same code path;
- the applicable `AGENTS.md` and `doc/dev_*.txt` files.

Do not edit files during the review. If the owner later asks for fixes, apply them
and re-run this skill on the resulting diff.

## 2. Hard rules

- Evidence only: every claim cites `file:line`. A commit message or plan states
  intent, never proof of what the code does.
- Every lens L1–L19 must appear in the lens table with `Findings`, `Clean`, or
  `N/A` plus a one-line reason. A missing lens fails the review.
- Severity: **Blocker**, **Major**, **Minor**, **Nit** (definitions in §4). A coding
  standard violation, a missing build/error-list/test/doc update, or architecture
  drift is a finding even when behaviour is correct.
- Adversarially verify each finding before reporting it: re-read the offending lines
  and their callers, look for the guard or cleanup that would make it false, drop
  what does not survive, and record confidence.
- Verify by running where the environment allows it (§3.4). State what was run, what
  was read only, and what could not be checked and why.
- Findings must be grounded in the chosen design, Cherokee conventions, or a
  demonstrable defect — not in reviewer taste.
- Do not approve while a Blocker is left "to be fixed later".

## 3. Procedure

### 3.1 Gather the change set

Run the commands in §1; list every modified, added and deleted file per commit, and
note the design document and the documents of record (`AGENTS.md`, `doc/dev_code.txt`,
`doc/dev_qa.txt`).

### 3.2 Hygiene sweep (deterministic checks first)

Do these greppable checks before the deep reading; they catch most convention
violations in minutes:

- every `CHEROKEE_ERROR_*` used exists in `error_list.py`, has the right argument
  count at every call site, and new entries are **appended at the end** of
  `error_list.py` (numeric IDs are positional; inserting mid-file renumbers every
  later error);
- new `.c`/`.h` files are in the correct `cherokee/Makefile.am` `_SOURCES` list
  (or `_HEADERS` list); files no automake variable references are in
  `EXTRA_DIST`/`*_dist`; new installed headers are in `libcherokeeinclude_HEADERS`;
- a new plugin module also needs the module name in the `modules` list in
  `configure.ac`, dependency filtering, `AM_CONDITIONAL(STATIC_...)`, and the
  plugin's own `*_src` / `*_lib` / `*_flags` / `dynamic_*_lib` blocks in
  `cherokee/Makefile.am`; the `cherokee_<name>_info` symbol and
  `cherokee_plugin_<name>_init()` function must both exist;
- new QA tests use the next free `NNN-Name.py` number, subclass `TestBase`, and are
  listed in `qa/Makefile.am` under `EXTRA_DIST`;
- `git diff --check` is clean; no generated file is staged or committed (`configure`,
  `Makefile`, `Makefile.in`, `config.h`, `cherokee/errors*.h`, `loader.autoconf.*`,
  docs HTML); the working tree is clean after the work's commits.

### 3.3 Lens pass

Read `references/lenses.md` and `references/cherokee-conventions.md`. For every lens
answer its checkpoints against the actual code — not against the plan or the commit
message. Do not merge lenses while analysing; merge only in the report.

One-line index of the mandatory lenses:

| Lens | Subject |
|---|---|
| L1 | Correctness and memory / lifetime safety |
| L2 | Concurrency, atomics, reentrancy |
| L3 | Architecture and chosen-design adherence (strict) |
| L4 | Coding standards and conventions (strict) |
| L5 | Behavioural compatibility and regressions |
| L6 | Interface contracts |
| L7 | Security and threat model |
| L8 | Performance and resource usage |
| L9 | Portability and build matrix |
| L10 | Failure injection / failure-mode matrix |
| L11 | Observability and operator UX |
| L12 | Standards and protocol conformance (where applicable) |
| L13 | Upgrade, rollback, compatibility |
| L14 | Test quality and falsifiability of acceptance criteria |
| L15 | Documentation and durable knowledge |
| L16 | Change hygiene |
| L17 | Scope, value, and simplicity (YAGNI) |
| L18 | Invariants and assertions |
| L19 | Best practice / second opinion |

### 3.4 Verify by running

Follow the build and test recipes in `AGENTS.md` and `doc/dev_qa.txt`. As the change
requires:

- build the tree and run the relevant QA tests (`make test`,
  `make -C qa test-ssl`, targeted `qa/run-tests.py` selections) — not only the new
  tests, also existing tests that exercise touched paths;
- `make distcheck` when build files or distribution lists changed;
- sanitizer and Valgrind runs with the small thread counts the repository guidance
  requires when lifetime or concurrency paths changed;
- a 32-bit build or equivalent width check when arithmetic, `size_t`,
  `unsigned long`, or pointer wraparound is involved;
- the alternate builds the change can affect: `--disable-pthread`,
  `--enable-static-module=all`, `--without-libssl`, any new feature flag.

Say explicitly which of these ran, their results, and which were read-only or not
possible in this environment.

### 3.5 Adversarial pass

For each candidate finding: re-read the offending lines and their callers; look for
a guard, a cleanup path, a test, or an invariant that refutes it; check that a
finding is not already documented as an accepted trade-off in the design or
`AGENTS.md`. Then keep, downgrade, or drop it, and assign a confidence.

### 3.6 Report

Fill `assets/report-template.md` exactly (§5).

## 4. Severity and verdict

- **Blocker** — correctness, memory or lifetime safety, security, data loss, or a
  violation of Cherokee architecture / the chosen design.
- **Major** — interface contract, compatibility, concurrency, resource, or
  test-coverage gap.
- **Minor** — real but bounded defect.
- **Nit** — style, naming, or wording.

Verdict:

- `Ship` — no Blocker and no Major remain.
- `Ship with fixes` — Blockers or Majors exist and each has a concrete fix; not an
  approval until a re-review of the resulting diff confirms them resolved.
- `Not ready` — the design or implementation needs rework before fixes make sense.

## 5. Report

Use `assets/report-template.md`. It requires, in order:

1. the verdict with a one-paragraph rationale;
2. findings ordered by severity — ID, title, severity, lens(es), `file:line`
   evidence, why it matters, concrete fix, confidence;
3. the complete lens table, all 19 rows;
4. decisions needing the owner's confirmation;
5. the verification log (run vs read-only vs not verifiable);
6. open questions;
7. if fixes were applied in a follow-up, the re-review result of the diff.

## 6. Validation loop — before delivering

Re-read the report and confirm every item; if any fails, fix the report first:

- all 19 lens rows exist with a status; no lens was answered without reading the code;
- every finding has `file:line`, impact, a concrete fix, and confidence;
- the verdict is consistent with the findings' severities (`Ship` only with no open
  Blocker or Major);
- the verification log separates ran / read-only / not verified;
- ambiguities are listed under decisions needing confirmation, not silently decided;
- no guess is stated as fact;
- the work's claimed architecture and its design document (if any) were checked
  against the code;
- coding standards, build files, the error registry, tests, and documentation
  updates were verified;
- no acceptance-criteria claim was accepted without a measurement, a test, or a
  command that proves it.

## 7. Gotchas

- "Preserves behaviour" is a claim: compare against the old code path, including
  chroot/setuid ordering, paths relative to the working directory, and state that is
  reset or retained (sessions, buffers, timers).
- Acceptance criteria are claims too: require a measurement, a test, or a command
  for each ("no measurable change", "clean under sanitizers", "never drops
  connections").
- `--disable-pthread` compiles `CHEROKEE_MUTEX_*` to nothing; lock-based reasoning
  must still hold single-threaded. `--enable-static-module=all` and
  `--without-libssl` change which plugin and TLS code compiles at all.
- Error IDs are positional in `error_list.py`: append, never insert.
- Review the full files and their callers, not only the diff; lifetime and ordering
  bugs live in callers.
- New tests share one server configuration in the QA bench unless they use
  `private_server = True`; unique rule IDs, vserver IDs, and paths are mandatory
  (see `doc/dev_qa.txt`).
- Do not rewrite the work to your taste. A finding must name the violated design
  decision, convention, or defect.
- Generated files are build products; never review or commit them as source.
