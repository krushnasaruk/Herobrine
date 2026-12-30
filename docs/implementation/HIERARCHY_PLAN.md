# Grievance hierarchy: plan and handover

Written 2026-12-30, 23:40, for the agent who takes over.

**Status: HIER-01 to HIER-06 are largely built but not finished. HIER-07 is in progress. Nothing is committed.** The gaps are in section 4; start there.

The requirements are in [`something.txt`](../../something.txt) in the repository root (untracked). That file wins over this plan.

How it got here:

1. One agent built the website, bot, citizen and officer work in section 3.
2. The same agent began HIER-01. The user asked for it to be reverted, and it was. None of that attempt remains.
3. From about 21:55 another tool built the hierarchy in the same folder. Its records are at the top of [STATUS](STATUS.md) and [TASKS](TASKS.md).
4. The author of this plan is the first agent. It read the second tool's code but did not run its tests. Results marked "STATUS" below are that tool's own.

## 1. Before you start

1. Make sure no other agent is still editing this folder. `STATUS.md` was updated at 23:30, minutes before this was written.
2. Read `AGENTS.md`, `CLAUDE.md`, [START_HERE](START_HERE.md), [STATUS](STATUS.md), [TASKS](TASKS.md), [DECISIONS](DECISIONS.md), then `something.txt`.
3. Run `git status --short --branch`. Expect branch `feat/complete-seven-extensions`, HEAD `83e4d45`, and about 119 changed or untracked entries.
4. **Do not run `git reset`, `git checkout .`, `git stash` or `git clean`.** The uncommitted entries have no other copy.

## 2. What the project is

TakrarSetu is a grievance app for Nanded: a FastAPI backend, PostgreSQL with pgvector on Supabase, a Next.js website, a Flutter citizen app, a Telegram bot, a WhatsApp webhook and a Python worker. AI suggests, deterministic policy decides, and an authorized service changes state.

## 3. Earlier finished work

| Area | What was done |
|---|---|
| Website | Redesign with colour photos, and faster page loads |
| Telegram bot | Natural replies; accepts photo, video and audio proof |
| Incidents, WhatsApp | Incident tab with an example for judges; webhook with a verify-token gate |
| Audit | Problems fixed, reports written, PR #11 opened |
| Citizen web | Google and email/phone sign-in, and a dashboard with the app's citizen features |
| Staff sign-in | Role and department choice; one listed address may use every role (`GOOGLE_STAFF_ACCOUNTS`, role `all`) |
| Officer workspace | Own cases, proof by photo, file and text, supervisor check, transfer to another department by authority level |
| Solved message | Sent on the channel the citizen used: web, app or Telegram |

Never tested: a real Google sign-in, a live Telegram solved message, live WhatsApp or Twilio delivery, and policy V2 to V4 on the live database.

## 4. Hierarchy work: built and missing

Paths are under `backend/app/` unless stated. "Missing" comes from reading the code against the brief. Confirm each point with a failing test before changing it.

### HIER-01 Identity and authorization

Built:

- Admin routes to list, create and end postings, plus `/my-scopes` (`api/v1/hierarchy.py`). Nobody can change their own; every change is audited.
- `ComplaintWorkflowService._enforce_staff_department_scope` now follows postings. Staff who never had one use a department adapter.
- The hierarchy service refuses System Admin for complaints. Reviews are for supervisors only.

Missing:

- **Admin can still assign cases.** `assign_complaint` passes `allow_admin_compat=True`. The parameter also defaults to True, so any caller that omits it lets admin through. Auto-assign in `api/v1/new_features.py` still admits admin.
- **Admin still decides on work orders.** Admin is in `_SUPERVISORS` in `services/work_order_workflow.py`. Check admin's rights in `api/v1/incident_proofs.py` too.
- **The adapter has no production switch.** In every environment, an unposted officer or supervisor whose session has no department reaches all complaints. Add a setting that is off in production.
- **Ending a posting leaves its open cases** with the former officer. Reassign them or move them to the unassigned queue.
- The reason for creating or ending a posting has a default text. The brief asks for real accountability; consider requiring it.

### HIER-02 Assignment

Built: `JurisdictionRoutingService.resolve_officer` picks the posted Local Officer with the fewest open cases, respecting availability and capacity. Intake uses it and stores the status and reason.

Missing or to check:

- Sensitive cases always wait for a person. Reasonable, but tell the user.
- Confirm that auto-assign and policy activation use the same selection.
- Confirm that staff can filter the unassigned queue and correct a wrong place.

### HIER-03 Completion evidence

Built: device location sent in headers, with source, accuracy, reading time, work performed and completion time; site, conflict and photo checks (`services/evidence_assessment.py`); automatic acceptance of routine cases; migration `0031` with a public completion photo.

Missing:

- **Faces, number plates and documents are not checked before publishing.** `_publish_safe_completion_photo` only strips metadata and skips protected cases. The brief requires redacting or withholding. Fix this before anything goes live. Withholding unless the photo is confirmed safe is the simplest rule.
- **An old photo can stay public after a dispute.** Publishing uses "do nothing on conflict", with one photo per complaint, so a second repair may keep showing the first photo. Check this.
- The limits are loose: 500 m from the site, 200 m accuracy, reading up to 24 hours old. They are constants in code rather than versioned policy. Ask the user; about 150 m, 100 m and 10 minutes was the first agent's suggestion.
- Confirm that no path, including a case without evidence, can propose a fix without an accepted report.

### HIER-04 Oversight

Built: pending reviews, repeated reopenings and recurring areas in the district view; sensitive descriptions hidden; a Collector opens single cases only when escalated, late, repeatedly reopened or sensitive.

Missing:

- **The Collector's reach is still the whole database** (`true()` in `services/district_overview.py`). That is right only while there is one district. The brief asks for a district limit.
- **Escalation ownership did not change.** `ComplaintEscalation._owner` still takes any directory supervisor of the department before a posted one, and level 3 has no owner. Prefer posted, in-scope people, and notify the posted Collector at level 3.

### HIER-05 Confirmation

Built: confirming twice returns the same result. Policy evidence and work orders are rechecked first.

To check: repeating the same dispute.

### HIER-06 Website

Built: canonical navigation, postings panel for admins, location status on the proof form, district queues, completion photos and labels in three languages.

To check: every role in a browser on desktop and phone, and that role switching is off in production.

### HIER-07 Tests and docs

STATUS reports: 11 race and scope tests, 32 in the first integration batch, 5 workspace tests, both demos, `ruff` and `mypy` passed. It says **the second batch was still running**, out of 629 tests in all.

Remaining: finish that batch, cover the 10 scenarios in `something.txt`, run the website and Flutter checks, and add tests for every gap above.

## 5. Suggested order

1. Let the second test batch finish, or rerun it, for a known starting point.
2. HIER-01 gaps, then the public photo check. These are the security and privacy risks.
3. Escalation owner, Collector limit, and cases left by ended postings.
4. The "to check" points.
5. Full regression, a browser pass for each role, then the docs.

Update `TASKS.md`, `STATUS.md` and `HANDOFF.md` after each task, not at the end.

## 6. Decisions to tell the user about

The brief changes earlier behaviour:

- Admin no longer decides cases.
- Not every fix needs a supervisor. Routine cases that pass all checks go straight to the citizen.
- Staff with only a department and no posting are a compatibility case.
- The all-roles address is for demos. It must not grant real jurisdiction access in production.

## 7. Commands

Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m pytest tests/unit -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest tests/integration/test_grievance_hierarchy_e2e_postgres.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m alembic heads
```

- Database tests start their own throwaway PostgreSQL. The full set is slow; split the files over two to four `pytest` processes.
- If a database test run is killed, its `postgres.exe` processes stay behind. Stop only those whose data folder is under `pytest-of-…`.
- `tests/conftest.py` builds its own service container. Wire new arguments there as well as in `api/container.py`.
- Website, from `frontend/`: `npm test`, `npm run lint`, `npx tsc --noEmit`, `npm run build`. Stop the running site on port 3000 before building there, or build in a copy.
- Do not run a formatter over the whole tree.

## 8. Live setup

- Running on this computer: API on 8000, worker, Telegram bot, website on 3000, WhatsApp gate on 8020. They were started before the hierarchy work and need a restart to use it.
- The live database was last migrated to `0030_email_citizen_accounts`. The code now expects `0031_completion_public_photos`. **Do not restart the API on the new code before the user approves that migration.**
- The database allows 15 connections, so avoid extra scripts against it.
- When last read, live postings were 1 Authority Head and 16 Local Supervisors, with **no Local Officer and no Collector**. Until Local Officers are posted, automatic assignment finds nobody.

## 9. Rules from the user

- Do not commit, merge or push without an explicit yes. A push to `main` deploys.
- Ask before changing the live database, including migrations and demo staff.
- Schema changes go through Alembic only. Never edit an applied migration.
- Never show or commit anything from `backend/.env`. The user asked that the Google client ID never appear in chat.
- Never commit `Extensions 1.pdf`. Ask before committing `something.txt`.
- Use made-up data only. Do not contact real officials or the placeholder addresses.
- No paid services. No weakened tests. Do not report a task complete until its acceptance criteria pass.
- Keep to the word limits in `CLAUDE.md`. `progress.md`, `MEMORY.md` and `docs/SECURITY.md` are at or almost at theirs.

## 10. Waiting for the user

1. May migration `0031` be applied to the live database?
2. May demo postings, including a Collector and Local Officers, be added there?
3. May the work be committed and pushed to PR #11? When last checked, its `Backend types` check failed; the fix is local only.
4. Which distance, accuracy and time limits should completion photos meet?
5. Does Google sign-in work in the browser with the new settings?
