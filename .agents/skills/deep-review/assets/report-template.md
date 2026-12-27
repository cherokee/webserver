# Deep review report: <work name>

- **Scope reviewed:** <commit range / branch / files / plan document>
- **Reviewer:** <agent / session>
- **Baseline:** <what the tree looked like — commit hash or "working tree">

## Verdict

**<Ship | Ship with fixes | Not ready>** — <one paragraph: what the work does, what
the review found, and why this verdict follows. `Ship` requires no remaining
Blocker or Major.>

## Findings

Report findings ordered by severity (Blocker, Major, Minor, Nit). Each finding uses
this shape; omit the field only when it is genuinely empty and say so.

### F1 — <short title> [<Blocker|Major|Minor|Nit>]

- **Lens(es):** L<n>, L<n>
- **Evidence:** `path/file.c:123` — <what the code does and why it is wrong>;
  `path/other.h:45` — <supporting evidence>
- **Impact:** <what breaks or can break; when; who observes it>
- **Fix:** <concrete change: file, function, shape of the fix>
- **Confidence:** <high | medium | low> — <what would refute it, if anything>

### F2 — …

## Lens checklist (all 19 required)

Status is `Findings` (list the finding IDs), `Clean`, or `N/A` plus a one-line
reason. A missing row fails the review.

| Lens | Status |
|---|---|
| L1 Correctness and memory / lifetime safety | |
| L2 Concurrency, atomics, reentrancy | |
| L3 Architecture and chosen-design adherence (strict) | |
| L4 Coding standards and conventions (strict) | |
| L5 Behavioural compatibility and regressions | |
| L6 Interface contracts | |
| L7 Security and threat model | |
| L8 Performance and resource usage | |
| L9 Portability and build matrix | |
| L10 Failure injection / failure-mode matrix | |
| L11 Observability and operator UX | |
| L12 Standards and protocol conformance (where applicable) | |
| L13 Upgrade, rollback, compatibility | |
| L14 Test quality and falsifiability of acceptance criteria | |
| L15 Documentation and durable knowledge | |
| L16 Change hygiene | |
| L17 Scope, value, and simplicity (YAGNI) | |
| L18 Invariants and assertions | |
| L19 Best practice / second opinion | |

## Decisions needing the owner's confirmation

- <ambiguity in the design, the conventions, or the scope that the reviewer did
  not decide silently — state the options and the reviewer's recommendation>

## Verification log

- **Ran:** <command(s) and result — builds, QA tests, distcheck, sanitizers,
  Valgrind, width checks, alternate configure flags>
- **Read only:** <reviews performed by reading the code only, and why that was
  sufficient or not>
- **Not verified:** <what could not be run in this environment, and why>

## Open questions

- <anything that needs an answer before the work can be considered settled>

## Re-review (only when fixes were applied after the first pass)

- **Diff reviewed:** <commit range or files changed>
- **Previously reported findings:** <F-IDs resolved / still open / partially fixed>
- **New findings from the fixes:** <F-IDs or "none">
- **Updated verdict:** <verdict>
