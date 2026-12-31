# TakrarSetu grievance hierarchy update

> Older than the merge of 2026-12-31. The current state is at the top of [STATUS.md](STATUS.md).

2026-12-30 (Asia/Kolkata) · `feat/complete-seven-extensions` · HEAD `83e4d45`

The local verification checkpoint is complete. All 629 collected backend cases passed across two batches and targeted reruns. The worktree contains uncommitted changes and untracked hierarchy source, tests, and migrations. The code audit in [HIERARCHY_PLAN.md](HIERARCHY_PLAN.md) lists open acceptance questions for the next agent. The second test batch described there has finished.

## Implementation and verification

| Task | Current handoff |
| --- | --- |
| HIER-01 Staff authorization | Posting, revocation, scoped workspace access, private feedback, and System Admin separation were exercised. The plan flags assignment, work orders, and the legacy staff adapter for further review. |
| HIER-02 Intake routing | Scoped intake and preserved assignment history were exercised. Auto-assignment to the existing officer during an active case avoids duplicate history, audit entries, and notifications. |
| HIER-03 Completion evidence | Tests exercised GPS-backed routine approval, supervisory review, and removal of EXIF metadata from a public JPEG. Photo privacy, takedown, stale readings, interrupted uploads, and concurrent publication need further acceptance checks. |
| HIER-04 Oversight | Tests exercised Authority Head access, redacted Collector views, and escalation retries. The updated workspace fixture verifies Collector denial for a routine case and access when the same case becomes overdue. The plan flags district boundaries and escalation ownership for follow-up. |
| HIER-05 Citizen confirmation | Dispute, re-proposal, repeated confirmation, and silence without closure were exercised. Verify repeated-dispute behavior against the brief. |
| HIER-06 Frontend roles | The incoming checkpoint reported lint and TypeScript passing, 22 frontend tests passing, and 29 production routes built. Browser journeys and Flutter checks remain follow-up work. |
| HIER-07 Regression and docs | The requested verification pass is complete. Full acceptance against all scenarios in the hierarchy brief (`something.txt`, outside Git) remains a separate deliverable. |

## Observed results

| Check | Result |
| --- | --- |
| PostgreSQL race and scope suite | Initially 7 passed and 4 failed. After the fixes, all 11 passed. The fixture now verifies both routing history entries and uses a scoped officer for status and clarification races. Citizen feedback reads use the shared ownership check and scoped staff authorization. |
| Nine requested integration files | 32 passed, 0 failed, 0 skipped. |
| Complementary backend batch | 595 passed, 2 failed, 0 skipped, 5 warnings. The workspace suite passed all 5 cases on rerun after correcting the Collector fixture. The optional Whisper test passed individually with access to the host’s offline Windows speech voice. |
| Runtime policy demo | Exit 0. Organizer policy versions V2–V4 ran and four invalid V3 bundles were rejected. |
| Seven extensions demo | Exit 0. All seven sections passed after the Local Officer was posted at the Gram Panchayat works office and the supervisors at the parent Taluka BDO office. |
| Static and schema checks | Ruff passed with the repository configuration. Mypy passed across 247 files. `git diff --check` passed. Alembic reported `0031_completion_public_photos` as the sole head. |

[STATUS.md](STATUS.md) has the exact commands and run counts. [TASKS.md](TASKS.md) and [HANDOFF.md](HANDOFF.md) carry the implementation checkpoint. Live deployment and database state are outside this verification record.

## Copy-ready takeover prompt

```text
Take over the TakrarSetu grievance hierarchy work in C:\projects for github\HackFusion 2.0. Expect branch feat/complete-seven-extensions at 83e4d45 with substantial local tracked and untracked work. Run git status --short --branch before editing and treat the current worktree as the source of truth.

Read AGENTS.md, CLAUDE.md, something.txt, and 02_Documentation/Project_Docs/implementation/START_HERE.md, HANDOFF.md, STATUS.md, TASKS.md, DECISIONS.md, HIERARCHY_UPDATE.md, and HIERARCHY_PLAN.md. Use the hierarchy brief for requirements, STATUS.md for observed test results, and HIERARCHY_PLAN.md for gaps to verify against the current code.

The previous verification pass accounted for all 629 backend cases across two batches and reruns. The second batch finished with 595 passed and 2 failed. Both failures passed targeted reruns after correcting the Collector fixture and giving Whisper access to Windows’ offline speech voice. Both demos, Ruff, mypy, and the Alembic head check passed. Start with focused checks for the next change.

First, verify the HIER-01 follow-ups in the plan against the current worktree. If they are still present, close one scoped authorization gap at a time, starting with System Admin separation in assignment and work-order decisions. Preserve legitimate scoped staff workflows and keep deterministic policy authoritative. Run a focused regression and update TASKS.md, STATUS.md, and HANDOFF.md with exact commands and results before continuing. Then use the plan to prioritize public completion-photo privacy and the remaining oversight and acceptance checks.

Use backend\.venv\Scripts\python.exe for backend commands. Run application tests from the repository root with 01_Source_Code/Backend/tests paths and use disposable PostgreSQL and synthetic data. Run Ruff from backend with its checked-in configuration. Keep .env private and untouched. Preserve migrations 0001–0030 and keep 0031_completion_public_photos intact. Obtain explicit approval before any live database change, service restart, deployment, commit, merge, or push. Preserve all tracked and untracked work.
```
