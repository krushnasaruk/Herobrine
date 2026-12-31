# Phase 0 — Repository & Source-Data Audit (`HackFusion_New_Features_Plan.md`)

> **Historical document.** Audit made before the district hierarchy was built. For the current state, read the [README](../../README.md) and the [judging guide](../../JUDGING_GUIDE.md).

## 1. Git State
- **Branch:** `rebuild/takrarsetu-v2` (from `origin/main` `cf5fcbe`, tagged `baseline-pre-rebuild`)
- **Working tree:** Contains Phase 1–9 TakrarSetu rebuild changes (`0010`–`0012` migrations reconciled, `web_intake.py`, `stt.py`, `sentiment.py`, `work_orders_webhooks.py`, public trace, prototype context switcher).

## 2. Requirement-to-Code Matrix

| Plan Capability | Status | Existing / Reference Location | Action Needed |
|---|---|---|---|
| 1. Admin geography & offices | `EXTEND` | `origin/feature/routing-and-auth` (`models/hierarchy.py`, `postgres_hierarchy_repository.py`, `seed_nanded_hierarchy.py`) | Port into `rebuild/takrarsetu-v2` with additive migration `0013` (DB already at `0012`). |
| 2. Jurisdiction-aware routing | `EXTEND` | `origin/feature/routing-and-auth` (`services/routing_service.py`, `api/v1/hierarchy.py`) | Port and wire into `ComplaintService` & `tables.py` (`admin_unit_id`, `office_id`, `routing_explanation`). |
| 3. Officer eligibility & fair assignment | `REPAIR` / `EXTEND` | `origin/opencode-setup` (`models/assignment.py`, `assignment_repository.py`, `assignment_service.py`, `0011_assignment_engine.py`) | Port and connect to `hierarchy` offices & `department_officers` table. |
| 4. Six prototype personas & scope matrix | `EXTEND` | `origin/feature/routing-and-auth` (`services/authorization_service.py`) + `api/v1/auth.py` (`prototype-context`) | Port `authorization_service.py`, map 6 personas (`CITIZEN`, `LOCAL_OFFICER`, `LOCAL_SUPERVISOR`, `AUTHORITY_HEAD`, `COLLECTOR`, `SYSTEM_ADMIN`), add `DEMO MODE — NOT PRODUCTION AUTHENTICATION` banner. |
| 5. Role-specific workspaces | `EXTEND` | `01_Source_Code/Frontend/src/app/dashboard/**`, `/track/**` | Extend existing Next.js pages with persona switcher & role-scoped panels. |
| 6. Fair workload analytics | `EXTEND` | `01_Source_Code/Backend/app/api/v1/workflows.py`, `prediction/` | Add `/api/v1/analytics/fair-workload` with documented SQL definitions, sample sizes, and insufficient-data disclosures. |
| 7. Citizen resolution feedback & ratings | `MISSING` | None | Add `complaint_feedback` table (`0013`), `POST/GET /api/v1/citizen/complaints/{id}/feedback`, and UI on `/track/[complaintId]`. |
| 8. Nearby civic issues (privacy-safe) | `MISSING` | None | Add allowlisted `GET /api/v1/public/nearby-issues` (area aggregation, min-count threshold >= 3, sensitive excluded) + `/track/explore` list view. |
| 9. Lifecycle integration | `EXISTS` / `EXTEND` | `services/complaint_workflow_service.py` | Preserve single state machine; integrate office/assignment/feedback hooks. |
| 10. Admin data quality & config | `EXTEND` | `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx`, `api/v1/hierarchy.py` | Surface geography/office import status, unmapped jurisdictions, and officer roster completeness. |

## 3. Existing Datasets & Provenance
- `01_Source_Code/Database/datasets/official/department_directory.csv` (20 departments, synthetic/organiser official)
- `01_Source_Code/Database/datasets/official/grievance_category_master.csv` (30 categories, synthetic/organiser official)
- `01_Source_Code/Database/datasets/official/mock_grievance_history.csv` (800 historical cases, synthetic/organiser official)
- `01_Source_Code/Other_Files/scripts/seed_nanded_hierarchy.py` (on `origin/feature/routing-and-auth`: synthetic/verified Nanded district talukas, municipal bodies, offices, and mappings for prototype use)

## 4. Missing Authoritative Data (Disclosed)
- Official GIS polygon boundaries / ward-level coordinates for Nanded district are not in `01_Source_Code/Database/datasets/official/`. Per Section 11.1 & Section 16, the Nearby Civic Issues feature will use a **privacy-protected aggregated list by administrative unit/taluka** (never fabricating map markers or coordinates).

## 5. Baseline Test Results
- Backend: `ruff`, `mypy` (181 files), `pytest -q` (`270 passed`).
- Frontend: `eslint`, `tsc --noEmit`, `12` tests, `next build` passed.
