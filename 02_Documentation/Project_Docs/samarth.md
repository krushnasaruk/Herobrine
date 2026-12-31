# Samarth — Development Work Log

# Project Overview — AI-Powered Grievance Redressal Platform

## Why are we building this?

We are building an AI-powered grievance redressal platform for Nanded district, Maharashtra, intended to help citizens submit complaints and help district administration manage and resolve them efficiently.

Currently, our goal is to move beyond a basic complaint submission portal.

The platform should:
- Allow citizens to submit grievances through voice or text in Marathi, Hindi, and English.
- Use AI to understand, classify, and recommend the appropriate department for each complaint.
- Route complaints to the appropriate officer based on administrative jurisdiction and responsibility.
- Distribute complaint workload instead of sending every complaint to one officer.
- Give supervisors and senior authorities visibility into complaint progress and administrative performance.
- Support district-level monitoring and escalation.

## Why are we changing the existing system?

A district has multiple administrative levels. For example, a rural complaint may need to be handled at the Gram Panchayat level, escalated to the Taluka level when necessary, and reviewed at the Zilla Parishad or district level depending on its subject and responsibility.

Similarly, urban complaints may belong to a municipal department, zone, or municipal authority.

A single generic officer/supervisor structure is insufficient for this. We need:
- Clear administrative hierarchy.
- Office and jurisdiction mapping.
- Role-based permissions.
- Structured complaint routing.
- Proper workload distribution and escalation.

**Important:** The platform must enforce these permissions and jurisdiction boundaries in the backend, not merely hide dashboard options in the frontend.

## Development Roadmap — Five PRs

### PR1 — Canonical Role Compatibility Layer
**Purpose:** Establish a consistent role system without breaking existing functionality.

- Introduce six canonical roles.
- Preserve existing legacy role compatibility.
- Add backend and frontend normalization helpers.
- Add compatibility tests.

**Status:** Ready for human review.

### PR2 — Administrative Hierarchy and Database Foundation
**Purpose:** Build the geographical and organizational foundation required for complaint routing.

- Add administrative units for rural and urban structures.
- Add office and user-assignment structures.
- Support district, taluka, Gram Panchayat, village, municipal, and ward/zone relationships as appropriate.
- Add synthetic Nanded seed data for development and testing.
- Preserve existing complaint records and database compatibility.

### PR3 — Hierarchical Authorization and Intelligent Complaint Routing
**Purpose:** Ensure every complaint reaches the correct office and authorized staff.

- Implement backend jurisdiction-based access control.
- Enforce office, department, and administrative hierarchy boundaries.
- Route complaints using category, department, and jurisdiction.
- Distribute workloads among eligible officers.
- Implement the correct escalation path.
- Add tests for unauthorized cross-jurisdiction access and routing.
- Fix existing department-scope authorization issues.

### PR4 — Frontend Dashboards and Administrative Management
**Purpose:** Make the new hierarchy usable through the application interface.

- Add structured location selection for citizens.
- Build dashboards and navigation for the six canonical roles.
- Add administrative user, office, and assignment management.
- Provide appropriate views for officers, supervisors, authority heads, and the Collector.
- Preserve existing workflows during migration.

### PR5 — Escalation, Regression Testing and Cleanup
**Purpose:** Complete and stabilize the end-to-end platform.

- Finalize complaint escalation workflows.
- Add end-to-end testing across citizen and administrative roles.
- Test rural and urban complaint scenarios.
- Verify access control and workload distribution.
- Fix regressions and remove obsolete legacy interfaces only after migration is verified.

## Development Principles

1. Build incrementally through separate, reviewable PRs.
2. Do not break existing functionality unnecessarily.
3. Enforce security in the backend.
4. Do not treat synthetic data as real government records.
5. Test each PR before moving to the next.
6. Keep this file updated with the purpose, implementation, testing, and limitations of every PR.

---

## PR1: Canonical Role Compatibility Layer

**Status:** Ready for human review  
**Branch:** `feature/role-hierarchy`

### Objective
Introduce the new canonical role system while preserving compatibility with existing legacy roles.

### What I implemented
1. Added six canonical roles: `citizen`, `local_officer`, `local_supervisor`, `authority_head`, `collector`, and `system_admin`.
2. Added mappings between existing legacy roles and canonical roles.
3. Added backend role normalization and legacy conversion helpers.
4. Updated `ActorContext` and JWT handling to recognize both legacy and canonical roles.
5. Made frontend role normalization safe against inherited JavaScript properties.
6. Added backend and frontend tests for role mapping, JWT compatibility, invalid roles, and legacy behavior.

### Testing
- Backend: 37 passed, 1 skipped.
- Frontend: 12 passed.
- The skipped backend integration test requires `langgraph`, which is not installed locally.
- Static type checking and linters were not run because the required tools are unavailable locally.

### Important design decisions
- Existing legacy role values and authorization behavior are preserved.
- Canonical roles are not yet enabled in existing legacy-protected endpoints.
- `ai_system` remains a non-human role and is not mapped to a canonical human role.
- `authority_head` and `collector` have no legacy role equivalents.

### Deferred to later PRs
- PR2: Administrative hierarchy, office tables, jurisdiction structure, and synthetic Nanded seed data.
- PR3: Hierarchical authorization, jurisdiction-aware complaint routing, and canonical role activation.

### Files changed
- `01_Source_Code/Backend/app/models/enums.py`
- `01_Source_Code/Backend/app/core/security.py`
- `01_Source_Code/Frontend/src/lib/types.ts`
- `01_Source_Code/Backend/tests/unit/test_role_hierarchy_compat.py`
- `01_Source_Code/Frontend/tests/role_hierarchy_compat.test.ts`
