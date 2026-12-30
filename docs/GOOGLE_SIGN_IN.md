# Sign in with Google

Citizens and staff can sign in with Google once a client ID is set. Without it the button is hidden. There is no client secret: the browser gets a signed token from Google and the API checks its signature, audience, issuer and age.

## 1. Make the client ID (owner)

1. Open console.cloud.google.com, make a project, and open **Google Auth Platform**.
2. **Branding**: app name TakrarSetu, a support address, and the public address of the `/policies` page.
3. **Audience**: External. While it is in testing, add the test accounts.
4. **Clients**, **Create client**, type **Web application**. Under **Authorised JavaScript origins** add each website address without a path, for example `http://localhost:3000`, `http://localhost` and the public address. No redirect address is needed.
5. Copy the client ID. It ends with `.apps.googleusercontent.com`.

## 2. Settings

In `backend/.env` (or `npx wrangler secret put` for the second one):

```bash
GOOGLE_CLIENT_ID=1234-abc.apps.googleusercontent.com
GOOGLE_STAFF_ACCOUNTS={"collector@example.org": {"actor_id": "COLLECTOR-NANDED", "role": "collector"}, "water@example.org": {"actor_id": "OFFICER-WATER-1", "role": "officer", "department_code": "d002"}}
```

Run `alembic upgrade head` (migration `0029`), then restart the API.

- Everyone in `GOOGLE_STAFF_ACCOUNTS` gets that role. Everyone else becomes a citizen.
- Roles: `officer` (needs a department), `supervisor`, `authority_head`, `collector`, `admin`.
- Use only addresses of a Google mailbox or a Google Workspace. Google does not vouch for other addresses, so the API ignores them for staff.
- An `authority_head` sees only the area of their post. `scripts/seed_demo_staff.py` shows how posts are stored.

## 3. Test

Open `/login` in a private window. A citizen account must open **My complaints**, a listed address must open the staff pages. "Error 400: origin_mismatch" means that the website address is missing in step 1.4.
