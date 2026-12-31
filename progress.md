# Progress

Updated: 2026-12-31

Details: [HANDOFF.md](docs/implementation/HANDOFF.md), [STATUS.md](docs/implementation/STATUS.md), [TASKS.md](docs/implementation/TASKS.md).

## Objective

Run the six-agent workflow on one shared model for Telegram and the web, with extensions, citizen app and phone channel.

## Completed

- **Rebuild and extensions**: Nanded data, routing, six roles, resolution evidence, runtime policy, task plans, escalations, incident community.
- **Phone, Sarvam agent, citizen app, Cloudflare config**: phone is off until credentials are set.
- **Six agents**: one shared model (Gemini, by the owner's decision), local e5 embeddings, durable `agent_jobs`, policy check before every action, honest delivery status ([ARCH.md](ARCH.md)).
- **App redesign** (`feat/app-redesign`): role choice, village from position, area numbers, neighbours check fixes, staff app with 100 m rule, geotag on photos. Migration `0029_fix_checks`. See [COMMUNITY.md](docs/COMMUNITY.md).
- **Citizen proofs** (photo, video, voice; `0026`): protected cases hide their story in reports, proof lists and audit logs.
- **Staff accounts** (`0033`, [rules](docs/STAFF_ACCOUNTS.md)): each level creates the one below; officers matched by area and department.
- **[Firebase sign-in](docs/FIREBASE_SIGN_IN.md)** (`0034`), phone-call complaints in the app (`0035`): not deployed; old accounts end.
- **Audit fixes**: status locking, department scope, sends, worker.
- **Database**: faster reads; 13 of 15 Supabase connections.
- **New web design** ([tokens](docs/DESIGN-TOKENS.md)); practice data hidden.
- **Web**: citizen dashboard; officer workspace with proof, transfers, solved messages.
- **Hierarchy** ([demo](docs/DEMO_GUIDE.md)): postings, team page per level, human help queue, collector sign-off. Admin cannot act on cases.
- **Currently filing** (admin, collector): live agent checks.
- **Collector pages**: critical matters, taluka map. Audit has example data only.
- **Telegram and WhatsApp**: same conversation, AI chat, proof, voice; sign-in codes. WhatsApp tested without Meta.
- **Audit** ([report](docs/PS_EXTENSIONS_FINAL_COMPLIANCE.md)): Google sign-in, district view, public pages, CI.
- **Owner's database**: at `0032`, policy V4 active, demo postings for every level.

## Verified

- 663 backend, 33 website and 35 app tests pass; one more needs `av`.
- Live with Gemini: seven demos, photo comparison, intake, proofs.

## Limits

- Photos do not affect the pre-submission duplicate check.
- Department webhooks are simulated. Real Telegram bot: one complaint sent; voice and closing untested.
- Marathi and Hindi speech is not verified.
- Sarvam agent: committed, not deployed, no phone number. Marathi passed by voice; Hindi and English by text only.
- Gemini receives complaint text and photos, sensitive cases included, without phone numbers and e-mails. Names stay; use made-up complaints.
- e5 cannot separate two similar problems in one locality; an officer confirms.
- The SLA backlog feature is always 0.
- A repair counts for hotspots only after every linked citizen confirms it. Differently worded places are not joined.
- Not run: Twilio calls, live WhatsApp, app on phone. Demo: `https://takrarsetu-web.pranavms09.workers.dev`, API on temporary AWS server `https://16-112-79-200.sslip.io`.

## Next

1. Set `FIREBASE_SERVICE_ACCOUNT` and the administrator on the server, merge, end the demo staff.
2. Try the app on a real phone (camera, position, sharing).
3. Let AWS trust the renamed repository; [deployment](docs/DEPLOYMENT.md) (section 6) fails until then.
4. Record Marathi and Hindi voice samples; test Sarvam voice in Hindi and English.
5. Deploy ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6), disable the Supabase Data API, set the Gemini key as a Cloudflare secret.
