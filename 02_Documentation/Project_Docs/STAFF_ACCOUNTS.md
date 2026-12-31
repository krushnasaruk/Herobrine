# Staff accounts

Nobody registers as staff. Each level creates the accounts of the level below it, on the page **Staff accounts** (`/dashboard/accounts`).

| Level | Signs in with | Creates | For which area |
|---|---|---|---|
| System administrator | `SYSTEM_ADMIN_USERNAME` and a password | All four levels below | Any |
| Collector | Account | Authority head | District (rural) or municipal body |
| Authority head | Account | Local supervisor | Taluka or municipal zone |
| Local supervisor | Account | Local officer | Gram panchayat, village, zone or ward |
| Local officer | Account | Nobody | |

## Set up the administrator (owner)

First set up [Firebase](FIREBASE_SIGN_IN.md). Then set `SYSTEM_ADMIN_USERNAME` in `01_Source_Code/Backend/.env`, or with `npx wrangler secret put` on Cloudflare: 3 to 32 of a-z and 0-9, with single `.` or `_` between them, starting with a letter. Restart the API and set the password from `01_Source_Code/Backend/`:

```bash
python ../Other_Files/scripts/set_admin_password.py
```

Without it nobody can add the first staff member. Run it again to change the password.

Before real accounts are used, end the made-up posts from `01_Source_Code/Backend/`. Look at the numbers first:

```bash
python ../Other_Files/scripts/seed_demo_staff.py --end --dry-run
python ../Other_Files/scripts/seed_demo_staff.py --end
```

## Add a person

1. Basic information: name, area and, for a local officer, **Gram panchayat** or **Municipal body**, which one, and the department.
2. Username and a temporary password. Give them to the person yourself.

The person must choose their own password at the first sign-in, and after every reset. Until then the temporary password opens nothing.

A supervisor can type a gram panchayat that is missing in their taluka. The administrator can also type a missing municipal body. The Marathi spelling helps complaints written in Marathi to find the place.

## Rules

- Everyone except the administrator acts only one level below and inside their own active area. Control follows the area, not the person who created the account.
- Usernames are never used again. They are the staff ID in cases and in the audit log.
- Firebase checks the passwords and slows down repeated wrong ones ([FIREBASE_SIGN_IN.md](FIREBASE_SIGN_IN.md)).
- **Deactivate** ends the posting and puts the open cases back into the list without an officer. It cannot be undone.
- An open session lasts up to one hour (`AUTH_TOKEN_TTL_SECONDS`) after a reset or a deactivation. After a deactivation the posting no longer opens cases.
- Creation, reset, deactivation, password change and new places are in the audit log, without passwords.

## How a complaint finds its officer

1. The AI suggests the problem type. The official rules turn it into a department.
2. The place is the area that the citizen chose, or a smaller stored place inside it that their words name. On chat and phone it is the one stored place that the words name.
3. The system picks an active officer of that area **and** department with the fewest open cases, and writes the reason to the audit log.
4. If nobody fits, or the case is sensitive, it waits without an officer.

This choice is a fixed rule. Names and usernames of officers are not sent to the AI provider.

## Limits

- Cases that already wait are not handed out when an officer is added. Use **Auto-assign** or give them by hand.
- A case whose words name only a taluka, only a town, or an unknown place has no confirmed area. A supervisor whose office has no department can read it, from the whole district, unless it is sensitive. They can change it only when its first deadline passes and it moves up to them.
- A new municipal body has no zones, so it can have an authority head and town officers, but no supervisor.
- An account has one area. To move a person, deactivate the account and create another one.
- There is no "forgot password" by email, and a deactivated account cannot be activated again.
- `AUTH_DEV_LOGIN_ENABLED=true` shows **View as** without a password, on a developer's machine only.
