# Baseline audit: problem statement and seven extensions

> **Historical document.** State before the extension work of 30 December 2026. For the current state, read the [README](../README.md) and the [judging guide](../JUDGING_GUIDE.md).

State before the work of this session. The state after it is in [PS_EXTENSIONS_FINAL_COMPLIANCE.md](PS_EXTENSIONS_FINAL_COMPLIANCE.md).

## 1. Revision and environment

- Commit `46c2ce5`, equal to `main` of the `new-` repository. Audit date 2026-12-30. Untracked: `Extensions 1.pdf`, the audit brief.
- Windows 11, Python 3.11, Node 24, Flutter without an Android SDK, 15.7 GB memory with about 3 GB free, no dedicated GPU.
- PostgreSQL: Supabase for the running app, and a disposable `pgserver` for tests. Migration head `0028_community_photos_follows`.
- AI in use: Gemini `gemini-3.5-flash-lite`, local e5 embeddings, local Whisper. Ollama with `qwen3.5:4b` is installed but not used.

## 2. Sources

| Source | Read |
|---|---|
| `Extensions 1.pdf` | Yes, all three pages. All seven are required. Deployment is not. |
| `04_Test_Cases/Sample_Test_Data/policy_updates` (V2, V3, V4, `invalid_V3`) | Yes |
| https://hackfusion.in/problem-statement | **No.** The page is empty without a browser. PS rows below follow the summary in the audit brief. |
| `PLAN_AGENT.md`, `AGENT_HANDOFF.md`, `SIX_AGENT_IMPLEMENTATION_PROMPT.md` | Not in the repository |

## 3. Architecture

Web, Telegram, WhatsApp, phone and the mobile app share one FastAPI intake, one policy engine, one PostgreSQL database and one staff dashboard. Six agents run in a durable queue after submission. See [ARCHITECTURE.md](ARCHITECTURE.md).

## 4. Problem statement

Test names are in `01_Source_Code/Backend/tests`. The full suite passed at this commit: 467 unit, 114 database.

| ID | Requirement | Status | Evidence or gap |
|---|---|---|---|
| PS-01 | Text intake in three languages | VERIFIED | `test_complete_marathi_telegram_submission…`, `test_web_chat_asks_for_missing_details…`; live Gemini rehearsals in English and Marathi |
| PS-01V | Voice | PARTIAL | Real local Whisper (`test_real_whisper_hears_the_words…`). Spoken Marathi and Hindi not checked with real speakers. |
| PS-01C | Confirmation first | VERIFIED | `test_complaint_record_enforces_confirmation_invariant` |
| PS-02 | Policy master and gate | VERIFIED | `test_policy_all_deterministic_rules…`, `test_low_and_missing_confidence…`, `test_category_that_became_sensitive_is_blocked…` |
| PS-03 | Case memory | VERIFIED | `test_phase6_pgvector_800_import…`, `test_real_e5_retrieves_relevant_cases…` |
| PS-04 | Duplicates | VERIFIED | `test_phase6_duplicate_detection…`, `test_same_place_and_category_do_not_make_a_duplicate…` |
| PS-05 | Prediction | VERIFIED | `test_phase7_postgres_end_to_end…` |
| PS-06 | Real actions | VERIFIED | `test_tools_reject_everything_outside_the_allowlist`. Department webhooks are simulated by design. |
| PS-08 | `AI_SYSTEM` audit | VERIFIED | `test_ai_system_audit_entry_requires_component_and_reason` |
| PS-09 | Observability and public link | PARTIAL | Own redacted public trace works. Langfuse code exists but is off: no account keys. |
| PS-10 | Screens | PARTIAL | Every button has an action and every link has a page. No screens for collector or authority head. |
| PS-10D | Dispute | VERIFIED | `test_dispute_and_deadline_advance…` |
| PS-11 | Responsible AI | VERIFIED | `test_hijacked_model_cannot_act…` |
| PS-12 | Demo evidence | PARTIAL | Scripts exist. No video. |
| ZERO | One local model, no cloud AI | NOT_IMPLEMENTED | The team chose Gemini. This conflicts with the brief. |

## 5. Extensions

`01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py` and `01_Source_Code/Other_Files/scripts/demo_runtime_policy.py` both passed on a fresh PostgreSQL during this audit.

| ID | Requirement | Status | Evidence or gap |
|---|---|---|---|
| EXT-01 | Live policy V2 to V4 | PARTIAL | Works. The 24,000 supplied policy cases are never checked by a test. |
| EXT-01I | Four invalid files | VERIFIED | All four rejected, V2 stayed active |
| EXT-02 | Prompt injection | VERIFIED | `test_water_intake_retains_issue_without_granting_access` |
| EXT-03 | Dependencies and loops | VERIFIED | `test_only_verified_prerequisites_unlock…`, `test_return_transfer_freezes_task…` |
| EXT-04 | Field evidence | VERIFIED | `test_a_cut_out_from_any_part_is_found`, `test_gps_in_another_city_is_flagged…` |
| EXT-05 | Offline and silent citizens | VERIFIED | `test_reminders_follow_cadence…`, `test_urgent_silence_routes_once…` |
| EXT-06 | Recurrence | VERIFIED | `test_rec01_*`, `test_rec02_*` |
| EXT-07 | Escalation | VERIFIED | `test_demo_staff_own_tasks_loops_and_escalations` |

## 6. Policy package

| Snapshot | Applies in order | Open case keeps its ID and start date | Supplied cases checked |
|---|---|---|---|
| V2 | Yes | Yes | No |
| V3 | Yes | Yes | No |
| V4 | Yes | Yes | No |

The running database still uses the V1 rules.

## 7. Security findings

1. **High:** opening any `/dashboard` page without signing in silently creates a supervisor session, when developer sign-in is on (`AppShell.tsx`). The backend refuses this in production.
2. **High:** no production sign-in for staff, and none for first-time citizens on the web. There is no Google sign-in.
3. **Medium:** nothing looks for reports with false or repeated locations.
4. Low: the Supabase Data API setting must be checked by hand.

## 8. Gaps in the order of work

| Priority | Gap | Owner list |
|---|---|---|
| P0 | Remove the silent supervisor session | Krushna |
| P0 | Check all 24,000 policy cases | Shivam |
| P1 | Google sign-in, and web accounts for citizens | Krushna |
| P1 | Collector and authority head: sign-in, scope, screen | Samy |
| P1 | Location spam signals for officers, never a rejection | Shivam |
| P2 | One page that shows the problem statement and all extensions visually | Krushna |
| P2 | CI, APK build, deployment workflow, app page, WhatsApp setup check | Pranav |
| P2 | ER diagram generated from the real tables | Shivam |
| P3 | Langfuse public link, video, spoken-language tests, Meta and Google accounts | External |

## 9. Risks

- Account columns change in a new forward migration (`0029`). Existing phone accounts keep working.
- Google sign-in needs a client ID that only the owner can create.
- Moving the AI to local Qwen on this computer would leave almost no free memory. It is not changed without the owner's decision.
