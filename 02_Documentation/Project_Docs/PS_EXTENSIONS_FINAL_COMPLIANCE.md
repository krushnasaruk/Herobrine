# Final compliance: problem statement and seven extensions

State after the work of 30 December 2026. State before it: [baseline](PS_EXTENSIONS_AUDIT_BASELINE.md).

**Result:** all seven extensions are verified on this computer. The problem statement is **not** 100% complete: five rows below are partial. The evidence for each judging criterion is in the [judging guide](../JUDGING_GUIDE.md).

## 1. Revision and checks

Branch `feat/complete-seven-extensions`, on top of commit `46c2ce5`, merged with `main` at `0defff5` (PR #10). The list of changed files is at the end.

| Check | Command | Result |
|---|---|---|
| Unit tests | `pytest tests/unit`, on a copy with only the files that belong in Git | 490 passed, after merging PR #10 |
| Database tests | `pytest tests/integration`, on real PostgreSQL | 132 passed, after merging PR #10 |
| Style and types | `ruff check app tests`, `mypy app` | Clean. `mypy` on the test files too shows 58 errors, mostly in older tests |
| Website | `npm run lint`, `typecheck`, `test`, `build` | Clean, 16 tests |
| Cloudflare proxy | `npm run typecheck`, `npm test` | Clean, 6 tests |
| Android app | `flutter test` | 14 passed before this work. The app did not change |
| All extensions | `01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py` | "All seven extensions passed" |
| Policy V2 to V4 | `01_Source_Code/Other_Files/scripts/demo_runtime_policy.py` | Passed |
| Links and buttons | Every `href` and `<button>` in `01_Source_Code/Frontend/src` | Every link has a page, every button has an action |

These checks ran with a simulated AI model, except where a row says otherwise. The GitHub workflows had not run on this work when the report was written.

## 2. Problem statement

Tests are in `01_Source_Code/Backend/tests`. Paths start at `01_Source_Code/Backend/app` unless they start with `frontend`.

| ID | Requirement | Status | Code | Test or evidence | What remains |
|---|---|---|---|---|---|
| PS-01 | Text in three languages | VERIFIED | `channels/`, `ai/` | `test_complete_marathi_telegram_submission…`; earlier live Gemini runs in English and Marathi | |
| PS-01V | Voice | PARTIAL | `ai/local_models.py` | `test_real_whisper_hears_the_words…` | Spoken Marathi and Hindi with real speakers |
| PS-01C | Confirmation first | VERIFIED | `channels/intake_service.py` | `test_complaint_record_enforces_confirmation_invariant` | |
| PS-02 | Policy, sensitive cases, confidence | VERIFIED | `policy/` | `test_policy_all_deterministic_rules…`, `test_every_supplied_case_gets_the_decision…` | |
| PS-03 | Case memory | VERIFIED | `historical/`, `embeddings/` | `test_phase6_pgvector_800_import…`, `test_real_e5_retrieves…` | |
| PS-04 | Duplicates | VERIFIED | `historical/services/` | `test_phase6_duplicate_detection…` | |
| PS-05 | Prediction | VERIFIED | `prediction/` | `test_phase7_postgres_end_to_end…` | |
| PS-06 | Real actions | VERIFIED | `services/` | `test_tools_reject_everything_outside_the_allowlist` | Department webhooks are simulated, as the brief asks |
| PS-08 | `AI_SYSTEM` audit | VERIFIED | `models/audit.py`, `infrastructure/audit.py` | `test_ai_system_audit_entry_requires_component_and_reason` | |
| PS-09 | Observability and public link | PARTIAL | `services/observability_service.py` | Redacted public trace works, [example](https://takrarsetu-web.pranavms09.workers.dev/track/HF-2026-Q2SH4TNH/trace) | Langfuse needs keys |
| PS-10 | Screens | VERIFIED | `01_Source_Code/Frontend/src/app/` | Seen on desktop and phone size, collector and senior officer included | |
| PS-10D | Dispute | VERIFIED | `services/complaint_workflow_service.py` | `test_dispute_and_deadline_advance_to_scoped_owners_once` | |
| PS-11 | Responsible AI | VERIFIED | `policy/`, `ai/` | `test_hijacked_model_cannot_act…` | |
| PS-12 | Demo evidence | PARTIAL | `01_Source_Code/Other_Files/scripts/demo_*.py` | Scripts pass | The video |
| XCH | Telegram and web in one dashboard | PARTIAL | `channels/telegram/` | `test_telegram_flow.py`, one real Telegram complaint | Voice and closing on the real bot |
| PRIV | Privacy | PARTIAL | `services/` | Identity hidden in staff views, trace and logs | Names are not removed before text goes to Gemini |
| ZERO | One local model, no cloud AI | NOT REQUIRED | `ai/providers/` | | This row came from our own audit brief, not from the organisers. See section 6 |

## 3. Seven extensions

| ID | Requirement | Status | Code | Test |
|---|---|---|---|---|
| EXT-01 | Live policy V2 to V4 | VERIFIED | `policy/`, `api/v1/policy.py` | `test_concurrent_activation_reconciles_case_once`, `test_policy_change_moves_open_work_to_the_new_department` |
| EXT-01I | Four invalid files | VERIFIED | Same | `demo_runtime_policy.py`: all refused, V2 stays active |
| EXT-02 | Prompt injection | VERIFIED | `ai/` | `test_water_intake_retains_issue_without_granting_access`, `test_ocr_document_prose_routes_through_advisory_boundary` |
| EXT-03 | Dependencies and loops | VERIFIED | `services/` (work orders) | `test_only_verified_prerequisites_unlock_dependent_work`, `test_return_transfer_freezes_task_for_supervisor` |
| EXT-04 | Field evidence | VERIFIED | `services/evidence_assessment.py` | `test_reused_photos_are_found_across_cases`, `test_a_cut_out_from_any_part_is_found` |
| EXT-05 | Offline and silent citizens | VERIFIED | `worker.py`, `01_Source_Code/Frontend/src/lib/` | `test_reminders_follow_cadence…`, `test_urgent_silence_routes_once_and_does_not_close` |
| EXT-06 | Recurrence | VERIFIED | `prediction/` | `test_rec01_*`, `test_rec02_*` |
| EXT-07 | Reopen and escalate | VERIFIED | `services/` (escalation) | `test_demo_staff_own_tasks_loops_and_escalations`, `test_unknown_area_goes_to_the_human_queue_not_to_a_guess` |

### Policy package

| Version | Applies in order | Open case keeps ID and start date | Supplied cases |
|---|---|---|---|
| V2, V3, V4 | Yes | Yes | All 24,000 in `policy_cases.csv` match a separate calculation from the CSV rules (`test_supplied_policy_cases.py`) |

The case files are read by the test only. They are never imported.

## 4. Added in this work

| List | Added |
|---|---|
| Krushna | Google and email sign-in, a citizen dashboard with every function of the app, `/features` with every capability and all seven extensions, no more automatic supervisor session |
| Samy | Collector and senior officer: sign-in, limited area, `/dashboard/district`, instructions that reach the responsible person |
| Pranav | APK build and type checks on GitHub (`app.yml`, next to the team's `ci-cd.yml`), `/app` page and texts, WhatsApp guide and a list of missing settings on the Admin page |
| Shivam | [ER diagram](ER-DIAGRAM.md) from the real tables, `/policies`, the 24,000 case check, false-location checks |

Location checks only inform staff. They never reject or delay a complaint.

## 5. Blockers that need the owner

| Needed | Unlocks | How |
|---|---|---|
| Administrator name and password | Staff accounts | [STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md) |
| Public address and four Meta values | WhatsApp | [WHATSAPP_SETUP.md](WHATSAPP_SETUP.md) |
| Cloudflare account on the paid plan | Public API and website | [DEPLOYMENT.md](DEPLOYMENT.md), section 6 |
| Langfuse keys | Public Langfuse link | `.env.example` |
| Twilio account | Phone calls | [DEPLOYMENT.md](DEPLOYMENT.md), section 5 |
| Marathi and Hindi speakers | Voice check | Send voice notes to the bot |
| A recording | Demo video | Follow the two demo scripts |
| Migrations `0029` and `0030`, demo posts, V2 to V4 on the live database | Google and email accounts, collector, live escalation | `alembic upgrade head`, `01_Source_Code/Other_Files/scripts/seed_demo_staff.py`, then **Admin** |

The rows in section 2 follow our own audit brief. The rubric, the deliverables and the rule on models were compared with the [official page](https://hackfusion.in/problem-statement) on 31 December 2026.

## 6. Gemini or a local model

The official problem statement does not ask for a local model. Its example of an AI log entry names "gpt-4o / gemini". Our own audit brief had asked for one local Qwen model. The team chose Gemini `gemini-3.5-flash-lite`. Another service with the same interface, also a local one, can be set through `AI_PROVIDER=openai_compatible` and `AI_BASE_URL`. No local language model was tested with this version.

## 7. Changed files

- `.env.example`
- `.github/workflows/app.yml`
- `02_Documentation/Project_Docs/FEATURE_GUIDE.md`
- `.github/workflows/ci-cd.yml`
- `ARCH.md`
- `01_Source_Code/Backend/alembic/versions/0029_google_citizen_accounts.py`
- `01_Source_Code/Backend/app/api/dependencies.py`
- `01_Source_Code/Backend/app/api/v1/auth.py`
- `01_Source_Code/Backend/app/api/v1/district.py`
- `01_Source_Code/Backend/app/api/v1/master_data.py`
- `01_Source_Code/Backend/app/api/v1/meta.py`
- `01_Source_Code/Backend/app/api/v1/notifications.py`
- `01_Source_Code/Backend/app/api/v1/ops.py`
- `01_Source_Code/Backend/app/api/v1/realtime.py`
- `01_Source_Code/Backend/app/api/v1/router.py`
- `01_Source_Code/Backend/app/core/config.py`
- `01_Source_Code/Backend/app/core/security.py`
- `01_Source_Code/Backend/app/database/tables.py`
- `01_Source_Code/Backend/app/infrastructure/postgres_community_repository.py`
- `01_Source_Code/Backend/app/models/enums.py`
- `01_Source_Code/Backend/app/realtime/broker.py`
- `01_Source_Code/Backend/app/schemas/community.py`
- `01_Source_Code/Backend/app/schemas/phase8.py`
- `01_Source_Code/Backend/app/schemas/system.py`
- `01_Source_Code/Backend/app/services/district_overview.py`
- `01_Source_Code/Backend/app/services/google_identity.py`
- `01_Source_Code/Backend/app/services/location_signals.py`
- `01_Source_Code/Backend/pyproject.toml`
- `01_Source_Code/Backend/requirements.txt`
- `01_Source_Code/Backend/tests/integration/test_dev_login.py`
- `01_Source_Code/Backend/tests/integration/test_district_and_google_postgres.py`
- `01_Source_Code/Backend/tests/integration/test_seven_extensions_postgres.py`
- `01_Source_Code/Backend/tests/unit/test_er_diagram.py`
- `01_Source_Code/Backend/tests/unit/test_google_identity.py`
- `01_Source_Code/Backend/tests/unit/test_location_signals.py`
- `01_Source_Code/Backend/tests/unit/test_supplied_policy_cases.py`
- `02_Documentation/Project_Docs/APP_MARKETING.md`
- `02_Documentation/Project_Docs/ARCHITECTURE.md`
- `02_Documentation/Project_Docs/DB-SCHEMA.md`
- `02_Documentation/Project_Docs/DEPLOYMENT.md`
- `02_Documentation/Project_Docs/ER-DIAGRAM.md`
- `02_Documentation/Project_Docs/STAFF_ACCOUNTS.md` and `02_Documentation/Project_Docs/FIREBASE_SIGN_IN.md` (replaced `GOOGLE_SIGN_IN.md`)
- `02_Documentation/Project_Docs/PS_EXTENSIONS_AUDIT_BASELINE.md`
- `02_Documentation/Project_Docs/PS_EXTENSIONS_FINAL_COMPLIANCE.md`
- `02_Documentation/Project_Docs/README.md`
- `02_Documentation/Project_Docs/SECURITY.md`
- `02_Documentation/Project_Docs/UI-UX.md`
- `02_Documentation/Project_Docs/WHATSAPP_SETUP.md`
- `01_Source_Code/Frontend/next.config.ts`
- `01_Source_Code/Frontend/src/app/app/page.tsx`
- `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx`
- `01_Source_Code/Frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`
- `01_Source_Code/Frontend/src/app/dashboard/district/page.tsx`
- `01_Source_Code/Frontend/src/app/dashboard/supervisor/page.tsx`
- `01_Source_Code/Frontend/src/app/features/page.tsx`
- `01_Source_Code/Frontend/src/app/login/page.tsx`
- `01_Source_Code/Frontend/src/app/page.tsx`
- `01_Source_Code/Frontend/src/app/policies/page.tsx`
- `01_Source_Code/Frontend/src/components/AppShell.tsx`
- `01_Source_Code/Frontend/src/components/GoogleButton.tsx` (removed later)
- `01_Source_Code/Frontend/src/components/landing/SiteHeader.tsx`
- `01_Source_Code/Frontend/src/components/LocationSignals.tsx`
- `01_Source_Code/Frontend/src/components/PublicNav.tsx`
- `01_Source_Code/Frontend/src/components/WhatsAppSetup.tsx`
- `01_Source_Code/Frontend/src/lib/roles.ts`
- `01_Source_Code/Frontend/src/lib/signInOptions.ts`
- `01_Source_Code/Frontend/src/lib/types.ts`
- `01_Source_Code/Frontend/tests/roles.test.ts`
- `HACKFUSION_PS_EXTENSIONS_AUDIT_AND_COMPLETION.md`
- `progress.md`
- `README.md`
- `01_Source_Code/Other_Files/scripts/generate_er_diagram.py`
- `01_Source_Code/Other_Files/scripts/seed_demo_staff.py`
