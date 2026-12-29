# Restart checkpoint

## Current state

No task is in progress. Resume on `feat/hackfusion-4-extensions`. Run `git status --short --branch` for the live checkout state. SLA-01, WA-01 and OFF-01 through OFF-03 are complete and checkpointed in [STATUS.md](STATUS.md).

Reminders use the worker clock, the configured `CITIZEN_REMINDER_INTERVAL_HOURS` cadence, existing notification outbox and audit history. Urgent cases waiting beyond the first runtime-policy escalation window enter human review. A missed deadline keeps the case open and cannot substitute for citizen confirmation. Browser acceptance used headless Google Chrome with real Next.js and disposable PostgreSQL, synthetic owners and mock providers.

## New-agent setup

Read [START_HERE.md](START_HERE.md) for environment setup, test commands and a paste-ready prompt. The [original implementation brief](REQUIREMENTS.md) and [organizer policy fixtures](../../datasets/policy_updates/README.txt) are included in this checkout. Use the same worktree or an approved snapshot that includes uncommitted work.

## Next action

**OFF-03 COMPLETE.** Simulated PostgreSQL tests passed with both a scoped supervisor and the human intervention queue fallback. One urgent silence event and notification survived repeat sweeps, with no implied confirmation or closure. A normal case and an urgent case already answered were excluded.

Next select **REC-01**. Add independent post-repair and failed-repair recurrence fixtures in `backend/tests/unit/test_prediction_services_and_scenarios.py`. Then proceed to SEC-01 and SEC-02 before the integrated QA-02 demonstration, followed by POL-03.

## Trials already run

- Backend Ruff, mypy (205 files), six focused PostgreSQL cases and full backend pytest (344 passed).
- Organizer policy demo passed V2–V4 for the original case and three fresh cases. Four invalid V3 fixtures left V2 active.
- Frontend lint, typecheck, 13 tests and production build (17 routes) passed. Local Chromium acceptance verified real reload and retry operations against disposable PostgreSQL.
- Alembic shows `0023_incident_community` as the only head. The migration Ruff scan reports the inherited 0010 import order and a new 0022 line-length error.

## Unfinished boundaries

Policy rerouting of already dispatched tasks, hand-off controls, expanded evidence provenance, staff/citizen escalation projections, image and local semantic dedup, and civic moderation tests remain. The optional local model artifact may constrain the real benchmark. Use [TASKS.md](TASKS.md) for ordered dependencies and [DECISIONS.md](DECISIONS.md) for constraints. Nothing in the next checkpoint requires a change to a deployed database or a real provider.

## Session protocol

1. Read AGENTS.md and these four documents, then inspect the current Git state.
2. Choose one unblocked task, inspect its code and mark it **IN PROGRESS** before editing.
3. Make the smallest compatible change and record meaningful intermediate checkpoints.
4. Run focused tests and write down actual results. Mark **COMPLETE** only when its acceptance criteria pass.
5. Update this handoff with the exact next action, relevant files, tests and blockers. Stop after the selected task unless the user requested a batch.
6. Preserve local edits and migration history. Commit, merge or push only with explicit authorization.
