# TakrarSetu - Multi-Agent Engineering Governance

## 0. Start here in a fresh session

- Open the TakrarSetu repository root, which contains `01_Source_Code/`. Keep the numbered folders: the hackathon requires them. Run `git status --short --branch` before editing. Preserve tracked and untracked work.
- Read [START_HERE.md](../02_Documentation/Project_Docs/implementation/START_HERE.md) for local setup, then [HANDOFF.md](../02_Documentation/Project_Docs/implementation/HANDOFF.md), [STATUS.md](../02_Documentation/Project_Docs/implementation/STATUS.md), [TASKS.md](../02_Documentation/Project_Docs/implementation/TASKS.md), and [DECISIONS.md](../02_Documentation/Project_Docs/implementation/DECISIONS.md). These files carry the checkpoint between sessions.
- Use the [implementation brief](../02_Documentation/Project_Docs/implementation/REQUIREMENTS.md) for HackFusion extension requirements and the [organizer lab instructions](../04_Test_Cases/Sample_Test_Data/policy_updates/README.txt) for policy fixtures.
- Follow an unfinished task in the handoff, or select the next unblocked task. Work on one task at a time and update the three checkpoint files immediately after focused verification. Continue beyond that task if the user requested a batch.
- The OpenCode specialist files were removed and are not needed. A single primary coding agent can perform the work using this repository. The legacy PowerShell generator can replace this file and is unnecessary for onboarding.

## 1. Architecture & Technology Stack
TakrarSetu is an AI-assisted citizen grievance system for Nanded district, built for the official brief (https://hackfusion.in/problem-statement). It is not a college or hostel system. Requirements are in `02_Documentation/Project_Docs/PRD.md`:
- **Backend**: FastAPI, Python 3.11+, LangGraph (`01_Source_Code/Backend/app/`)
- **Frontend**: Next.js 15, React, TypeScript, Tailwind CSS (`01_Source_Code/Frontend/src/`)
- **Database**: Supabase PostgreSQL with `pgvector` (local Docker PostgreSQL 16 for development), SQLAlchemy async, Alembic (`01_Source_Code/Backend/alembic/versions/`, `01_Source_Code/Backend/app/models/`, `01_Source_Code/Backend/app/database/`)
- **Channels & Workers**: Telegram & WhatsApp (`01_Source_Code/Backend/app/channels/`), background notifications (`01_Source_Code/Backend/app/notifications/`)

Authoritative shared services:
- `ComplaintService` (`01_Source_Code/Backend/app/services/`)
- `ComplaintWorkflowService` (`01_Source_Code/Backend/app/services/`)
- `UnifiedChannelIntakeService` (`01_Source_Code/Backend/app/channels/`)
- `UnifiedNotificationService` (`01_Source_Code/Backend/app/notifications/`)
- `DeterministicPolicyEngine` (`01_Source_Code/Backend/app/policy/`)

Core execution rule: **AI recommends -> deterministic policy evaluates -> authorized backend service executes.**

## 2. Permanent Architectural Constraints
1. `DeterministicPolicyEngine` remains authoritative; AI agents must never bypass deterministic policy enforcement.
2. AI recommendations cannot directly execute sensitive actions (assignment, rejection, closure, or sensitive-data access).
3. Sensitive complaints require human review.
4. Complaints must not be automatically rejected by AI.
5. Citizens must confirm or dispute resolutions before closure.
6. Duplicate complaint merging must not destroy historical records.
7. Complaint ownership, IDs, channel history, and audit history must be preserved.
8. Telegram and WhatsApp must use the same authoritative complaint workflow.
9. Historical records are evidence, not decisions.
10. Only synthetic datasets may be used in testing.
11. Categories, departments and policy flags come from master data (`01_Source_Code/Database/datasets/official/`), never from code. Judging uses unseen complaints.
12. Never contact the placeholder emails or webhook IDs in the official files.

## 3. Coding, Testing & Security Rules
- **Coding conventions**: Python type hints, `ruff`/`mypy` clean, async SQLAlchemy sessions, TypeScript strict mode, no duplicated business logic across channels.
- **Testing requirements**: Never weaken assertions, mock away critical database constraints, or silently skip failing tests; clearly distinguish real integration tests from mocked external services.
- **Database migration rules**: Existing Alembic migrations `0001` through `0009` are **immutable**; all new migrations must be **additive**; never disable constraints, triggers, or department-level isolation.
- **Security requirements**: Protect OTP challenge/session binding, department-level data isolation, and PII masking; never expose credentials or `.env` contents; production configurations must fail closed.
- **Shell approval**: Path-level `edit` restrictions do NOT protect against shell (`bash`) execution. All specialist shell (`bash`) commands require human approval (`bash: ask`); there are no automatically allowed commands.

## 4. Folder Responsibilities, Agent Roster & Collaboration
- **Antigravity (Lead Architect & Orchestrator)**: Architecture decisions, cross-agent coordination, API contract approval, shared-service changes, security-sensitive approvals, migration review, and final acceptance.
- **backend-engineer**: `01_Source_Code/Backend/app/**` (excluding `policy/`), `01_Source_Code/Backend/tests/**`.
- **frontend-engineer**: `01_Source_Code/Frontend/src/**`, `01_Source_Code/Frontend/tests/**`.
- **database-engineer**: `01_Source_Code/Backend/app/database/**`, `01_Source_Code/Backend/app/models/**`, new additive `01_Source_Code/Backend/alembic/versions/**` (`0001`-`0009` denied).
- **qa-engineer**: `01_Source_Code/Backend/tests/**`, `01_Source_Code/Frontend/tests/**`.
- **infrastructure-engineer**: `docker-compose.yml`, `.env.example`, `01_Source_Code/Other_Files/scripts/**`.
- **security-reviewer**: Read-only (`read`, `glob`, `grep`, `list` only; `.env` denied).
- **Inter-agent collaboration**: Specialist subagents have `task: deny` and do not delegate directly to one another; cross-boundary work is coordinated via Antigravity or the primary OpenCode coordinator, with `security-reviewer` performing independent read-only audits.

## 5. Git Workflow
- Work only on the active feature/setup branch; never commit, merge, or push automatically without explicit human review.
- Keep `.env` and all credentials out of Git.
