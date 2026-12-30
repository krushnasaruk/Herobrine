# Feature guide

What was built on 30 December 2026, by owner: how to use it, the rules, the code, the tests and what is missing. API paths start with `/api/v1`. Audit results: [PS_EXTENSIONS_FINAL_COMPLIANCE.md](PS_EXTENSIONS_FINAL_COMPLIANCE.md).

| Owner | Feature | Works today |
|---|---|---|
| Krushna | [Accounts and sign-in](#1-accounts-and-sign-in-krushna) | Yes. The Google button needs a client ID |
| Krushna | [Features page](#2-features-page-krushna) | Yes |
| Samy | [District view](#3-district-view-samy) | Yes |
| Pranav | [App page and APK](#4-app-page-and-apk-pranav) | Page yes. No APK is published |
| Pranav | [WhatsApp check](#5-whatsapp-check-pranav) | The check yes. WhatsApp needs Meta settings |
| Shivam | [Location checks](#6-location-checks-shivam) | Yes |
| Shivam | [ER diagram and policies](#7-er-diagram-and-policies-shivam) | Yes |

**Before the first start:** `alembic upgrade head` (migration `0029`), then `python scripts/seed_demo_staff.py` for the demo posts of the collector and the senior officer. Without `0029` citizen accounts fail.

## 1. Accounts and sign-in (Krushna)

**Use:** open `/login`.

| Tab | For | Ways in |
|---|---|---|
| Citizen | Reporting and following | Google, or phone number and password |
| Track a complaint | One report from WhatsApp, a call or Telegram | Complaint number and a code |
| Staff | Staff | Google, the demo password, or an access token |

**Rules**

- The page asks the server which ways work, and shows only those.
- Staff pages always ask for sign-in. Before, developer mode silently opened them as a supervisor.
- After sign-in you return to the page you wanted, only inside this website and only if your role fits.
- Google: a person in `GOOGLE_STAFF_ACCOUNTS` gets that role, everyone else becomes a citizen. We keep Google's account number, not the name or e-mail.
- Developer buttons appear only with `AUTH_DEV_LOGIN_ENABLED=true`, never in staging or production.

| Part | Where |
|---|---|
| API | `GET /auth/options`, `POST /auth/google`, `POST /auth/citizen/register`, `POST /auth/citizen/login` |
| Backend | `api/v1/auth.py`, `services/google_identity.py` |
| Website | `app/login/page.tsx`, `components/GoogleButton.tsx`, `lib/roles.ts` |
| Tests | `test_google_identity.py`, `test_district_and_google_postgres.py`, `frontend/tests/roles.test.ts` |

**Missing:** the client ID ([GOOGLE_SIGN_IN.md](GOOGLE_SIGN_IN.md)), so no real Google account was tested. A forgotten password cannot be reset on the page; the team uses `scripts/reset_citizen_password.py`. Phone numbers are not proven by SMS. The app has phone sign-in only.

## 2. Features page (Krushna)

`/features` shows eight abilities of the problem statement and the seven extensions. Each card has its steps and a link to the real screen. Links marked "Staff sign-in" need a staff role. It is an information page; the features run in their own screens. Code: `app/features/page.tsx`.

## 3. District view (Samy)

**Use:** sign in as collector, senior officer or admin, open `/dashboard/district`.

1. Read the open, late and escalated cases, by taluka or town and by department.
2. Under **Cases that need attention**, press **Open**.
3. Write an instruction of 10 to 1,000 characters and send it.

**Chain:** officer, supervisor, senior officer, collector. A missed deadline or a dispute moves a case up one level. After the senior officer it is marked "Needs a person to step in".

**Rules**

- The collector and admin see the district. A senior officer sees only the area of their post: rural areas for the Zilla Parishad, or one town.
- The reporter is never shown.
- An instruction goes to the responsible person, or to the supervisors when nobody is assigned. It is saved on the case and in the audit log. It changes no status, owner or deadline, and the citizen does not see it.
- When no area was chosen, the area is read from the place text. Otherwise the case counts as "Area not named".

| Part | Where |
|---|---|
| API | `GET /district/overview`, `GET /district/complaints/{id}`, `POST /district/complaints/{id}/instructions` |
| Backend | `api/v1/district.py`, `services/district_overview.py` |
| Website | `app/dashboard/district/page.tsx` |
| Tests | `test_district_and_google_postgres.py` |

**Missing:** automatic escalation needs policy V4, loaded in order V2, V3, V4 on the Admin page.

## 4. App page and APK (Pranav)

`/app` presents the Android app in three languages. The download button appears only when `NEXT_PUBLIC_APP_DOWNLOAD_URL` holds an `https://` address at build time; until then the page says that there is no download.

`.github/workflows/app.yml` tests the app and builds the APK, checks backend types and tests the Cloudflare proxy. Tests and deployment of the API and website are in the team's `ci-cd.yml` ([DEPLOYMENT.md](DEPLOYMENT.md), section 6). Texts and publishing steps: [APP_MARKETING.md](APP_MARKETING.md).

## 5. WhatsApp check (Pranav)

**Admin**, **WhatsApp connection** lists each setting as set or missing, and where to find it. It shows names only, never values. API: `GET /ops/whatsapp-setup`, admin only. Code: `api/v1/ops.py`, `components/WhatsAppSetup.tsx`. Steps in Meta: [WHATSAPP_SETUP.md](WHATSAPP_SETUP.md).

## 6. Location checks (Shivam)

**Use:** **Departments**, **Locations to check** lists the last 30 days. A case shows "Check the location" when something looks wrong.

| Check | Flagged when |
|---|---|
| Repeated place | One account reports the same problem at the same place 3 times in 24 hours |
| Many areas | One account reports in 4 or more talukas or towns in 24 hours |
| Impossible travel | Two photos of one account are 20 km or more apart, and it would need more than 150 km/h |
| Photo outside | The photo position is outside a box around Nanded district, with about 10 km to spare |
| No real place | The text names no place, such as "....." or "12345" |

**Rules:** a check never rejects, hides or delays a complaint. Results are worked out when the page opens and are not stored. Staff of one department do not see complaint numbers of other departments.

| Part | Where |
|---|---|
| API | `GET /staff/location-signals` (supervisor, admin), `GET /staff/complaints/{id}/location-signals` |
| Code | `services/location_signals.py`, `components/LocationSignals.tsx` |
| Tests | `test_location_signals.py`, `test_district_and_google_postgres.py` |

**Limits:** someone with several accounts is not found. The district box is not the exact border.

## 7. ER diagram and policies (Shivam)

- [ER-DIAGRAM.md](ER-DIAGRAM.md) shows all 50 tables in seven groups. `scripts/generate_er_diagram.py` makes it from the code, and `test_er_diagram.py` fails when it is out of date.
- `/policies` tells citizens what is stored, who sees it, what AI does and the rules of use. Google and Meta ask for such an address. It is written by the team, not by a lawyer.
- `test_supplied_policy_cases.py` checks all 24,000 supplied policy cases (V2, V3, V4) against a separate calculation from the CSV rules.
