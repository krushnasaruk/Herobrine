# Restart checkpoint

## Current state

Final implementation & readiness report written to [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md). Branch `main` (`8886b6b`), all changes preserved uncommitted (`git diff --check` clean; `.env` untouched; single Alembic head `0023_incident_community`).

### PR readiness status: **CONDITIONAL — code & checkpoints ready; run full suites in CPython 3.11 / `backend/.venv-dev` and `frontend/node_modules` before merge**

Latest completed additions since Batch 1:
- **DUP-02**: Real `LocalDiskEmbeddingProvider` (`local_files_only=True`, no auto-download) wired into `factory.py`; 4/4 direct tests passed.
- **DUP-03 / DUP-04**: `combine_image_and_text_score` wired into `preview_draft`; `pre_triage_duplicate_check` added to `UnifiedChannelIntakeService`.
- **DUP-05**: Upgraded 9-case multilingual synthetic benchmark (`scripts/benchmark_draft_dedup.py`) — P=1.0, R=0.6667, F1=0.80, 4/9 exact hits (44.4% avoided), 0.216 ms.
- **REC-02**: Advisory recurrence & uncertainty panel added to `frontend/src/app/dashboard/incidents/page.tsx`.
- **COM-02**: `CommunityModerationPanel.tsx` added and mounted in `frontend/src/app/dashboard/admin/page.tsx`.
- **TASK-02**: Added owner, blocked prerequisite count, frozen-task label, and supervisor/admin transfer form to `frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`.
- **SLA-02**: Added `GET /staff/complaints/{id}/escalations` & redacted `GET /citizen/complaints/{id}/escalations` in `workflows.py`, plus `EscalationPanel.tsx` mounted on both staff and citizen detail pages.
- **COM-03**: Added `GET /community/incidents/{id}/timeline` (raw evidence kept private) and wired into `frontend/src/app/track/community/page.tsx`.
- **COM-04**: Added `GET /community/my-follows` (verified WhatsApp session, honors unfollow immediately) and mounted followed-incidents list in `frontend/src/app/track/community/page.tsx`.
- **File-level audit**: Written to [FILE_VERIFICATION.md](FILE_VERIFICATION.md).
- **All 35/35 tasks are now implemented.** Remaining step before merge: run full backend (`backend/.venv-dev`: `ruff`, `mypy`, `pytest`, `demo_runtime_policy.py`) and frontend (`npm ci`, `lint`, `typecheck`, `build`).

- **Three bugs found & fixed during QA:**
  1. `frontend/src/components/RuntimePolicyAdmin.tsx`: replaced nonexistent `latest.occurred_at` with `latest.event_id || latest.timestamp` (matching `RealtimeEventPayload`).
  2. `frontend/src/app/track/whatsapp-evidence/page.tsx`: replaced invalid `<Notice tone="info">` with `<Notice tone="success">` and aligned duplicate-preview type to `candidates`.
  3. `backend/app/core/config.py`: added `"local_disk"` to `Settings.embedding_provider` literal and added `embedding_local_model_dir`.
- **Complete and verified locally (no live DB/providers):** `REC-01` direct assertions, `EVD-02` unit assertions, `INJ-02` sanitizer assertions, `DUP-02` factory assertions, `DUP-03` helper, `DUP-05` synthetic benchmark (`scripts/benchmark_draft_dedup.py`, **3/8 exact fast-path hits = 37.5% avoided; mock only, not production accuracy/token savings**), `QA-02` offline demo (`scripts/demo_hackfusion_extensions.py`), `QA-01` migration 0022 format wrap, Alembic chain integrity (23 migrations, single head `0023_incident_community`, zero duplicates/broken links), `py_compile` on all 20 modified/new Python files, and frontend `npm test` (13/13 passed).
- **Implemented but unverified on this Windows host (missing `backend/.venv-dev` and `frontend/node_modules`):** `SEC-01`, `SEC-02`, `POL-03`, `POL-04`, `EVD-03`, `WA-02`, `WA-03`, `DUP-01`, `DUP-04`, `COM-01`, `scripts/demo_runtime_policy.py`, `ruff`, `mypy`, full `pytest`, `eslint`, `tsc --noEmit`, and `npm run build`.
- **Remaining optional UI tasks:** `TASK-02`, `SLA-02`, `REC-02`, `COM-02`, `COM-03`, `COM-04`.
- **Inherited migration lint note:** `0010_phase4_activation_features.py` still has its historical import order (`alembic.op` before `sqlalchemy.dialects.postgresql`); left untouched per migration immutability rules.

## New-agent setup

Read [START_HERE.md](START_HERE.md) for environment setup, test commands and a paste-ready prompt.

## Next action

1. Create/activate `backend/.venv-dev` (CPython 3.11) with `backend/requirements-dev.txt` and run:
   - `python -m ruff check app tests`
   - `python -m mypy app`
   - `python -m pytest -q -p no:cacheprovider`
   - `python scripts/demo_runtime_policy.py`
2. In `frontend/`, run `npm ci && npm run lint && npm run typecheck && npm test && npm run build`.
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
