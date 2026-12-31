# Feature guide

What was built on 30 December 2026, by owner: how to use it, the rules, the code, the tests and what is missing. API paths start with `/api/v1`. Audit results: [PS_EXTENSIONS_FINAL_COMPLIANCE.md](PS_EXTENSIONS_FINAL_COMPLIANCE.md).

| Owner | Feature | Works today |
|---|---|---|
| Krushna | [Accounts and sign-in](#1-accounts-and-sign-in-krushna) | Yes |
| Krushna | [Officer workspace](#officer-workspace) | Yes |
| Krushna | [Features page](#2-features-page-krushna) | Yes |
| Samy | [District view](#3-district-view-samy) | Yes |
| Pranav | [App page and APK](#4-app-page-and-apk-pranav) | Page yes. No APK is published |
| Pranav | [WhatsApp check](#5-whatsapp-check-pranav) | The check yes. WhatsApp needs Meta settings |
| Shivam | [Location checks](#6-location-checks-shivam) | Yes |
| Shivam | [ER diagram and policies](#7-er-diagram-and-policies-shivam) | Yes |

**Before the first start:** `alembic upgrade head` (up to `0035`), and set up [Firebase sign-in](FIREBASE_SIGN_IN.md) with `SYSTEM_ADMIN_USERNAME`. For made-up staff run `python 01_Source_Code/Other_Files/scripts/seed_demo_staff.py`.

## 1. Accounts and sign-in (Krushna)

**Use:** open `/login`.

| Tab | For | Ways in |
|---|---|---|
| Citizen | Reporting and following | Email address and password, or Google. In the app: username and password |
| Track a complaint | One report from WhatsApp, a call or Telegram | Complaint number and a code |
| Staff | Staff | Username and password of the account that the level above made, or an access token |

**Rules**

- The page asks the server which ways work, and shows only those.
- Staff pages always ask for sign-in. Before, developer mode silently opened them as a supervisor.
- After sign-in you return to the page you wanted, only inside this website and only if your role fits.
- Nobody registers as staff. Each level creates the accounts below it ([STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md)).
- "View as" without a password appears only with `AUTH_DEV_LOGIN_ENABLED=true`, never in staging or production.

| Part | Where |
|---|---|
| API | `GET /auth/options`, `POST /auth/firebase`, `POST /auth/staff/password`, `/staff/accounts` |
| Backend | `api/v1/auth.py`, `api/v1/staff_accounts.py`, `services/staff_accounts.py`, `services/firebase_identity.py` |
| Website | `app/login/page.tsx`, `app/dashboard/accounts/page.tsx`, `components/StaffSignIn.tsx`, `lib/roles.ts` |
| Tests | `test_staff_accounts_postgres.py`, `test_firebase_identity.py`, `test_district_and_google_postgres.py`, `test_community_postgres.py`, `01_Source_Code/Frontend/tests/roles.test.ts` |

**Missing:** the app has no Google button. Email addresses are not proven. See [FIREBASE_SIGN_IN.md](FIREBASE_SIGN_IN.md).

### Officer workspace

**Use:** sign in as an officer and open **Workspace** (`/dashboard/workspace`). A new complaint from any channel is under **To start**.

1. **Start work** puts your name on the case.
2. Solve it. Then send a text, photos (before, after) and other files (PDF, JPEG, PNG; at most 10 files of 5 MB).
3. A different supervisor or administrator checks the proof and approves it or asks for changes.
4. The citizen gets "Your problem is solved" with your text, where they reported it. They answer yes or no. A no brings the case back to you.

| Reported on | The message |
|---|---|
| Website | A window on any citizen page, and an alert |
| App | A sheet when the app is open, checked every minute. No push message when it is closed |
| Telegram | A chat message with buttons for yes and no, and then for the reason |
| WhatsApp, phone | The text by WhatsApp or SMS, once those services are set up |

**Another department:** who may move a case depends on the role.

| Role | May move |
|---|---|
| Officer | Ordinary cases of their department. Not protected cases, not cases raised to a higher level, not back to the department that sent it, and without naming the officer there |
| Supervisor, authority head | Every case they see, also back, and may name the officer |
| Collector, administrator | None. The collector gives instructions |

Nobody moves a case while its proof is being checked or the fix is with the citizen. The new department gets an alert with the reason.

| Part | Where |
|---|---|
| API | `GET /staff/workspace`, `GET /staff/complaints/{id}/transfer`, `POST /complaints/{id}/assign`, `/staff/complaints/{id}/execution/...` |
| Backend | `services/complaint_workflow_service.py`, `services/complaint_execution_service.py`, `notifications/`, `channels/telegram/` |
| Website, app | `app/dashboard/workspace/`, `components/ProofForm.tsx`, `components/SolvedMessage.tsx`, `01_Source_Code/Other_Files/mobile/lib/screens/shell.dart` |
| Tests | `test_officer_workspace_postgres.py`, `01_Source_Code/Frontend/tests/workspace.test.ts`, `01_Source_Code/Other_Files/mobile/test/app_test.dart` |

**Limits:** citizens read the text; the photos and files stay with staff. Protected cases show no details in the message.

### Citizen dashboard

| Page | What the citizen does |
|---|---|
| `/track` | Sees figures, current complaints and new ones in the area; starts a complaint |
| `/track/new` | Files a complaint with a photo and place, chooses who sees it, checks what neighbours will read |
| `/track/complaints` | Current and past complaints |
| `/track/area` | Votes on complaints in the area, sees the most supported, flags a photo |
| `/track/account` | Area, language, alerts, sign-out |

An account complaint needs a photo with a place within 200 m, as in the app. Confidential types need none. Rules: [COMMUNITY.md](COMMUNITY.md). Texts: `lib/citizenText.ts`; `01_Source_Code/Frontend/tests/citizen_text.test.ts` fails when a translation is missing. The case trace, escalation details and policy questions are in English only.

## 2. Features page (Krushna)

`/features` shows eight abilities of the problem statement and the seven extensions. Each card has its steps and a link to the real screen. Links marked "Staff sign-in" need a staff role. It is an information page; the features run in their own screens. Code: `app/features/page.tsx`.

## 3. District and team view (Samy)

**Use:** sign in as collector or authority head, open `/dashboard/district`. `/dashboard/team` is also for supervisors.

1. Read the open, late and escalated cases, by taluka or town and by department.
2. Under **Cases that need attention**, press **Open**.
3. Write an instruction of 10 to 1,000 characters and send it.

**Chain:** officer, supervisor, authority head, human help queue. A missed deadline or a dispute moves a case up one step. The supervisor posted for the area comes first, then one of the department. The collector watches all levels and is not a step.

**Team page:** the people below you with their open, late and moved-up cases, the cases that came up to you, and cases without an officer. A supervisor or authority head gives a case to an officer. An authority head takes a case from the human help queue; a case without a known place is shown to every authority head. The collector records a sign-off on a sensitive case, and the case does not change.

**Rules**

- The collector sees the district. An authority head sees only the area of their post: rural areas for the Zilla Parishad, or one town.
- The reporter is never shown.
- An instruction goes to the responsible person, or to the supervisors when nobody is assigned. It is saved on the case and in the audit log. It changes no status, owner or deadline, and the citizen does not see it.
- When no area was chosen, the area is read from the place text. Otherwise the case counts as "Area not named".

| Part | Where |
|---|---|
| API | `GET /district/overview`, `GET /district/complaints/{id}`, `POST .../instructions`, `POST .../sign-off`, `GET /staff/team`, `POST /staff/help-queue/{id}/take` |
| Backend | `api/v1/district.py`, `services/district_overview.py` |
| Website | `app/dashboard/district/page.tsx`, `app/dashboard/team/page.tsx`, `components/CaseDesk.tsx` |
| Tests | `test_district_and_google_postgres.py`, `test_hierarchy_desks_postgres.py` |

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

- [ER-DIAGRAM.md](ER-DIAGRAM.md) shows all 50 tables in seven groups. `01_Source_Code/Other_Files/scripts/generate_er_diagram.py` makes it from the code, and `test_er_diagram.py` fails when it is out of date.
- `/policies` tells citizens what is stored, who sees it, what AI does and the rules of use. Google and Meta ask for such an address. It is written by the team, not by a lawyer.
- `test_supplied_policy_cases.py` checks all 24,000 supplied policy cases (V2, V3, V4) against a separate calculation from the CSV rules.
