# Restart checkpoint

**Nanded Collector map:** Open **Talukas and map** from the Collector's District overview. Use the existing demo staff seed and staff login. The local preview uses disposable PostgreSQL and six synthetic reports across five talukas.

**2026-12-31:** PR #11 contains `main`; the results are at the top of [STATUS.md](STATUS.md). The Alembic head is `0032_merge_fix_checks`. The owner's Supabase database is at this head, with policy V4 active and the demo staff added.

**Next work:** a teammate merges the phone part; the AWS deployment waits for its role. The team page and the human help queue are built ([DEMO_GUIDE](../DEMO_GUIDE.md)). Then close the remaining gaps in the grievance hierarchy (HIER-01 to HIER-07). [HIERARCHY_PLAN.md](HIERARCHY_PLAN.md) lists what is built, what is missing and the full project context.

## Grievance hierarchy verification · 2026-12-30

On `feat/complete-seven-extensions` at `83e4d45`, the PostgreSQL race and scope suite passed all **11** cases after four failures were fixed. Both disposable PostgreSQL demos exited **0**. The nine requested integration files passed **32** cases. The workspace rerun passed **5** cases, including the corrected Collector access test. The optional Whisper test passed when run with access to the host's offline speech voice.

The complementary batch reported **595 passed, 2 failed, 0 skipped**. The Collector workspace case and the optional Whisper case both passed their targeted reruns. The batches and reruns account for **629 distinct passing backend cases**. Ruff and mypy passed. The only Alembic head is `0031_completion_public_photos`. [STATUS.md](STATUS.md) records the commands, results and coverage boundaries. [TASKS.md](TASKS.md) tracks HIER-01 through HIER-07. These changes were committed on 2026-12-31.

## Earlier extension checkpoints

**Update, 2026-12-30:** the full backend suite, mypy, lint and the website build were run after PR #5 was merged with the six-agent work. The bugs they found are fixed locally and not committed. The Alembic head is now `0025_merge_agent_heads`. See [progress.md](../progress.md). **Update after PR #7:** `DUP-04`, `COM-03`, `COM-04`, `REC-02` and `QA-02` had gaps and are now complete; their checkpoints in [TASKS.md](TASKS.md) are current. The head is `0028_community_photos_follows`. Where the text below says something is unverified or names another head, this note is newer.

Final implementation & readiness report written to [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md). Branch `main` (`8886b6b`), all changes preserved uncommitted (`git diff --check` clean; `.env` untouched; single Alembic head `0023_incident_community`).

## Chunk 3 of 3 complete — ALL 35/35 TASKS VERIFIED (2026-12-30)

All **15/15 Chunk 3 tasks** (`EVD-03`, `DUP-01`–`DUP-05`, `SEC-01`, `SEC-02`, `COM-01`–`COM-04`, `QA-01`–`QA-03`) verified on real CPython 3.11.9 + disposable PostgreSQL/pgserver + Next.js 15:
- Added `01_Source_Code/Backend/tests/integration/test_draft_dedup_postgres.py` (`DUP-01` `~protected_sibling` filter, exact-match 0-embedding fast path, wrong-geo empty, `DUP-03` compatible vs incompatible image score) — **PASSED**.
- Added `COM-03` (safe public timeline, 404 on protected incident) and `COM-04` (`/my-follows` verified session + immediate unfollow) assertions to `test_incident_community_postgres.py` — **PASSED**.
- Checks: `ruff` 0 errors, `mypy` 0 errors (216 files), **12/12** Chunk 3 tests passed on PostgreSQL (91.91s), `demo_runtime_policy.py` passed, `demo_hackfusion_extensions.py` passed, `benchmark_draft_dedup.py` passed, frontend `eslint`/`tsc`/`npm test` (13/13)/`next build` (21/21 routes) passed, single Alembic head `0024_merge_heads`.
- Honest external prerequisites (not defects): `DUP-02` live multilingual model inference requires a pre-downloaded local model directory (`EMBEDDING_LOCAL_MODEL_DIR`); AI/embedding/WhatsApp providers remain on `mock` defaults until live API keys are provided.

## Chunk 2 of 3 complete (2026-12-30)

All **10/10 Chunk 2 tasks** are **`COMPLETE AND VERIFIED`** on real CPython 3.11.9 + disposable PostgreSQL/pgserver + Next.js 15:
- `WA-01`, `WA-02`, `WA-03`, `OFF-01`, `OFF-02`, `OFF-03`, `REC-01`, `REC-02`, `SLA-01`, `SLA-02`
- Added real PostgreSQL API assertions for `SLA-02` (citizen redaction without staff IDs, staff full owner history, wrong-dept `403`) in `test_complaint_escalation_postgres.py` and `pragma: no-cache` assertion in `test_verified_whatsapp_draft.py`.
- Checks: `ruff` 0 errors, `mypy` 0 errors (216 files), **12/12** Chunk 2 tests passed on PostgreSQL (81.63s), frontend `eslint`/`tsc`/`npm test`/`next build` passed.
- **Next task for Chunk 3:** Start at **`DUP-01`**.

## Chunk 1 of 3 complete (2026-12-30)

All **10/10 Chunk 1 tasks** are **`COMPLETE AND VERIFIED`** on real CPython 3.11.9 + disposable PostgreSQL/pgserver + Next.js 15:
- `POL-01`, `POL-02`, `POL-03`, `POL-04`, `INJ-01`, `INJ-02`, `TASK-01`, `TASK-02`, `EVD-02`, `EVD-01`
- Real bug caught & fixed in `POL-03`: attached `work_order_workflow` onto `ServiceContainer` (`01_Source_Code/Backend/app/api/container.py`) and passed directly in `01_Source_Code/Backend/app/api/v1/policy.py` (previously `getattr(..., None)` returned `None`, skipping `reroute_for_policy`).
- Added end-to-end PG test `test_pol03_and_pol04_reroute_work_orders_and_publish_realtime_event` in `01_Source_Code/Backend/tests/integration/test_runtime_policy_postgres.py`.
- Checks: `ruff` 0 errors, `mypy` 0 errors (216 files), all **14/14** Chunk 1 tests passed on PostgreSQL, `demo_runtime_policy.py` passed, frontend `lint`/`typecheck`/`npm test`/`next build` passed.
- **Next task for Chunk 2:** Start at **`WA-01`**.

### PR readiness status: **GREEN — Full CPython 3.11 + PostgreSQL (413/413) & Next.js (13/13, 21/21 routes) verification PASSED**

- **Backend:** `ruff` 0 errors, `mypy` 0 errors (216 files), `pytest` **413 passed, 0 failed, 0 skipped**, `alembic heads` = `0024_merge_heads (head)`, `demo_runtime_policy.py` PASS, `demo_hackfusion_extensions.py` PASS, `benchmark_draft_dedup.py` PASS.
- **Frontend:** `eslint` 0 warnings/errors, `tsc --noEmit` 0 errors, `npm test` **13/13 passed**, `npm run build` **21/21 routes passed**.
- **PostgreSQL 18.4 + pgvector `v0.8.1`:** Built from official source and enabled in `takrarsetu_dev`.
- **Next step:** Commit & push the verification fixes onto `feat/hackfusion-35-tasks-and-audit` when ready, and swap in live API keys later if deploying beyond mock defaults.

Latest completed additions since Batch 1:
- **DUP-02**: Real `LocalDiskEmbeddingProvider` (`local_files_only=True`, no auto-download) wired into `factory.py`; 4/4 direct tests passed.
- **DUP-03 / DUP-04**: `combine_image_and_text_score` wired into `preview_draft`; `pre_triage_duplicate_check` added to `UnifiedChannelIntakeService`.
- **DUP-05**: Upgraded 9-case multilingual synthetic benchmark (`01_Source_Code/Other_Files/scripts/benchmark_draft_dedup.py`) — P=1.0, R=0.6667, F1=0.80, 4/9 exact hits (44.4% avoided), 0.216 ms.
- **REC-02**: Advisory recurrence & uncertainty panel added to `01_Source_Code/Frontend/src/app/dashboard/incidents/page.tsx`.
- **COM-02**: `CommunityModerationPanel.tsx` added and mounted in `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx`.
- **TASK-02**: Added owner, blocked prerequisite count, frozen-task label, and supervisor/admin transfer form to `01_Source_Code/Frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`.
- **SLA-02**: Added `GET /staff/complaints/{id}/escalations` & redacted `GET /citizen/complaints/{id}/escalations` in `workflows.py`, plus `EscalationPanel.tsx` mounted on both staff and citizen detail pages.
- **COM-03**: Added `GET /community/incidents/{id}/timeline` (raw evidence kept private) and wired into `01_Source_Code/Frontend/src/app/track/community/page.tsx`.
- **COM-04**: Added `GET /community/my-follows` (verified WhatsApp session, honors unfollow immediately) and mounted followed-incidents list in `01_Source_Code/Frontend/src/app/track/community/page.tsx`.
- **File-level audit**: Written to [FILE_VERIFICATION.md](FILE_VERIFICATION.md).
- **All 35/35 tasks are now implemented.** Remaining step before merge: run full backend (`01_Source_Code/Backend/.venv-dev`: `ruff`, `mypy`, `pytest`, `demo_runtime_policy.py`) and frontend (`npm ci`, `lint`, `typecheck`, `build`).

- **Three bugs found & fixed during QA:**
  1. `01_Source_Code/Frontend/src/components/RuntimePolicyAdmin.tsx`: replaced nonexistent `latest.occurred_at` with `latest.event_id || latest.timestamp` (matching `RealtimeEventPayload`).
  2. `01_Source_Code/Frontend/src/app/track/whatsapp-evidence/page.tsx`: replaced invalid `<Notice tone="info">` with `<Notice tone="success">` and aligned duplicate-preview type to `candidates`.
  3. `01_Source_Code/Backend/app/core/config.py`: added `"local_disk"` to `Settings.embedding_provider` literal and added `embedding_local_model_dir`.
- **Complete and verified locally (no live DB/providers):** `REC-01` direct assertions, `EVD-02` unit assertions, `INJ-02` sanitizer assertions, `DUP-02` factory assertions, `DUP-03` helper, `DUP-05` synthetic benchmark (`01_Source_Code/Other_Files/scripts/benchmark_draft_dedup.py`, **3/8 exact fast-path hits = 37.5% avoided; mock only, not production accuracy/token savings**), `QA-02` offline demo (`01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py`), `QA-01` migration 0022 format wrap, Alembic chain integrity (23 migrations, single head `0023_incident_community`, zero duplicates/broken links), `py_compile` on all 20 modified/new Python files, and frontend `npm test` (13/13 passed).
- **Implemented but unverified on this Windows host (missing `01_Source_Code/Backend/.venv-dev` and `01_Source_Code/Frontend/node_modules`):** `SEC-01`, `SEC-02`, `POL-03`, `POL-04`, `EVD-03`, `WA-02`, `WA-03`, `DUP-01`, `DUP-04`, `COM-01`, `01_Source_Code/Other_Files/scripts/demo_runtime_policy.py`, `ruff`, `mypy`, full `pytest`, `eslint`, `tsc --noEmit`, and `npm run build`.
- **Remaining optional UI tasks:** `TASK-02`, `SLA-02`, `REC-02`, `COM-02`, `COM-03`, `COM-04`.
- **Inherited migration lint note:** `0010_phase4_activation_features.py` still has its historical import order (`alembic.op` before `sqlalchemy.dialects.postgresql`); left untouched per migration immutability rules.

## New-agent setup

Read [START_HERE.md](START_HERE.md) for environment setup, test commands and a paste-ready prompt.

## Next action

1. Create/activate `01_Source_Code/Backend/.venv-dev` (CPython 3.11) with `01_Source_Code/Backend/requirements-dev.txt` and run:
   - `python -m ruff check app tests`
   - `python -m mypy app`
   - `python -m pytest -q -p no:cacheprovider`
   - `python 01_Source_Code/Other_Files/scripts/demo_runtime_policy.py`
2. In `01_Source_Code/Frontend/`, run `npm ci && npm run lint && npm run typecheck && npm test && npm run build`.
3. Only after green runs and explicit human review, create a feature branch, commit, push, and open the PR. Live API keys remain on `mock` defaults until you provide them.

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
