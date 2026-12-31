# ER diagram

Made from `01_Source_Code/Backend/app/database/tables.py` by `01_Source_Code/Other_Files/scripts/generate_er_diagram.py`. Do not edit it by hand.

All 53 tables. Each box shows the keys only; the purpose of each table is in [DB-SCHEMA.md](DB-SCHEMA.md). A box without columns belongs to another diagram. Audit records and AI traces name a complaint without a foreign key, so they stay when anything else changes.

## District, departments and posts

```mermaid
erDiagram
    administrative_units {
        uuid id PK
        string unit_code UK
        uuid parent_id FK
    }
    departments {
        uuid id PK
        string department_code UK
    }
    offices {
        uuid id PK
        string office_code UK
        uuid administrative_unit_id FK
        uuid department_id FK
    }
    department_officers {
        uuid id PK
        string officer_id UK
        string department_code FK
    }
    user_assignments {
        uuid id PK
        uuid office_id FK
        uuid jurisdiction_unit_id FK
    }
    staff_accounts {
        string username PK
    }
    grievance_categories {
        uuid id PK
        string category_code UK
    }
    category_department_mappings {
        uuid id PK
        uuid category_id FK
        uuid department_id FK
    }
    administrative_units |o--o{ administrative_units : parent_id
    administrative_units ||--o{ offices : administrative_unit_id
    administrative_units ||--o{ user_assignments : jurisdiction_unit_id
    departments |o--o{ offices : department_id
    departments ||--o{ category_department_mappings : department_id
    departments ||--o{ department_officers : department_code
    grievance_categories ||--o{ category_department_mappings : category_id
    offices ||--o{ user_assignments : office_id
```

## Complaint and citizen

```mermaid
erDiagram
    categories {
        string code PK
    }
    complaints {
        uuid id PK
        string complaint_id UK
        string category_code FK
        uuid administrative_unit_id FK
        uuid assigned_office_id FK
        uuid public_unit_id FK
    }
    citizen_accounts {
        uuid id PK
        string phone UK
        string email UK
        string google_sub UK
        string firebase_uid UK
        uuid home_unit_id FK
    }
    complaint_communications {
        uuid id PK
        string complaint_id FK
    }
    citizen_verification_challenges {
        uuid challenge_id PK
        string complaint_id FK
    }
    conversation_sessions {
        uuid id PK
    }
    verified_whatsapp_drafts {
        string draft_key PK
        string token_hash UK
        string grant_hash UK
        string complaint_id FK
    }
    complaint_votes {
        uuid complaint_id PK, FK
        uuid citizen_id PK, FK
    }
    complaint_photos {
        uuid complaint_id PK, FK
    }
    complaint_photo_flags {
        uuid complaint_id PK, FK
        uuid citizen_id PK, FK
    }
    complaint_incident_proofs {
        uuid proof_id PK
        string complaint_id FK
    }
    administrative_units |o--o{ citizen_accounts : home_unit_id
    administrative_units |o--o{ complaints : administrative_unit_id
    administrative_units |o--o{ complaints : public_unit_id
    categories ||--o{ complaints : category_code
    citizen_accounts ||--o{ complaint_photo_flags : citizen_id
    citizen_accounts ||--o{ complaint_votes : citizen_id
    complaints |o--o{ complaint_incident_proofs : complaint_id
    complaints |o--o{ verified_whatsapp_drafts : complaint_id
    complaints ||--o{ citizen_verification_challenges : complaint_id
    complaints ||--o{ complaint_communications : complaint_id
    complaints ||--o{ complaint_photo_flags : complaint_id
    complaints ||--o{ complaint_votes : complaint_id
    complaints ||--o| complaint_photos : complaint_id
    offices |o--o{ complaints : assigned_office_id
```

## Work, evidence and escalation

```mermaid
erDiagram
    complaint_assignments {
        uuid assignment_id PK
        string complaint_id FK
    }
    work_orders {
        uuid work_order_id PK
        string work_order_ref UK
        string complaint_id FK
        uuid incident_id FK
    }
    work_order_dependencies {
        uuid task_id PK, FK
        uuid prerequisite_id PK, FK
    }
    work_order_events {
        biginteger id PK
        uuid task_id FK
    }
    department_webhook_deliveries {
        uuid delivery_id PK
        string idempotency_key UK
    }
    complaint_execution_evidence {
        string complaint_id PK, FK
        uuid evidence_id PK
    }
    complaint_resolution_reviews {
        biginteger sequence PK
        string complaint_id FK
    }
    complaint_completion_photos {
        uuid complaint_id PK, FK
    }
    complaint_fix_checks {
        uuid complaint_id PK, FK
        uuid citizen_id PK, FK
    }
    complaint_feedback {
        uuid feedback_id PK
        string complaint_id FK, UK
    }
    complaint_escalations {
        biginteger sequence PK
        string complaint_id FK
    }
    citizen_accounts ||--o{ complaint_fix_checks : citizen_id
    complaints ||--o{ complaint_assignments : complaint_id
    complaints ||--o{ complaint_escalations : complaint_id
    complaints ||--o{ complaint_execution_evidence : complaint_id
    complaints ||--o{ complaint_fix_checks : complaint_id
    complaints ||--o{ complaint_resolution_reviews : complaint_id
    complaints ||--o{ work_orders : complaint_id
    complaints ||--o| complaint_completion_photos : complaint_id
    complaints ||--o| complaint_feedback : complaint_id
    incidents |o--o{ work_orders : incident_id
    work_orders ||--o{ work_order_dependencies : prerequisite_id
    work_orders ||--o{ work_order_dependencies : task_id
    work_orders ||--o{ work_order_events : task_id
```

## Incidents and prediction

```mermaid
erDiagram
    incidents {
        uuid incident_id PK
        string incident_reference UK
    }
    incident_complaints {
        uuid id PK
        uuid incident_id FK
        string complaint_id FK
    }
    duplicate_candidates {
        uuid id PK
        string complaint_id FK
        string candidate_complaint_id FK
        uuid candidate_incident_id FK
    }
    incident_community_interactions {
        uuid id PK
        uuid incident_id FK
    }
    complaint_sla_predictions {
        uuid id PK
        string complaint_id FK
    }
    proactive_recommendations {
        uuid recommendation_id PK
        string complaint_id FK
        uuid incident_id FK
    }
    predictive_model_runs {
        uuid id PK
        string model_version UK
    }
    complaints |o--o{ proactive_recommendations : complaint_id
    complaints ||--o{ complaint_sla_predictions : complaint_id
    complaints ||--o{ duplicate_candidates : candidate_complaint_id
    complaints ||--o{ duplicate_candidates : complaint_id
    complaints ||--o{ incident_complaints : complaint_id
    incidents |o--o{ duplicate_candidates : candidate_incident_id
    incidents |o--o{ proactive_recommendations : incident_id
    incidents ||--o{ incident_community_interactions : incident_id
    incidents ||--o{ incident_complaints : incident_id
```

## Policy, AI and audit

```mermaid
erDiagram
    policy_versions {
        uuid id PK
        string version UK
    }
    policy_decisions {
        uuid decision_id PK
        string policy_version FK
    }
    complaint_runtime_policies {
        string complaint_id PK, FK
        string policy_version PK, FK
    }
    agent_jobs {
        uuid job_id PK
        string complaint_id FK
        string idempotency_key UK
    }
    ai_execution_traces {
        uuid event_id PK
    }
    audit_logs {
        uuid id PK
    }
    complaints ||--o{ agent_jobs : complaint_id
    complaints ||--o{ complaint_runtime_policies : complaint_id
    policy_versions ||--o{ complaint_runtime_policies : policy_version
    policy_versions ||--o{ policy_decisions : policy_version
```

## Case memory

```mermaid
erDiagram
    historical_imports {
        uuid id PK
        string source_version UK
    }
    historical_cases {
        uuid id PK
        string historical_case_id UK
    }
    historical_case_embeddings {
        uuid id PK
        string historical_case_id FK, UK
    }
    complaint_embeddings {
        uuid id PK
        string complaint_id FK, UK
    }
    embedding_staging {
        uuid id PK
    }
    complaints ||--o| complaint_embeddings : complaint_id
    historical_cases ||--o| historical_case_embeddings : historical_case_id
```

## Messages and operations

```mermaid
erDiagram
    notifications {
        uuid notification_id PK
        string complaint_id FK
    }
    notification_preferences {
        uuid id PK
    }
    webhook_events {
        uuid id PK
        string complaint_id FK
    }
    realtime_events {
        biginteger seq PK
        string event_id UK
    }
    worker_heartbeats {
        string worker_name PK
    }
    complaints |o--o{ notifications : complaint_id
    complaints |o--o{ webhook_events : complaint_id
```
