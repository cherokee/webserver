# Lens checkpoints (L1–L19)

Answer every checkpoint for every lens against the actual code. If a lens does not
apply, mark it `N/A` with a one-line reason; never skip it silently. Cherokee
specifics for L3 and L4 are in `cherokee-conventions.md`.

## L1. Correctness and memory / lifetime safety

- Error paths: every failure return cleans up exactly what it acquired; partial
  initialisation (fields, buffers, lists, handles, fds, registered callbacks) is
  safe to tear down.
- Ownership is explicit: who allocates, who frees, when ownership transfers, what
  happens on failure after a transfer. No use-after-free, double free, or leak on
  either path.
- Memory helpers that do not zero (`CHEROKEE_NEW_STRUCT`) have every field
  initialised explicitly, including enum defaults.
- NULL handling on every optional pointer; no dereference before check.
- Integer work: signedness, widths (`int`, `cuint_t`, `size_t`, `unsigned long`),
  truncation, overflow, off-by-one, 32-bit vs 64-bit differences, pointer
  arithmetic; bounds checks precede any copy or advance.
- OOM paths: allocation failure propagates, does not leave a half-built object
  reachable.
- Idempotency and repeatability: stop/free/clean/reconfigure called twice or out of
  order is safe; repeated operations do not accumulate state.
- Invariants have an assertion (`SHOULDNT_HAPPEN`, `RET_UNKNOWN`) or a test where
  they matter.

## L2. Concurrency, atomics, reentrancy

- For every function and callback: which thread may call it (main loop only, worker
  threads, either)? Is that stated, and is it true in the code?
- Shared data between the main loop and workers: locking discipline, ordering,
  ownership transfer between threads.
- Atomics: are the primitives real? (`CHEROKEE_ATOMIC_LOAD`/`STORE` are relaxed
  load/store only.) Refcounts and publish/release patterns need
  acquire/release increment/decrement or a lock; state the memory-order argument
  for every lock-free or "main loop owns it" claim.
- Lock scope and ordering: no lock held across a callback that can call back into
  the same object (reentrancy/deadlock); no sleeping or blocking I/O under a lock.
- Callbacks that run in worker threads must be safe against main-loop mutation of
  the state they read (or that state must be immutable until the last reference is
  released).
- Single-thread build (`--disable-pthread`): `CHEROKEE_MUTEX_*` compiles to nothing;
  the same code path must be correct without threads and without locks.
- Worker migration/reuse: a connection or object touched by more than one thread
  over its life has no unsynchronised cross-thread access.

## L3. Architecture and chosen-design adherence (strict)

Use `cherokee-conventions.md` as the checklist. In addition:

- Does the change follow Cherokee's architecture: core library vs. plugin module,
  plugin types and loader, base object + method table + NULL-checking wrappers,
  config-tree split between the config owner and the backend, lifecycle order?
- Does the code implement the architecture the work itself chose (plan/design doc)?
  Any special case in the core, convenience shortcut, duplicated state with two
  owners, registry in the wrong place, or "the caller handles it" hack is a Blocker.
- Layering and dependency direction: core must not learn plugin internals; generic
  interfaces must not leak backend types; plugins must not reach into protected
  structs of other subsystems.
- Naming: no collision with existing subsystems, symbols, config keys, or modules
  (`services.h`/`cherokee_services_*` is an existing subsystem — check for
  look-alikes).
- Abstraction level: one-consumer generic hooks vs. a focused interface; interfaces
  must be complete (data handoff, error contract, ownership, thread affinity), not
  sketches. Speculative generality is a finding; so is a hook its consumer cannot
  actually implement.
- Installed headers are public ABI: new types and functions are a long-term
  contract. State what is promised and whether that is affordable.
- No new threads, no request-path hooks, no new subsystems unless the design
  requires them.
- If the work contradicts a durable invariant recorded in `AGENTS.md` or
  `doc/dev_code.txt`, that is a finding unless the document is updated in the same
  change with the design rationale.

## L4. Coding standards and conventions (strict)

Use `cherokee-conventions.md` as the checklist. In addition:

- Local style matches the surrounding tree: indentation, brace and function layout,
  declaration placement, naming, `static` usage, no dead code or debug leftovers,
  no TODO/FIXME without an owner and a reason.
- Error handling: `ret_t` returns and checks; no ignored return values from buffer,
  allocation, list or config helpers; early returns on error.
- Logging: only defined `CHEROKEE_ERROR_*` IDs from `error_list.py`, argument count
  and types match the title; severity appropriate; no logging of secrets.
- `CHEROKEE_ERROR_*` IDs are positional: new entries appended at the end of
  `error_list.py`; the `admin` hint set where the convention uses it.
- Build files: sources, `*_dist`, installed headers, per-module blocks, conditionals
  and `configure.ac` entries all present and consistent; generated files untouched.
- Portability conventions the tree observes: OpenSSL/LibreSSL version gates,
  `HAVE_PTHREAD`/`CHEROKEE_MUTEX_*`, OS-specific APIs, 32-bit/64-bit width.

## L5. Behavioural compatibility and regressions

- Existing configurations and defaults still parse and behave the same.
- Log text, error codes, ordering, and public output either unchanged or the change
  is documented as intended.
- Process-level behaviour: chroot, setuid, `chdir`, daemonize, graceful reload
  (SIGHUP/worker replacement), relative paths, working-directory assumptions.
- State that is reset or retained across requests/connections/reloads (sessions,
  buffers, timers, caches) still behaves correctly.
- Every existing test that exercises touched paths is expected to stay unchanged
  and green; state which tests those are and confirm.

## L6. Interface contracts

- For every new or changed function and callback: inputs, outputs, ownership, return
  codes, failure semantics, thread affinity, and who logs.
- Wrappers handle missing/optional methods sensibly (return the code the rest of
  the file uses); capability probes exist instead of assuming support.
- Configure/validate steps are pure (no I/O, no side effects) when the design says
  so; startup/runtime steps are ordered as designed.
- No duplicated logging: the callee reports raw error details (or returns them),
  the caller throttles. State which layer logs what.
- Any callback-under-lock, reentrancy, or "must not call back" rule is written down
  and enforced.
- Logging and diagnostics: the caller can distinguish failure reasons; there is no
  loss of the underlying error text.

## L7. Security and threat model

- Trust boundaries: which principal runs each step (root vs `server!user`), chroot
  effects, privilege drop timing; no reading of protected material by a more
  privileged principal than necessary; no elevation.
- TOCTOU between check and use on paths; symlinks; directory permissions; the
  substitution window between stat and open.
- Inputs: sizes, counts, numeric ranges from config and from the network; unbounded
  allocations or loops.
- Fail-open vs fail-closed is an explicit decision with a justification; no silent
  downgrade.
- Secrets (keys, passphrases, tokens, buffers): not retained, not logged, cleansed
  when discarded, not passed through layers that record them.
- What is logged vs. what is sent to clients: error text must not leak paths or
  internals to remote clients; logs are for the operator.
- Session/ticket implications of security-relevant changes; what remains valid after
  a credential or configuration change.
- Cryptographic material handling is delegated to the backend; no new crypto is
  hand-rolled.

## L8. Performance and resource usage

- Hot-path cost of every change: locks on shared cache lines, allocations,
  syscalls, copies, per-request/per-connection work.
- Main-loop blocking work (file parsing, DNS, large reads, crypto context setup) and
  its bound; what stalls while it runs.
- Memory and resources retained after an object is retired or unused; growth bounded
  only by live connections or timers; missing caps or missing flush.
- Unbounded queues, lists, or logs.
- Timers and poll loops: `next_ms` values clamped and non-negative, no busy spin, no
  starvation of other wakeups; wake frequency.
- Measurable claims are falsifiable with a metric and threshold; changed hot paths
  have a measurement or benchmark, not only an argument.

## L9. Portability and build matrix

- The configurations the change affects actually build and pass: default,
  `--disable-pthread`, `--enable-static-module=all`, `--without-libssl`, any new
  feature flag.
- Backend version range the changed code claims: OpenSSL/LibreSSL gates used in the
  tree; no unconditional use of an API outside the supported range.
- OS differences for the APIs used (POSIX vs BSD/macOS stat/time/IO semantics).
- 32-bit/64-bit where widths or pointer arithmetic matter.
- `make test`, `make distcheck`, and the existing relevant QA suite pass.

## L10. Failure injection / failure-mode matrix

Enumerate the faults that can hit the change (OOM, ENOENT, EACCES, truncated or
partial file, mismatched key, missing password file, fd exhaustion, resolver
failure, invalid config values, clock jumps, concurrent modification) and for each
state:

- what the code does (result, fallback, retry or not);
- what is logged and at what rate;
- what state the server is left in;
- whether recovery is possible without a restart, and what test covers it.

Every fault path must have a defined outcome and bounded log volume.

## L11. Observability and operator UX

- Positive log lines for state changes that matter to the operator.
- Throttled failure logs that name the cause and the relevant path/user/uid;
  no log spam under repeated failure.
- Configuration errors reach the operator through the existing error/log channel
  and are useful from `-t` (not just OK/Failed); `admin` hints on new errors where
  the convention uses them.
- Operators can tell from logs/metrics that the feature is working;
  operator-facing documentation matches the implemented behaviour.

## L12. Standards and protocol conformance (where applicable)

- RFCs and protocol semantics the change touches.
- Exact mapping of backend return codes (for example TLS extension callbacks) so
  on-the-wire behaviour is unchanged.
- No claim of a capability that is not implemented; state what standards are
  deliberately not addressed.
- Malformed/edge input handling matches the standard and the existing parser style.

## L13. Upgrade, rollback, compatibility

- Config or data written by the new version read by an older binary: what happens?
  Is a downgrade or mixed-version deployment documented?
- New installed headers or symbols: ABI promises and version guards; what older
  plugins/binaries see.
- Release/upgrade notes present for behaviour changes, new config keys, and removed
  keys.
- File formats and on-disk state (if any) are forward-compatible or documented.

## L14. Test quality and falsifiability of acceptance criteria

- Every changed behaviour and every error path has a test; the test oracle would
  fail if the feature were reverted (assert the new outcome, not only that the old
  path still works).
- Tests are deterministic: no timing races, no unnecessary long waits, overrides or
  short intervals available where the implementation uses long periods; tests that
  need root/chroot/setuid/user switching skip cleanly when not privileged.
- Test naming, numbering (next free number), `TestBase` subclassing, registration in
  `qa/Makefile.am` `EXTRA_DIST`, and shared-config uniqueness rules (`doc/dev_qa.txt`)
  are respected; `private_server = True` used when a server-wide setting is needed.
- Existing tests were not weakened to fit the new code.
- Sanitizer and Valgrind runs (small thread counts per repository guidance) cover
  the new lifetime and concurrency paths; 32-bit or width reasoning covered when
  arithmetic is involved.
- Every acceptance criterion in the plan is measurable: "no measurable change",
  "clean under sanitizers", "never drops connections" each needs a metric, a
  command, or a threshold.

## L15. Documentation and durable knowledge

- `doc/dev_code.txt` / `doc/dev_qa.txt` updated for new developer contracts and
  test-bench helpers.
- `AGENTS.md` updated when an invariant, trap, or durable convention changes; the
  new knowledge is placed under the closest section and is repository-standalone.
- The plan/design document's status updated when the work completes it.
- Error descriptions in `error_list.py` readable by an operator and matching the
  actual behaviour.
- Operator/deploy documentation updated; installed headers carry usable comments.

## L16. Change hygiene

- One focused logical change per commit; no unrelated edits; review refinements
  folded into the original commit rather than appended as follow-ups.
- Commit messages are complete per the repository convention: imperative subject
  ≤72 chars without trailing period, body covering problem, root cause, change and
  trade-offs, validation.
- No confidential or embargoed detail in repository history before publication is
  allowed; follow workspace `AGENTS.md` rules, including any "no external state
  changes without approval" rule.
- No stray files, build artifacts, or generated files staged/committed;
  `git diff --check` clean; working tree clean after the work; the suite passes at
  each commit.

## L17. Scope, value, and simplicity (YAGNI)

- Does every deliverable earn its keep? Is there a simpler design that meets the
  stated requirements?
- Flag parts whose cost (public ABI, new plugin type, new build-system surface,
  generic abstraction, duplicated state) exceeds their value, and say concretely
  what to drop, narrow, or defer.
- Flag pieces the design promised but the code omits, or places where the code
  exceeds the design's scope without justification.

## L18. Invariants and assertions

- State the invariants the change relies on in checkable form: what must always be
  true, which callback runs exactly once and from which thread, who may call what,
  what may never be mutated after publication.
- Point to the code, assertion, or test that enforces each invariant.
- Flag any invariant that lives only in prose or in the author's head.

## L19. Best practice / second opinion

- Compare against how existing Cherokee code does equivalent things and against what
  a careful reviewer with the design's goals would do differently.
- Propose the better approach with its trade-off stated; do not just assert "this
  is wrong".
- Distinguish "must change to meet the design/conventions" from "alternative worth
  considering"; the first is a finding, the second is an option in the report.
