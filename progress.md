# Progress

Updated: 2026-12-30

The extension checkpoint is in [HANDOFF.md](docs/implementation/HANDOFF.md), its checks in [STATUS.md](docs/implementation/STATUS.md) and its remaining work in [TASKS.md](docs/implementation/TASKS.md). Personal logs: [pranav.md](pranav.md), [samarth.md](samarth.md).

## Objective

Complete the rebuild (`PLAN (1).md`) and new features (`HackFusion_New_Features_Plan.md`).

## Completed

- **Rebuild**: official Nanded data, offices and routing, officer assignment, six personas, priority and workload analytics, work orders, feedback, public trace and nearby issues. Audit: [new_features_phase0_audit.md](docs/audit/new_features_phase0_audit.md).
- **Extensions**: resolution evidence and review, runtime policy, work-order dependencies, escalations, verified WhatsApp drafts and incident community.
- **Twilio phone channel** (`backend/app/channels/voice/`): file a complaint or hear its status in English, Hindi or Marathi. Off until credentials are set. Tested with simulated requests only.
- **Sarvam voice agent**: uses `POST /api/v1/intake/web/chat`. A corrected complaint now replaces the old draft, and the mock AI keeps landmarks apart from the locality.
- **Citizen app** ([COMMUNITY.md](docs/COMMUNITY.md)): accounts, area feed with votes, photos from the spot, officer ranking. The Flutter app in `mobile/` has its own pull request.
- **Cloudflare config**: `cloudflare/` and `frontend/wrangler.jsonc`.

## Verified after merging main

- Backend: `ruff check app tests` and `mypy app` (`215` files) clean, `pytest` (`398 passed`). One Alembic head, `0024_merge_heads`.
- Frontend: `eslint --max-warnings=0`, `tsc --noEmit`, `13` unit tests and `next build` passed. Cloudflare Worker tests passed.
- App: `flutter analyze` clean, `11` tests passed. Not run on a phone: camera and GPS are untested.
- Sarvam: one Marathi voice call filed a complaint and one was cancelled. Hindi and English were tested by text only.

## Hosting

Supabase for the database, Cloudflare Containers for the API and worker, Cloudflare Workers for Next.js. The config runs in demo mode: `staging`, with one shared staff password. Nothing is deployed, and the container image has not been built.

## Open

- The Sarvam agent is a draft. It has no phone number and reaches a local API through a temporary tunnel.
- The mock AI matches keywords. Use a real provider before the demo.
- Personal details are not removed before text reaches a real AI provider.

## Next

1. Commit the Sarvam agent after its cancel message passes, then test Hindi and English by voice.
2. Set up Supabase, its `hackfusion_app` role, and turn off the Data API ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6).
3. Deploy to Cloudflare and check that the container reaches the database.
4. Try the app on an Android phone ([mobile/README.md](mobile/README.md)).
5. Continue the extension tasks from HANDOFF.md, starting with REC-01.
