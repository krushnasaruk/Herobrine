# Judging guide

Where to find the evidence for each criterion of the [HackFusion 4.0 problem statement](https://hackfusion.in/problem-statement), and what is missing. Checked on 31 December 2026.

Code paths start at `01_Source_Code/Backend/app/`, test paths at `01_Source_Code/Backend/tests/`, unless they name another folder.

## Run it

After [step 1 of the installation](../06_Setup_Instructions/Installation_Guide.md), without an API key:

```bash
python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py
```

It runs all seven extensions with mock AI on a temporary database. The mock AI only matches keywords. New complaints need a real model: the [live demo](https://takrarsetu-web.pranavms09.workers.dev) uses Gemini.

Each extension also has its own database test, `test_extension_01_live_policy_change` to `test_extension_07_reopen_and_escalate`, in `integration/test_extension_cases_postgres.py`.

## Required deliverables

| Deliverable | Status | Where |
|---|---|---|
| Repository with README for mock APIs and architecture | Done | [README](../README.md), sections "Architecture" and "Mock APIs and data" |
| Public trace link | Partial | [Trace of a resolved routine case](https://takrarsetu-web.pranavms09.workers.dev/track/HF-2026-Q2SH4TNH/trace). Every non-sensitive case has a page at `/track/<complaint number>/trace`. It is our own redacted page. The Langfuse export (`infrastructure/observability.py`) is built and needs keys |
| Demo video, 2 to 5 minutes | Not recorded | |

## The three required scenarios, and escalation

| Scenario | What happens | Test |
|---|---|---|
| Routine case, handled automatically | The rules allow automation, the case is routed without a reviewer, and it is resolved when the citizen confirms | `test_routine_case_resolves_on_citizen_confirmation_with_recorded_confidence` in `unit/test_routing_and_confidence.py` |
| Sensitive case, kept for a person | Identity is hidden, a person reviews it, automatic closing is blocked | `test_sensitive_harassment_case_enforces_identity_hiding_and_human_review` in `unit/test_ai_orchestration_and_policy.py` |
| Duplicate | Reports are grouped into one incident and keep their own numbers | `test_phase6_duplicate_detection_concurrent_incidents_and_preservation` in `integration/test_phase6_pgvector_rag_and_api.py` |
| Escalation | A dispute, then a missed deadline, moves the case up once each | `test_dispute_and_deadline_advance_to_scoped_owners_once` in `integration/test_complaint_escalation_postgres.py` |

"Automatic" covers routing, work orders, reminders and escalation. The repair itself is done by people, and the citizen still confirms it.

## Evidence by criterion

### 1. Real-world problem understanding (20%)

- The case ends with the citizen's answer, not the officer's: `services/complaint_workflow_service.py`.
- Every level of the district works on a case and sees only its own area: `test_complete_grievance_hierarchy_rbac_routing_evidence_and_oversight`.
- Silence never counts as agreement: `test_urgent_silence_routes_once_and_does_not_close`.
- **Missing:** no survey of citizens or officers, and no pilot.

### 2. Technical quality and working agents (20%)

- Six agents with written contracts (`ai/agent_contracts.py`) run in a fixed LangGraph order (`ai/orchestration/`): `test_complaints_are_processed_once_grouped_and_traced`.
- The action agent can use allowed tools only: `test_tools_reject_everything_outside_the_allowlist`.
- All 24,000 supplied policy cases match a separate calculation: `test_every_supplied_case_gets_the_decision_its_csv_rows_describe`.
- CI: [701 backend and 36 website tests](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595503), [35 app tests](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595500), both at commit `dd748cd`. Later commits added more tests; newer runs are on the [Actions page](https://github.com/krushnasaruk/TakrarSetu/actions).
- **Missing:** a large accuracy test on complaints written by citizens.

### 3. Innovation and appropriate AI use (15%)

- A language model is used only where language is the problem. Rules decide the department, the deadline and the review: `policy/engine.py`.
- Rules change while the system runs, and open cases keep their number: `test_concurrent_activation_reconciles_case_once`.
- Reused and cropped repair photos are found: `test_reused_photos_are_found_across_cases`, `test_a_cut_out_from_any_part_is_found`.
- **Missing:** the late-case warning is weak (see the results below).

### 4. Feasibility and integration (15%)

- Website, app, Telegram, WhatsApp and phone calls share one intake: `channels/intake_service.py`.
- GitHub Actions tests `main` and then deploys the API and the website: [ci-cd.yml](../.github/workflows/ci-cd.yml).
- Tasks of several departments wait for each other: `test_only_verified_prerequisites_unlock_dependent_work`.
- **Missing:** department webhooks are simulated. WhatsApp and phone calls are not open to the public. The app has not been tried on a real phone.

### 5. Security, privacy and responsible AI (10%)

- A manipulated model cannot act: `test_hijacked_model_cannot_act_and_a_person_takes_over`.
- Instructions inside a complaint change nothing, and the real problem is kept: `test_water_intake_retains_issue_without_granting_access`.
- Without a confidence value nothing is automatic: `test_missing_confidence_stops_automation`.
- Priority comes from urgency, severity, mood and the estimated number of people affected, not from the number of reports: `compute_priority_breakdown` in `ai/sentiment.py`.
- **Missing:** names are not removed before text goes to Gemini. Phone numbers and e-mail addresses are.

### 6. Accessibility and inclusion (10%)

- A full complaint in Marathi: `test_complete_marathi_telegram_submission_and_backend_verification`.
- Every citizen text exists in Marathi and Hindi: `01_Source_Code/Frontend/tests/citizen_text.test.ts`.
- Phone calls in three languages, simulated: `test_caller_files_a_complaint_in_each_language`.
- Voice is transcribed or refused, never invented: `test_voice_note_is_transcribed_or_refused_but_never_invented`.
- **Missing:** Marathi and Hindi speech is not checked with real speakers.

### 7. Observability, traceability and demo quality (10%)

- AI actions are logged as `AI_SYSTEM` with a component and a reason: `test_ai_system_audit_entry_requires_component_and_reason`.
- Staff see every agent step on the **AI steps** page. The public page hides private fields: `test_public_trace_and_nearby_exclude_sensitive_and_private_fields`.
- **Missing:** the video and a live Langfuse link. The public page shows runs and their number of steps, not the content of each step.

## Measured results

| What | Data | Result |
|---|---|---|
| Complaint type, Gemini `gemini-3.5-flash-lite` | 120 clear complaints, 30 types, English, Hindi, Marathi and romanised | 120 right |
| Same, harder texts | 40 with typos, indirect wording, two problems at once, or no complaint | 38 right |
| Sensitive cases kept for a person | The 29 sensitive ones among these 160 | 29 |
| Days until solved, XGBoost | 100 latest solved cases of the organisers' synthetic history | Average error 3.30 days; simple median 3.69 |
| Late-case warning, same model | Same 100 cases | ROC AUC 0.63, median rule 0.59. It flags all of them, so it finds every late case but does not separate them |
| Duplicate check on a draft, without embeddings | 9 synthetic cases | Precision 1.00, recall 0.67 |

**How to read this:** the 160 complaints were written by an AI assistant for this test, so they are probably easier than real ones. Texts, answers and mistakes: [Sample_Test_Data](../04_Test_Cases/Sample_Test_Data/). Repeat it with `evaluate_ai_accuracy.py`, the model with `train_sla_model.py` and the duplicate check with `benchmark_draft_dedup.py`, all in `01_Source_Code/Other_Files/scripts/`. The [model manifest](../01_Source_Code/Backend/app/prediction/artifacts/sla-model-2.0.0/manifest.json) holds all its figures.

## More

[Architecture](Project_Docs/ARCHITECTURE.md) · [Compliance, row by row](Project_Docs/PS_EXTENSIONS_FINAL_COMPLIANCE.md) · [Security](Project_Docs/SECURITY.md) · [Demo script](Project_Docs/DEMO_GUIDE.md)
