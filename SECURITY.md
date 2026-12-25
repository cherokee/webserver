# Security policy

## Reporting a vulnerability

Please do not open a public issue, pull request or discussion for a
security problem.

Report it privately instead:

- If the GitHub repository offers **Security → Report a vulnerability**
  (private vulnerability reporting), open a draft advisory there.
- Otherwise, email Álvaro López Ortega at <alvaro@alobbs.com> with the
  details.

Include as much of the following as you can:

- the Cherokee version (`cherokee-worker -V`), how it was built, and the
  operating system and architecture (32-bit or 64-bit matters);
- the configuration and the exact request that triggers the problem;
- the effect: crash, denial of service, information disclosure, and so on;
- a proof of concept or the steps to reproduce, if you have one.

## What happens next

We will acknowledge your report, confirm the problem, and agree with
you on a fix and on a publication date before anything becomes public.
You will be credited in the advisory unless you prefer otherwise.

## Supported versions

The 1.3.x line is the current release line and receives fixes first.
Older releases (1.2.x and earlier) get a fix only when the problem is
present in 1.3.x and the change can be backported safely.
