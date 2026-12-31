# TakrarSetu — Complete Deployment, Docker, & Operations Runbook

## 1. Architecture Components

TakrarSetu consists of four deployable services:
1. **PostgreSQL + `pgvector` (Supabase in production, Docker PostgreSQL 16 for local use):** Stores complaints, sessions, immutable `audit_logs` (`trg_audit_logs_immutable` & `trg_audit_logs_no_truncate`), immutable `policy_decisions`, `vector(384)` HNSW embeddings, SLA predictions, notifications, and worker heartbeats.
2. **FastAPI Backend (`01_Source_Code/Backend/`):** Python 3.11+ ASGI (`uvicorn[standard]`), `asyncpg` pool, XGBoost/scikit-learn runtime, Telegram/WhatsApp webhooks, SSE & WebSocket realtime streams.
3. **Background Worker (`python -m app.worker`):** Retries due notifications with exponential backoff (`next_retry_at`) and `FOR UPDATE SKIP LOCKED`, refreshes proactive SLA recommendations, and persists `worker_heartbeats`.
4. **Next.js Frontend (`01_Source_Code/Frontend/`):** Next.js 15 TypeScript + Tailwind web portal (`/login`, `/track/*`, `/dashboard/*`).

---

## 2. Local Development Startup Commands

### Backend (Windows PowerShell)
```powershell
cd 01_Source_Code/Backend
$env:PYTHONPATH=".venv\site-packages;."
$env:ENVIRONMENT="development"
$env:PERSISTENCE_BACKEND="memory" # or "postgres" with DATABASE_URL configured
& "$env:APPDATA\uv\python\cpython-3.11.18-windows-x86_64-none\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Worker (Optional in Local Dev)
```powershell
cd 01_Source_Code/Backend
$env:PYTHONPATH=".venv\site-packages;."
& "$env:APPDATA\uv\python\cpython-3.11.18-windows-x86_64-none\python.exe" -m app.worker
```

### Channel Simulator (Telegram & WhatsApp Local Demo)
```powershell
$env:PYTHONPATH="01_Source_Code\Backend\.venv\site-packages;01_Source_Code\Backend"
& "$env:APPDATA\uv\python\cpython-3.11.18-windows-x86_64-none\python.exe" 01_Source_Code/Other_Files/scripts/simulate_channels.py
```

### Frontend
```powershell
cd 01_Source_Code/Frontend
$env:NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:8000/api/v1"
npm run dev
```

---

## 3. Docker Desktop (Windows) & Docker Compose Startup Guide

### Installing Docker Desktop on Windows
1. Enable WSL 2 (`wsl --install` in an elevated PowerShell).
2. Download and install **Docker Desktop for Windows** from Docker's official installer and reboot if prompted.
3. Verify installation in PowerShell:
   ```powershell
   docker --version
   docker compose version
   ```

### Running TakrarSetu with Docker Compose
1. Open `01_Source_Code/`, where `docker-compose.yml` is. Copy `.env.example` to `.env` and set strong values (`POSTGRES_PASSWORD`, `AUTH_SIGNING_SECRET` >= 32 chars).
2. Build and start all 4 services:
   ```powershell
   docker compose build
   docker compose up -d
   ```
3. Check service health & logs:
   ```powershell
   docker compose ps
   docker compose logs -f backend worker frontend postgres
   ```
4. Shut down cleanly:
   ```powershell
   docker compose down
   ```
   *(Add `-v` only when intentionally wiping the `pgdata` volume.)*

---

## 4. Environment Variable Reference

| Variable | Default / Example | Required in Production | Purpose |
|---|---|---|---|
| `ENVIRONMENT` | `development` / `production` | Yes | Enables strict fail-closed production validators & HSTS |
| `PERSISTENCE_BACKEND` | `postgres` | Yes (`postgres`) | Storage engine (`memory` forbidden in production) |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Yes | Supabase session pooler address (section 6) |
| `DATABASE_SSL_MODE` | `require` | Yes | TLS to Supabase |
| `DATABASE_POOL_SIZE` / `DATABASE_MAX_OVERFLOW` | `7` / `0` | Yes | Connections of the API, kept open because opening one takes seconds when the database is far away. Run the API in or near the database region. The worker and the Telegram bot use at most 3 each. Together they must stay under the pooler limit (15 on Supabase) |
| `AUTH_SIGNING_SECRET` | `>=32-char random` | Yes | HMAC-SHA256 JWT & citizen OTP challenge signing secret |
| `FIREBASE_SERVICE_ACCOUNT` | JSON key, one line | Yes | Checks sign-ins and creates staff logins ([FIREBASE_SIGN_IN.md](FIREBASE_SIGN_IN.md)). Without it nobody can sign in |
| `SYSTEM_ADMIN_USERNAME` | (unset) | Yes | The administrator, who creates all other staff accounts ([STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md)) |
| `AUTH_DEV_LOGIN_ENABLED` | `false` | Must be `false` | Sign-in without a password, for development only. Refused in staging too |
| `CORS_ALLOWED_ORIGINS` | `["https://app.domain"]` | Yes (`https://`) | Allowed browser & WebSocket `Origin` list |
| `TRUST_PROXY_HEADERS` / `TRUSTED_PROXY_IPS` | `true` / `["127.0.0.1"]` | Behind reverse proxy | Right-to-left `X-Forwarded-For` client IP resolution |
| `AI_PROVIDER` / `AI_API_KEY` / `AI_BASE_URL` | `mock` or `openai_compatible` | Needed for real use; `mock` matches keywords only | LLM for triage. `docker-compose.yml` passes the key and URL only to `worker`; add them to `backend` too |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | `mock` or `openai_compatible` | Optional (`mock` fallback) | Vector embedding endpoint (`384` dims schema) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_WEBHOOK_SECRET` | Secret values | When live TG enabled | Bot API & `X-Telegram-Bot-Api-Secret-Token` check |
| `WHATSAPP_PROVIDER` / `WHATSAPP_*` | `mock` / `cloud_api` | When live WA enabled | Meta Graph API credentials & `X-Hub-Signature-256` verification |
| `VOICE_PROVIDER` / `TWILIO_*` / `VOICE_*` | `disabled` / `twilio` | When phone calls are enabled | Signed call webhooks and SMS (section 5, Chat Channels) |
| `LANGFUSE_ENABLED` / `LANGFUSE_HOST` / `LANGFUSE_*_KEY` | `false` | Optional | Sanitized trace export flushed on shutdown |
| `NEXT_PUBLIC_API_BASE_URL` | `/api/v1` (prod build arg) | Yes (non-localhost) | Frontend API base URL injected at `next build` |
| `NEXT_PUBLIC_SHOW_PRACTICE_DATA` | off | No | `true` at build time shows the synthetic past cases and the estimates learned from them. |

---

## 5. Database Migration & Backup/Restore Guide

### Alembic Migrations (`01_Source_Code/Backend/`)
```bash
alembic upgrade head
alembic current
```

### Backup & Restore (PostgreSQL 16 + `pgvector`)
```bash
# Custom-format dump (run from host/container with pg_dump 16)
pg_dump --format=custom --no-owner --no-privileges "$DATABASE_URL" -f hackfusion_backup.dump

# Restore cleanly into target PostgreSQL database
pg_restore --clean --if-exists --no-owner --no-privileges -d "$DATABASE_URL" hackfusion_backup.dump
```
Use the `postgresql://` form of `DATABASE_URL` here, and a `pg_dump` version at least as new as the Supabase server. Supabase backup limits by plan are in the [backup guide](BACKUP_AND_RESTORE_GUIDE.md).

Automated verification benchmark: `python 01_Source_Code/Other_Files/scripts/benchmark_phase9.py`.

---

### Load the District Data

```bash
cd 01_Source_Code/Backend
.venv/bin/python ../Other_Files/scripts/load_official_data.py --dry-run   # checks every row, writes nothing
.venv/bin/python ../Other_Files/scripts/load_official_data.py             # 20 departments, 30 categories, 800 past cases
.venv/bin/python ../Other_Files/scripts/seed_nanded_hierarchy.py         # talukas and villages, needed by the citizen app
```

Running it again updates the same rows. Use `--data-dir` and `--source-version` for a new set of files with the same columns.

### Chat Channels

WhatsApp will replace Telegram. Both hold the same conversation: AI chat, voice notes, photo and video proof, `/status`, `/proof`. WhatsApp has no live number yet.

**Telegram without a public address (local demo):** set `TELEGRAM_BOT_TOKEN`, then run `python -m app.channels.telegram.polling` from `01_Source_Code/Backend/`. Do not use polling and a webhook at the same time.

**Telegram with a public HTTPS address:** set `TELEGRAM_BOT_TOKEN` and a random `TELEGRAM_WEBHOOK_SECRET`, then call `setWebhook` on the Bot API with:

- `url`: `https://<host>/api/v1/channels/telegram/webhook`
- `secret_token`: the value of `TELEGRAM_WEBHOOK_SECRET`
- `allowed_updates`: `["message","callback_query"]`

**WhatsApp (Meta Cloud API):** [WHATSAPP_SETUP.md](WHATSAPP_SETUP.md) has the short version for a test number.

1. On [developers.facebook.com](https://developers.facebook.com), create an app for WhatsApp inside a business portfolio. The API Setup page then shows a test number, its phone number ID and the WhatsApp Business Account ID. The test number can write only to the few phones you add there.
2. In Business settings, create a system user, assign the app and the WhatsApp account to it, and generate a token with `whatsapp_business_messaging` and `whatsapp_business_management`. The token on the API Setup page expires after a day.
3. Set these values for the API and the worker (`01_Source_Code/Backend/.env`, or `npx wrangler secret put NAME`):

   | Name | Value |
   |---|---|
   | `WHATSAPP_ENABLED` | `true` |
   | `WHATSAPP_PROVIDER` | `cloud_api` |
   | `WHATSAPP_ACCESS_TOKEN` | The system user token |
   | `WHATSAPP_PHONE_NUMBER_ID` | From API Setup. It is not the phone number |
   | `WHATSAPP_BUSINESS_ACCOUNT_ID` | From API Setup |
   | `WHATSAPP_APP_SECRET` | App settings, Basic. Signature checks need it and must stay on |
   | `WHATSAPP_VERIFY_TOKEN` | Your own random text: `openssl rand -hex 16` |

4. Restart the API. In the app's WhatsApp configuration, set the callback `https://<host>/api/v1/channels/whatsapp/webhook` and the same verify token, then subscribe to the field `messages`. Meta needs a public HTTPS address.
5. From `01_Source_Code/Backend/`, run `.venv/bin/python ../Other_Files/scripts/setup_whatsapp.py`. It connects the app to the account and creates the message templates in three languages. `--dry-run` only prints them. Meta reviews them; run it again to see their state.
6. Send "Hello" to the number and finish one complaint. If nothing arrives, check that the app is published.
7. For real citizens, add your own number and a payment method. The number must not be in use in a WhatsApp app. Register it once, with a six-digit PIN that you choose and keep:

   ```bash
   curl -X POST "https://graph.facebook.com/v27.0/$WHATSAPP_PHONE_NUMBER_ID/register" \
     -H "Authorization: Bearer $WHATSAPP_ACCESS_TOKEN" -H "Content-Type: application/json" \
     -d '{"messaging_product":"whatsapp","pin":"<PIN>"}'
   ```

**Sign-in codes on WhatsApp:** "Send me a code" on the sign-in page sends the template `grievance_sign_in_code`. Meta may refuse this kind of template until the business is verified. Until it is approved, the code goes out as plain text, which arrives only within 24 hours of the citizen's last message; later the page still says "sent", but Meta drops it. People who hide their number behind a WhatsApp username can report and use `/status`, but Meta does not deliver code templates to them.

**Phone calls (Twilio):**

1. Load the district data, so that category `c028` exists.
2. Upgrade the Twilio account and buy a number that supports voice and SMS. A trial account is not enough: only verified phones can call, and SMS text is fixed.
3. Set `VOICE_PROVIDER=twilio`, the three `TWILIO_*` values, `VOICE_PUBLIC_BASE_URL` (the public HTTPS origin, no path) and `VOICE_FALLBACK_CATEGORY_CODE`. The worker needs the same Twilio values, because it retries SMS.
4. In the Twilio console, set the number's incoming call webhook to `POST https://<host>/api/v1/channels/voice/incoming`.
5. Set a usage limit alert in Twilio. Every call costs money.
6. Call once in each language. Check the read-back, the complaint and the SMS.

A 401 on this webhook usually means `VOICE_PUBLIC_BASE_URL` differs from the address Twilio calls. SMS to India may need sender (DLT) registration.

**Phone agent (Sarvam):** its complaints appear in the caller's app only when it passes the number on.

1. Set `PHONE_AGENT_SECRET` to a long random value on the API.
2. In the Sarvam dashboard, save the same value under Settings, Secrets.
3. In every API tool of the agent that calls `/api/v1/intake/web/chat`, add two headers: `X-Phone-Agent-Secret` (the secret) and `X-Caller-Number` (type `@` and choose **User Identifier**).
4. Call from a number that an app account uses, file a complaint and refresh the app.

A 401 with `invalid_phone_agent_secret` means the two values differ. Sarvam fills **User Identifier** only on inbound calls. Calls with a hidden or foreign number, and tests in the dashboard, are filed as website complaints without an owner.

---

## 6. Production Hosting

### Where Each Part Runs

| Part | Host |
|---|---|
| PostgreSQL + `pgvector` | Supabase |
| Backend and worker | Cloudflare Containers (`01_Source_Code/Other_Files/cloudflare/`, image from `01_Source_Code/Backend/Dockerfile`) |
| Frontend | Cloudflare Workers, through OpenNext (`01_Source_Code/Frontend/wrangler.jsonc`) |

Supabase cannot run the other parts. Edge Functions support only TypeScript, with 2 seconds of CPU and 256 MB of memory. HTML from Edge Functions is returned as plain text unless the project has a custom domain, and HTML files in Storage are returned as plain text.

### Set Up Supabase

1. Create the project in the region closest to the backend host. Distance adds delay to every query.
2. Create the application role `hackfusion_app` with a strong password and only the rights it needs. Use the `postgres` role for migrations only.
3. Set the connection. Copy the host from **Connect**, **Session pooler** in the dashboard:

   ```bash
   DATABASE_URL=postgresql+asyncpg://hackfusion_app.<project-ref>:<password>@<pooler-host>:5432/postgres
   DATABASE_SSL_MODE=require
   ```

   - The session pooler (port 5432) works over IPv4 and supports prepared statements. The direct address needs IPv6 or the IPv4 add-on.
   - Do not use the transaction pooler (port 6543). It does not support prepared statements.
   - `require` encrypts the connection but does not check the server certificate. `verify-full` does, but needs the Supabase certificate in the container's trust store. This has not been tested.
4. Run `alembic upgrade head` with the `postgres` role's address. The migrations enable the `vector` extension.
5. Grant `hackfusion_app` its table rights, then run the audit-table `REVOKE` statements in [SECURITY_CHECKLIST.md](SECURITY_CHECKLIST.md).
6. Close the Data API, as described below.
7. Load the district data (section 5).

### Close the Supabase Data API

Supabase can publish tables in the `public` schema through a web API. The migrations do not enable row level security, so on a project with default grants anyone with the public key could read or change complaints. The application does not use this API.

1. In the dashboard, open the Data API settings and turn the Data API off.
2. As a second layer, remove the grants as the `postgres` role:

   ```sql
   revoke all on all tables in schema public from anon, authenticated, service_role;
   revoke all on all sequences in schema public from anon, authenticated, service_role;
   alter default privileges for role postgres in schema public
     revoke all on tables from anon, authenticated, service_role;
   alter default privileges for role postgres in schema public
     revoke all on sequences from anon, authenticated, service_role;
   ```

3. Check that a request to `https://<project-ref>.supabase.co/rest/v1/complaints` with the public key returns an error.

If you enable row level security later, add policies for `hackfusion_app` in the same change. Without them the application sees no rows.

### Deploy to Cloudflare

You need the Workers Paid plan, and Docker running on the computer that deploys. Do "Set Up Supabase" and "Close the Supabase Data API" first.

A small Worker (`01_Source_Code/Other_Files/cloudflare/src/index.ts`) receives every API request and passes it to one container named `api`. A second container named `worker` runs `python -m app.worker`. Every 5 minutes a schedule starts any container that has stopped.

1. **Log in:** `cd 01_Source_Code/Other_Files/cloudflare`, `npm ci`, `npx wrangler login`.
2. **Addresses:** in `01_Source_Code/Other_Files/cloudflare/wrangler.jsonc`, replace `YOUR-SUBDOMAIN` with your `workers.dev` subdomain. The website address must match exactly.
3. **Secrets:** run each command and paste the value when asked.

   ```bash
   npx wrangler secret put DATABASE_URL         # the hackfusion_app role, session pooler, port 5432
   npx wrangler secret put AUTH_SIGNING_SECRET  # at least 32 random characters: openssl rand -hex 32
   npx wrangler secret put SYSTEM_ADMIN_USERNAME
   jq -c . firebase-key.json | npx wrangler secret put FIREBASE_SERVICE_ACCOUNT  # 02_Documentation/Project_Docs/FIREBASE_SIGN_IN.md
   ```

   Add other keys the same way, for example `AI_API_KEY` or `TWILIO_AUTH_TOKEN`. Settings that are not secret go in `vars`.
4. **API:** `npm run deploy`. Then open `https://takrarsetu-api.<subdomain>.workers.dev/api/v1/health/ready`. It must return `"status":"ok"`. This proves that the container reaches Supabase on port 5432, which the Cloudflare documents do not promise. If it returns 503, read the logs with `npx wrangler tail`.
5. **Website:**

   ```bash
   cd ../../Frontend && npm ci
   NEXT_PUBLIC_API_BASE_URL=https://takrarsetu-api.<subdomain>.workers.dev/api/v1 npm run deploy
   ```

   The API address is fixed at build time. Deploy the website again if it changes.

**Staff sign-in:** the administrator signs in with the two secrets above and creates the other accounts: [STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md). `ENVIRONMENT` is `staging` for a demo with made-up data. For real complaints, set it to `production` and end the made-up staff first.

**Good to know**
- A deployment or a changed secret restarts both containers. Open calls and live updates are interrupted.
- Cloudflare can restart a container at any time. Nothing is stored on its disk.
- Rate limits and live updates are kept in memory, so do not run more than one `api` container.
- If the voice channel is on, set `VOICE_PUBLIC_BASE_URL` to the API address without a path.

### Gemini and e5 on the Demo Server

The server uses mock AI until its `~/app/.env` says otherwise. Use made-up complaints only: their text goes to Google.

1. **Memory:** e5 needs about 1.1 GB in the backend and again in the worker. A server with 2 GB needs 2 GB of swap first.
2. **Settings** in `~/app/.env`:

   ```bash
   AI_PROVIDER=openai_compatible
   AI_MODEL=gemini-3.5-flash-lite
   AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
   AI_API_KEY=<key>
   EMBEDDING_PROVIDER=local_e5
   ```

3. **Build and start:** `docker compose up -d --build backend worker`. The image includes the e5 model only with `EMBEDDING_PROVIDER=local_e5`.
4. **Existing records:** `docker compose exec backend python -m app.historical.reindex`. To go back to mock, restore the old settings and run it with `--restore MODEL`.

### Automatic Deployment (GitHub Actions)

[ci-cd.yml](../../.github/workflows/ci-cd.yml) tests every pull request. A merge to `main` that passes is deployed to the demo: first the API and background worker on the AWS server, then the website on Cloudflare. Migrations run when the backend starts. You can also start it by hand: `gh workflow run ci-cd.yml`.

The workflow opens port 22 only for its own address, and closes it when it ends. It never changes `.env`, `Caddyfile` or `docker-compose.aws.yml` on the server.

**One-time setup.** Run it from the repository folder, on a computer that has the server key.

1. Let `main` of this repository, and nothing else, open and close SSH on the demo security group. No AWS key is stored in GitHub.

   ```bash
   aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
     --client-id-list sts.amazonaws.com
   aws iam create-role --role-name takrarsetu-github-deploy --assume-role-policy-document '{
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::952669595787:oidc-provider/token.actions.githubusercontent.com"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {
         "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
         "token.actions.githubusercontent.com:sub": "repo:krushnasaruk@233989855/new-@1516799733:ref:refs/heads/main"
       }}
     }]
   }'
   aws iam put-role-policy --role-name takrarsetu-github-deploy --policy-name ssh-rule --policy-document '{
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Action": ["ec2:AuthorizeSecurityGroupIngress", "ec2:RevokeSecurityGroupIngress"],
       "Resource": "arn:aws:ec2:ap-south-2:952669595787:security-group/sg-091778fff9c3b4e04"
     }]
   }'
   ```

2. Create a separate SSH key for GitHub and add it to the server. If the connection times out, set the port 22 rule to your current address first.

   ```bash
   ssh-keygen -t ed25519 -N '' -C github-deploy -f ~/.ssh/takrarsetu-github
   ssh -i ~/.ssh/takrarsetu-key -o UserKnownHostsFile=~/.ssh/takrarsetu-known_hosts \
     ubuntu@16.112.79.200 'cat >> ~/.ssh/authorized_keys' < ~/.ssh/takrarsetu-github.pub
   gh secret set DEPLOY_SSH_KEY < ~/.ssh/takrarsetu-github
   gh secret set DEPLOY_KNOWN_HOSTS < ~/.ssh/takrarsetu-known_hosts
   ```

3. In the Cloudflare dashboard, create an API token from the **Edit Cloudflare Workers** template, for this account only. Then run these commands and paste each value:

   ```bash
   gh secret set CLOUDFLARE_API_TOKEN
   gh secret set CLOUDFLARE_ACCOUNT_ID
   ```

Anyone who can push to `main` can deploy. The addresses and IDs in the workflow belong to the temporary demo server. When it is deleted, change them or remove the `deploy-server` job.

### Docker Compose with Supabase

`docker-compose.yml` is for local use. It starts its own `postgres` service and fixes `DATABASE_URL` to it, so setting `DATABASE_URL` in `.env` does not switch it to Supabase. It also runs migrations with the application's address. Change both before using Compose in production.

### Server Requirements for the Backend
- **Shared Hosting (NOT SUITABLE):** Shared cPanel hosting restricts persistent Uvicorn ASGI processes, `python -m app.worker` daemons, `pgvector` C extensions, XGBoost native libraries, and long-lived SSE/WebSocket streams.
- **Alternative to Cloudflare (Linux VPS):** Ubuntu 24.04 LTS VPS (2+ vCPU, 4+ GB RAM) running the containers behind Nginx/Caddy TLS termination. The database stays on Supabase.

### Nginx Reverse Proxy Snippet (TLS + SSE + WebSocket)
```nginx
server {
    listen 443 ssl http2;
    server_name app.example.com;

    location /api/v1/events/stream {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /api/v1/ws/events {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
    }
}
```

---

## 7. Production Configuration Guardrails & Troubleshooting

`ENVIRONMENT=production` fails closed on startup if `DEBUG=true`, `CORS_ALLOWED_ORIGINS` includes `*` or non-HTTPS origins, `PERSISTENCE_BACKEND=memory`, `POLICY_DEFAULT_HUMAN_REVIEW=false`, `AUTH_DEV_LOGIN_ENABLED=true`, `WHATSAPP_WEBHOOK_SIGNATURE_REQUIRED=false`, `VOICE_PUBLIC_BASE_URL` is not `https://`, `RATE_LIMIT_ENABLED=false`, or `AUTH_SIGNING_SECRET` < 32 chars.

- **`/api/v1/health/ready` returns 503:** Verify the Supabase project is running, `DATABASE_URL` uses the session pooler with the `<role>.<project-ref>` username, and `alembic upgrade head` completed.
- **Worker shows `stale` in `/api/v1/ops/status`:** Check `docker compose logs worker` and verify `DATABASE_URL` matches `backend`.
- **Frontend API calls fail with CORS or wrong host:** Rebuild `frontend` with `NEXT_PUBLIC_API_BASE_URL=https://app.example.com/api/v1` and add `https://app.example.com` to `CORS_ALLOWED_ORIGINS`.
