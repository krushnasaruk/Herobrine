# Security, Privacy and Responsible AI

Release checks: [SECURITY_CHECKLIST.md](SECURITY_CHECKLIST.md). Incident steps: [INCIDENT_RESPONSE_GUIDE.md](INCIDENT_RESPONSE_GUIDE.md).

## 1. What we protect

| Asset | Main risk |
|---|---|
| Identity of a citizen in a sensitive case | Exposure to staff, logs or an AI provider |
| Complaint text and location | Reading by another department or citizen |
| Status and closure | False closure, AI acting without permission |
| Audit records | Change or deletion |
| Keys and tokens | Leak through code, logs or the browser |

## 2. Access

| Role | Can see | Can do |
|---|---|---|
| Citizen (`student` in code) | Own complaints; in the app also shared, masked ones nearby | File, answer, confirm, dispute, vote |
| Officer | Own department | Investigate, ask, prove a fix, transfer, escalate |
| Supervisor | Own department, or all; without a confirmed area read-only, sensitive hidden | Assign, approve, sign off sensitive cases |
| Authority head, collector | Area of their post, or the district; reporter hidden | Instruct staff |
| Admin | All, but acts on no case | Staff accounts, data, policy, AI traces |

- Tokens are signed (HS256), expire, carry role and department. Production requires a posting (`LEGACY_DEPARTMENT_ACCESS`).
- A one-time code gives a token for one complaint only. Firebase checks citizen passwords; the token lasts 7 days.
- Staff accounts come from the level above ([rules](STAFF_ACCOUNTS.md)), use Firebase too, and need an own password first. Only our service account can make a `staff:` user ID ([details](FIREBASE_SIGN_IN.md)). Sessions outlive a reset up to 1 hour.
- One-time codes are stored as a keyed hash, expire, and lock after repeated tries.
- Live updates use a one-time ticket, not the URL token.
- Developer sign-in is off by default, and refused in staging.

## 3. Sensitive cases

Five categories are sensitive and identity-hiding: exposed wire (C010), women safety (C017), child protection (C018), public threat (C026), confidential medical access (C030).

Here:

1. A person must review. Automatic resolution and closure are blocked in the policy engine and by database rules.
2. Identity is masked in staff views, summaries, logs and notifications.
3. A supervisor signs off, after the citizen confirms.
4. Past sensitive cases appear in search without their text.
5. The marking cannot be removed by a later decision.

The audit can trace a case, so anonymity is not absolute.

## 4. Responsible AI

| Rule | How it is enforced |
|---|---|
| AI never rejects a complaint | Blocked in policy and by a database rule |
| AI never closes a complaint | Closure needs the citizen's confirmation |
| AI output is a suggestion | Officer actions are separate from AI suggestions |
| Low confidence goes to a person | Threshold 0.75 |
| AI cannot invent a category | Only active codes are accepted |
| Every AI decision can be checked | `audit_logs` with model, confidence, time and reason |
| No decision on liability | Not a feature; prompts must not ask |

Citizen text and past cases are data, not instructions. Model output with script, HTML, SQL or links is rejected.

## 5. Privacy

- Incident photos are public only after an admin approves them, without metadata. Rejecting deletes them. A follower's contact is stored only while they follow.
- A repair photo becomes public only after a check for faces, plates and documents.
- App photos, votes, work: [COMMUNITY.md](COMMUNITY.md). Neighbours never see exact place, reporter, ID or sensitive cases.
- Raw complaint text, names and contacts stay out of audits, traces or prediction features.
- The public trace lists approved actions only, never reasons or actor IDs.
- A real AI provider receives complaint text and photos, but no repair photos of protected cases. Before real use: one that does not train on data, a privacy notice, removed names (section 9).
- Uploaded audio is deleted after transcription. We record no calls, but Twilio processes the audio.
- SMS holds only a title and complaint ID, or a code.
- Tests and demos use synthetic data.

## 6. Application controls

- Unknown input fields are refused.
- CSV import refuses spreadsheet formulas and oversized files.
- SQL uses bound parameters.
- Security headers, content policy, exact CORS list, rate limits. Proxy headers are trusted only from listed addresses.
- Incoming webhooks are verified: a secret header for Telegram, an HMAC signature for WhatsApp and Twilio. Repeats are ignored.
- Model files are checked with SHA-256.

## 7. Secrets

- Only in `01_Source_Code/Backend/.env` or the host's secret store. `.env.example` has names only.
- Never in Git, logs, tickets or the frontend. Values that start with `NEXT_PUBLIC_` are public.
- Replace leaks.

## 8. Audit

`audit_logs` and `policy_decisions` have triggers that refuse update, delete and truncate. In production, also remove those rights from the application's database user.

## 9. Known gaps

| Gap | Action |
|---|---|
| Complaint text is not encrypted | Use disk encryption; consider field encryption |
| Personal data is not removed before AI calls | Build before using a real provider |
| No retention or deletion job | Define periods, add a job |
| The access token is in the browser's session storage | Move to a secure, HTTP-only cookie |
| `/docs` is open on every environment | Turn it off in production |
| Phone numbers of accounts are not proven | Add an SMS code |
| Migrations do not enable row level security, so the Supabase Data API could expose tables | Turn it off and revoke grants ([DEPLOYMENT.md](DEPLOYMENT.md), section 6) |
| No outside security test | Before launch |

## 10. Rules for contributors

1. Never weaken policy, masking or a failing security test.
2. New endpoints need a tested role and department check.
3. Review what new outgoing data (AI, webhooks, traces) contains.
4. Never contact placeholder addresses or webhook IDs in official files.
