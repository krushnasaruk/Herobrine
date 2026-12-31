# Database Schema

PostgreSQL 16 or newer with `pgvector`, hosted on Supabase. Change the schema only through Alembic, not the Supabase dashboard. Migrations are in `01_Source_Code/Backend/alembic/versions/`, `0001` to `0033`. All tables and keys: [ER-DIAGRAM.md](ER-DIAGRAM.md). Never edit an applied migration; add a new one. The rest is in `ARCH.md` section 8.

## 1. Relations

```text
departments <- category_department_mappings -> grievance_categories
categories <- complaints
complaints <- complaint_communications, complaint_embeddings, complaint_sla_predictions,
              duplicate_candidates, incident_complaints, notifications,
              citizen_verification_challenges, proactive_recommendations, webhook_events
incidents  <- incident_complaints, duplicate_candidates, proactive_recommendations
policy_versions <- policy_decisions
historical_cases <- historical_case_embeddings
```

`audit_logs`, `policy_decisions.complaint_id` and `ai_execution_traces` refer to complaints by ID without a foreign key, so audit records stand alone.

## 2. Master data

| Table | Purpose | Key columns |
|---|---|---|
| `grievance_categories` | Official category rows | `category_code`, `category_name`, `is_sensitive`, `requires_identity_hiding`, `requires_human_review`, `auto_resolution_allowed`, `default_sla_days`, `is_active`, `source_version` |
| `departments` | Official department directory | `department_code`, `department_name`, `jurisdiction`, `taluka`, `contact_channel_metadata`, `mock_webhook_endpoint` |
| `category_department_mappings` | Which department handles a category | `category_id`, `department_id`, `default_assignee`, `priority`, `is_primary` |
| `categories` | The category key that complaints point to. Official rows hold the English name here; Hindi and Marathi come from `app/models/category_labels.py` | `code`, `label_en`, `label_hi`, `label_mr` |

Rules in the database: a sensitive category must need human review and cannot allow automatic resolution; SLA is 1 to 365 days; one active primary department per category.

After loading the official files: 30 categories, 20 departments, 30 mappings.

## 3. Complaints

**`complaints`**

| Group | Columns |
|---|---|
| Identity | `id`, `complaint_id` (HF-YYYY-XXXXXXXX), `submission_idempotency_key` |
| Citizen | `channel`, `channel_user_key`, `channel_identity_verified`, `language` |
| Content | `category_code`, `category_label`, `description`, `location`, `urgency` |
| Work | `status`, `assigned_department_code`, `assigned_officer_id`, `assigned_at` |
| Resolution | `resolution_summary`, `resolution_proposed_by`, `resolution_proposed_at`, `citizen_resolution_confirmed_at` |
| Dispute | `dispute_count`, `last_disputed_at`, `last_dispute_reason` |
| Time | `created_at`, `updated_at` |

Status values: `awaiting_review`, `under_review`, `clarification_requested`, `resolution_proposed`, `resolved`, `reopened`, `closed`.

**`complaint_communications`**: messages and notes. `visibility` separates `staff_only` from `citizen_visible`.

**`conversation_sessions`**: unfinished chat drafts, with `expires_at`.

**`citizen_verification_challenges`**: one-time codes. Only a hash is stored, with attempt and expiry limits.

## 4. AI, policy and audit

| Table | Purpose | Notes |
|---|---|---|
| `policy_versions` | Policy settings by version | One active version |
| `policy_decisions` | Each decision with reasons | Cannot be changed, deleted or truncated |
| `audit_logs` | Every action: `actor_type`, `component_id`, `confidence`, `reason`, `metadata`, `created_at` | Cannot be changed, deleted or truncated |
| `ai_execution_traces` | One row for each AI step | `status` must be `running`, `completed`, `failed`, `skipped` or `awaiting_human` |

AI actions use `actor_type = 'ai_system'` in `audit_logs`.

## 5. History, duplicates and prediction

| Table | Purpose |
|---|---|
| `historical_cases` | Past cases. The original columns that have no own field stay in `raw_record` |
| `historical_case_embeddings`, `complaint_embeddings` | `vector(384)` with an HNSW cosine index |
| `historical_imports` | Each import with checksum and counts |
| `duplicate_candidates` | Pairs with score, signals and explanation |
| `incidents`, `incident_complaints` | Groups of related complaints. Each complaint keeps its row |
| `predictive_model_runs` | Model versions, metrics, file checksum |
| `complaint_sla_predictions` | Predicted breach risk for each complaint |
| `proactive_recommendations` | Suggested actions. The database requires human approval |

After loading the official files: 800 historical cases and 800 vectors.

## 6. Messages and operations

| Table | Purpose |
|---|---|
| `notifications` | Outgoing messages with retries and delivery status |
| `notification_preferences` | Channel choices for each citizen |
| `webhook_events` | Incoming messages, used to ignore repeats |
| `worker_heartbeats` | Shows whether the worker is alive |

## 7. Official file to table

| File | Table |
|---|---|
| `department_directory.csv` | `departments` |
| `grievance_category_master.csv` | `grievance_categories`, `category_department_mappings` |
| `mock_grievance_history.csv` | `historical_cases` |

The history file has no Devanagari text, so search with Hindi or Marathi complaints depends on a multilingual embedding model.

`0016_voice_channel` adds `voice` to the five channel checks. Its downgrade fails while phone rows exist. Each call has one `conversation_sessions` row, deleted after 30 idle minutes.

`0017_citizen_community` adds the citizen app ([COMMUNITY.md](COMMUNITY.md)):

| Table | Purpose |
|---|---|
| `citizen_accounts` | `firebase_uid` (`0034`), home area, unverified `contact_phone` (`0035`). Older rows without `firebase_uid` cannot sign in |
| `complaint_votes` | One row for each complaint and account, value -1 or 1 |
| `complaint_photos` | One JPEG for each complaint, with place, accuracy, time taken and received, and who hid it |
| `complaint_photo_flags` | One flag for each complaint and account |
| `complaint_fix_checks` | One "is it fixed" answer for each complaint and account; only answers after the latest proposed fix count |

`complaints.is_public` is false by default. `public_unit_id` (`0035`) is the feed of a shared phone call.

## 8. Agent runtime

| Change | Purpose |
|---|---|
| `agent_jobs` (`0016_agent_jobs_and_staging`) | One durable job for each saved complaint, with lease, attempts and checkpoint |
| `embedding_staging` (same migration) | New vectors wait here until all are ready; replaced ones stay for a rollback |
| `complaints.ai_summary` (`0017_complaint_ai_summary`) | The model's summary. Staff only, may be empty, hidden for protected cases |

## 9. Rules for changes

1. Additive only. Keep constraints and triggers.
2. Keep department isolation in every new query.
3. No raw personal data in audit, trace or prediction tables.
4. Test the migration up and down on an empty database (`tests/integration/test_migrations.py`).

Three lines start from `0015`: `0016_voice_channel` with `0017_citizen_community`, `0016_resolution_review` to `0023_incident_community`, and the two agent migrations above. `0024_merge_heads` and `0025_merge_agent_heads` join them and change no table. `0026_citizen_incident_proofs` adds `complaint_incident_proofs`: a citizen's photo, video or voice proof, its hash and the model's reading. `0027_proof_constraint_names` renames its checks. `0029_google_citizen_accounts` and `0030_email_citizen_accounts` add sign-in ways; their downgrades delete accounts that only use them. `0031_completion_public_photos` adds `complaint_completion_photos`. `0029_fix_checks` adds `complaint_fix_checks`. `0032_merge_fix_checks` joins both lines. `0033_staff_accounts` (head) adds `staff_accounts`: sign-in, role, password hash, lock. `0028_community_photos_follows`: `incident_community` rows can hold a reviewed `photo`, and a follow keeps `recipient_ref` and `notified_status` while it is active. Its downgrade deletes community photos.
