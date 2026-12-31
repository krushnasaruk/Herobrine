# Environment configuration

The backend and the worker read `01_Source_Code/Backend/.env`. Create it from [.env.example](../01_Source_Code/.env.example), which explains every setting. Never put `.env` in Git or in a submission.

## Needed to run on your own computer

```ini
ENVIRONMENT=development
PERSISTENCE_BACKEND=postgres
DATABASE_URL=postgresql+asyncpg://postgres:choose-a-local-password@127.0.0.1:5432/hackfusion
DATABASE_SSL_MODE=disable
AUTH_SIGNING_SECRET=any-random-text-of-at-least-32-characters
AUTH_DEV_LOGIN_ENABLED=true
```

`AUTH_DEV_LOGIN_ENABLED=true` opens every staff role without a password. Use it only on your own computer.

## Optional services

Everything starts with mock providers, which send nothing.

| Service | Settings |
|---|---|
| AI model | `AI_PROVIDER=openai_compatible`, `AI_MODEL`, `AI_BASE_URL`, `AI_API_KEY` |
| Search by meaning | `EMBEDDING_PROVIDER=local_e5` |
| Staff sign-in | `FIREBASE_SERVICE_ACCOUNT`, `SYSTEM_ADMIN_USERNAME` ([guide](../02_Documentation/Project_Docs/FIREBASE_SIGN_IN.md)) |
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` |
| WhatsApp | `WHATSAPP_PROVIDER`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` ([guide](../02_Documentation/Project_Docs/WHATSAPP_SETUP.md)) |
| Phone calls | `VOICE_PROVIDER`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` |
| Phone agent (Sarvam) | `PHONE_AGENT_SECRET` |

## Website

| Setting | Meaning |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Address of the API. Default for local use: `http://127.0.0.1:8000/api/v1` |

Set it in `01_Source_Code/Frontend/.env.local` before `npm run dev` or `npm run build`. Everything that starts with `NEXT_PUBLIC_` is visible to visitors, so never put a secret there.

## Docker Compose

To start everything in containers, copy `.env.example` to `01_Source_Code/.env`, set `POSTGRES_PASSWORD` and `AUTH_SIGNING_SECRET`, then run `docker compose up -d --build` in `01_Source_Code/`.
