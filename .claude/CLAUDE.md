# Project Memory & Documentation Protection Protocol

Start with [AGENTS.md](AGENTS.md) and the [fresh-agent setup](../02_Documentation/Project_Docs/implementation/START_HERE.md). The implementation checkpoint is in [HANDOFF.md](../02_Documentation/Project_Docs/implementation/HANDOFF.md).

## A. Required Files

For every new substantial application, create or maintain:

- `.claude/CLAUDE.md` — essential project instructions.
- `02_Documentation/Project_Docs/MEMORY.md` — compact index of durable project knowledge.
- `02_Documentation/Project_Docs/ARCHITECTURE.md` — architecture and component relationships.
- `02_Documentation/Project_Docs/progress.md` — current status, blockers, and next steps.
- `02_Documentation/Project_Docs/PRD.md` — product requirements.
- `02_Documentation/Project_Docs/TRD.md` — technical requirements.
- `02_Documentation/Project_Docs/UI-UX.md` — UI/UX specifications.
- `02_Documentation/Project_Docs/DB-SCHEMA.md` — database schema.
- `02_Documentation/Project_Docs/SECURITY.md` — security specifications.
- `02_Documentation/Project_Docs/DESIGN.md` — software and component design.
- `02_Documentation/Project_Docs/README.md` — documentation index.
- `02_Documentation/Project_Docs/DOCUMENTATION-CHECKLIST.md` — readiness checklist.

The numbered root folders are a hackathon requirement. Never add, rename or move them.

Inspect and reuse existing documentation before creating files. Use a proportionate subset for small tasks.

## B. Strict Word Limits

Maximum words per file:

| File | Limit |
|---|---:|
| `.claude/CLAUDE.md` | 800 |
| `02_Documentation/Project_Docs/MEMORY.md` | 400 |
| `02_Documentation/Project_Docs/ARCHITECTURE.md` | 1,200 |
| `02_Documentation/Project_Docs/progress.md` | 500 |
| `02_Documentation/Project_Docs/PRD.md` | 1,500 |
| `02_Documentation/Project_Docs/TRD.md` | 1,500 |
| `02_Documentation/Project_Docs/UI-UX.md` | 1,200 |
| `02_Documentation/Project_Docs/DB-SCHEMA.md` | 1,000 |
| `02_Documentation/Project_Docs/SECURITY.md` | 1,000 |
| `02_Documentation/Project_Docs/DESIGN.md` | 1,200 |
| `02_Documentation/Project_Docs/README.md` | 300 |
| `02_Documentation/Project_Docs/DOCUMENTATION-CHECKLIST.md` | 300 |

Treat limits as hard caps, not targets. Check word counts before saving changes. If a file exceeds its limit, remove redundancy and outdated content while preserving essential requirements, decisions, constraints, security details, and unresolved issues. If necessary, move detailed content into focused supporting files and link to them. Recheck counts; never silently discard important information.

## C. MEMORY.md

Keep `02_Documentation/Project_Docs/MEMORY.md` an index, not a transcript. Store the project's purpose/state, key decisions, critical constraints, recurring pitfalls, relevant document links, and progress-file location.

Exclude transcripts, source-code copies, large logs, obvious or temporary details, and secrets. Update existing entries instead of duplicating them.

## D. architecture.md

Document major components and responsibilities, system boundaries, important data/request flows, authentication/authorization boundaries, and critical integrations. Prefer concise lists and diagrams; reference source files instead of copying implementation details. Update only when architecture or significant relationships change.

## E. progress.md

Maintain only the current objective, completed milestones, implementation status, verified test results, active blockers, and the next 3–5 actions. Replace outdated status rather than accumulating history. Move durable decisions to `02_Documentation/Project_Docs/MEMORY.md` or `02_Documentation/Project_Docs/ARCHITECTURE.md`. Never claim unverified completion.

## F. Selective Context Loading

At task start, follow applicable `CLAUDE.md` instructions. Consult `02_Documentation/Project_Docs/MEMORY.md` for durable pointers and the implementation handoff and backlog for unfinished tasks. Read `02_Documentation/Project_Docs/ARCHITECTURE.md` and detailed documentation only when relevant. Inspect actual code before trusting potentially outdated notes. Never load every document or reread already available context unnecessarily.

## G. Documentation Maintenance

After substantial work, update `02_Documentation/Project_Docs/progress.md` when state changes, `02_Documentation/Project_Docs/MEMORY.md` for durable knowledge, `02_Documentation/Project_Docs/ARCHITECTURE.md` for architectural changes, and relevant specifications when approved requirements change. Keep updates concise, within limits, and consistent. Do not regenerate all documentation for minor changes.

## H. Protection and Validation

Before finishing substantial work:
1. Check word counts of all modified Markdown files against their limits.
2. Remove duplication, outdated content, and contradictions.
3. Preserve critical security requirements.
4. Fix violations before declaring documentation complete, or explicitly report unresolved violations.

When feasible, provide a lightweight validation script. Do not install dependencies or modify application code solely for documentation validation without approval.

## I. Token Efficiency and Accuracy

Minimize total token usage through concise instructions, targeted reads, small diffs, reusable summaries, and selective documentation. Preserve accuracy, security, essential context, and functionality. Never sacrifice correctness to save tokens.

## Deployment: Supabase Database, Apps on Cloudflare

- **Database:** Supabase PostgreSQL with `pgvector`. Schema changes go through Alembic only, never the Supabase dashboard.
- **Backend and worker:** FastAPI and `python -m app.worker`, as Cloudflare Containers from `01_Source_Code/Backend/Dockerfile`. The proxy and config are in `01_Source_Code/Other_Files/cloudflare/`. They cannot run as plain Workers or Supabase Edge Functions.
- **Frontend:** Next.js on Cloudflare Workers through OpenNext (`01_Source_Code/Frontend/wrangler.jsonc`).

**Rules**
- Connect with `DATABASE_URL` through the session pooler (port 5432) and `DATABASE_SSL_MODE=require`. Do not use the transaction pooler (6543).
- The browser talks only to FastAPI. Never put a Supabase key or `DATABASE_URL` in the frontend. `NEXT_PUBLIC_` values are public.
- Keep the Supabase Data API off. The migrations do not enable row level security.
- CORS lists exact frontend origins. No `*`.
- Secrets live in `01_Source_Code/Backend/.env` (git-ignored) or in Cloudflare (`npx wrangler secret put`). Never in `wrangler.jsonc`.
- Do not log in, create accounts or enter credentials for the user. Tell them which commands to run.

Steps: [DEPLOYMENT.md](../02_Documentation/Project_Docs/DEPLOYMENT.md), section 6. Local setup: [START_HERE.md](../02_Documentation/Project_Docs/implementation/START_HERE.md).
