# pingdiary - context for Claude Code

Read `README.md` (usage) and `docs/design.md` (how it works, notes on macOS).
If `CLAUDE.local.md` exists (git-ignored), it has the maintainer's personal context.

## Rules
- Keep it simple: a few plain commands, Python standard library only, no frameworks. The
  charts page bundles one library (uPlot) and loads nothing from the internet.
- Nothing personal in the repo: network names, router MACs, server ids, results and data live
  outside it (see README "Good to know"). Demo data and screenshots use made-up values only.
- Never switch Wi-Fi or change network settings: it drops the connection.
- Users accept licences and terms themselves (e.g. Ookla); never pass --accept-license.
- After changing the page or the export, regenerate the demo (`python3 -m pingdiary.demo`)
  and check the page with it.
