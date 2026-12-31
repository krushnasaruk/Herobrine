# Pranav: Development Work Log

Updated: 2026-12-30. Merged to `main` in pull requests #3 and #4.

## Goal

Let citizens file complaints by phone call in Hindi, Marathi and English, and prepare the platform for hosting.

## 1. Phone calls through Twilio

- Code: `01_Source_Code/Backend/app/channels/voice/`, migration `0016_voice_channel`.
- The caller picks a language, describes the problem, hears it read back and confirms on the keypad. The complaint ID is spoken and sent by SMS. Callers can also hear the status of recent complaints.
- Every request needs a valid Twilio signature. A repeated confirm files one complaint.
- **Status:** off until credentials are set. Tested with simulated requests only. It needs a paid Twilio account.

## 2. Sarvam voice agent

- "TakrarSetu Complaint Line" is set up in the Sarvam dashboard, not in this repository. It calls `POST /api/v1/intake/web/chat`.
- Flow: language (the caller says 1, 2 or 3), category (four common ones or other), problem, place, read-back, then confirm or cancel. It stops when the caller speaks and prompts when the caller is silent.
- **Status:** committed, not deployed. One Marathi voice call filed a complaint and one was cancelled. Correction and cancel passed by text in all three languages. Hindi and English voice calls are still to do. No phone number yet, and it reaches a local API through a temporary tunnel.

Problems that testing found, now fixed in the backend:

| Problem | Fix |
|---|---|
| After a correction, the old place stayed | A new full complaint clears the old draft (`web_intake.py`) |
| "Shrinagar, Nanded, near Ganesh temple" gave "Ganesh" | Landmarks are kept apart from the locality, also in Hindi and Marathi (`mock.py`) |

## 3. Citizen app

- Citizen accounts, area feed with votes, photos taken on the spot and an officer ranking. Flutter app in `01_Source_Code/Other_Files/mobile/`. Details: [COMMUNITY.md](COMMUNITY.md).
- **Status:** not yet run on a phone, so camera and GPS are untested.

## 4. Hosting on Cloudflare, database on Supabase

- `01_Source_Code/Other_Files/cloudflare/` runs the API and the worker as containers. `01_Source_Code/Frontend/wrangler.jsonc` runs Next.js.
- It is set to `staging` with one shared demo password. Do not use it with real citizen data.
- **Status:** config checked with dry runs. Nothing is deployed, and the container image has not been built.

## 5. Merge with main

- Both sides had migrations `0016` and `0017`. `0024_merge_heads` joins the two lines, so neither was edited.
- Both sides had `GET /api/v1/community/feed`. The incident feed keeps it. The app now uses `/api/v1/community/area-feed`, from `citizen_community.py`.
- The public trace uses the stricter version from main: no reasons and no actor IDs.

## Checks after the merge

Results are in [progress.md](progress.md).

## Next

1. Test the Sarvam agent by voice in Hindi and English.
2. Connect a real AI provider. The mock one only matches keywords.
3. Set up Supabase and deploy to Cloudflare ([DEPLOYMENT.md](DEPLOYMENT.md), section 6).
4. Buy a phone number and make live test calls.
