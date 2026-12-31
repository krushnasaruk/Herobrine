# Firebase sign-in

Firebase (project `takrarsetu`) checks every password and Google sign-in. Roles, areas and cases stay in our PostgreSQL.

## How it works

1. The website or the app signs in at Firebase and gets an ID token.
2. It sends the token to `POST /api/v1/auth/firebase`.
3. The API checks signature, project, expiry and revocation with the Firebase Admin SDK, then gives its own session token. Nothing after this step knows about Firebase.

| Who | Signs in with | Firebase user ID | Our row |
|---|---|---|---|
| Citizen | Username and password (app); Google, or email and password (website) | Made by Firebase | `citizen_accounts.firebase_uid` |
| Staff | Username and password | `staff:<username>` | `staff_accounts` |
| Administrator | Username and password | `staff:<SYSTEM_ADMIN_USERNAME>` | None, only the setting |

Firebase has no usernames. In the app, a citizen's username becomes `<username>@citizen.takrarsetu.invalid`. When a citizen creates an account, the app also sends the mobile number, which we store in `citizen_accounts.contact_phone` ([COMMUNITY.md](COMMUNITY.md)).

A staff username becomes `<username>@staff.takrarsetu.invalid`. Anyone can register such an address with the public website key. That gives a citizen account and no staff rights, because only the service account can choose the `staff:` user ID. When we create the real account, we delete the stranger's.

## Set up (owner)

1. In the [Firebase console](https://console.firebase.google.com), Authentication: turn on **Google** and **Email/Password**.
2. Authentication, Settings, Authorized domains: add the domain of the website.
3. Project settings, Service accounts: generate a private key. Put it on one line into `01_Source_Code/Backend/.env`:

   ```bash
   printf "FIREBASE_SERVICE_ACCOUNT='%s'\n" "$(jq -c . firebase-key.json)" >> 01_Source_Code/Backend/.env
   ```

   On Cloudflare: `jq -c . firebase-key.json | npx wrangler secret put FIREBASE_SERVICE_ACCOUNT`.
4. Set `SYSTEM_ADMIN_USERNAME`, then run `python ../Other_Files/scripts/set_admin_password.py` from `01_Source_Code/Backend/`.

The service account key controls every account. Keep it out of git, chats and the website. If it leaks, delete it in Google Cloud, IAM & Admin, Service Accounts, Keys, and make a new one.

The values in `01_Source_Code/Frontend/src/lib/firebase.ts` and `01_Source_Code/Other_Files/mobile/lib/api.dart` are public by design. To use another Firebase project, change them, the key, and `frame-src` in `01_Source_Code/Frontend/next.config.ts`.

## Limits

- The app has no Google button yet. It needs an Android app with its signing fingerprint in the Firebase project.
- Email addresses and mobile numbers are not verified.
- A username account cannot get a reset link by email, and the website's sign-in form does not take usernames of citizens.
- Firebase itself accepts passwords from 6 characters. Our pages ask for 8.
- Firebase, not we, slows down repeated wrong passwords.
- Accounts from before Firebase (phone, email or old Google) stay in the database with their complaints, but nobody can sign in to them.
- `01_Source_Code/Other_Files/scripts/seed_app_demo.py` and the app's developer sign-in make made-up citizens in the real Firebase project.
