# TakrarSetu: what we have built so far

> **Historical document.** Written on 30 December 2026, before the work of 31 December. For the current state, read the [README](../README.md) and the [judging guide](../JUDGING_GUIDE.md).

Date: 2026-12-30. Based on the Git history, the code and the test results.

## 1. Summary

TakrarSetu is a complaint system for Nanded district. A citizen describes a problem in Marathi, Hindi or English. The system finds the type and the department, the citizen confirms, and a normal case is closed only after the citizen says it is fixed.

- **Working now, on our own computer:** website, officer dashboard, Telegram bot, six agents, background worker, Supabase database.
- **AI model:** Gemini 3.5 Flash-Lite. It replaced the local model Qwen, whose code has been removed.
- **Tests:** 458 unit tests and 108 database tests pass.
- **Not done:** hosting, real department connections, a large accuracy test. All data is made up.
- **Not saved in Git yet:** the six-agent work and the last fixes (78 changed files and 44 new ones before this report).

## 2. Timeline

| Date | What was done | By (Git name) |
|---|---|---|
| 3 Dec | Project started | krushna saruk |
| 6 Dec | First full version: security rules, citizen confirmation, AI steps page, officer, supervisor and admin pages | "Your GitHub Username" |
| 23 Dec | Department messages, voice upload, mood detection, stronger Telegram, officer directory, routing, workload | "Your GitHub Username" |
| 24 Dec | Portal rebuilt as TakrarSetu for Nanded | pranavms09 |
| 28 Dec | Six roles, offices and areas, access checks in the server, routing by area | samyy45 |
| 28 Dec | Repairs to closing, department limits and staff lists | pranavms09 |
| 29 Dec | Version 2: live updates, speed, audit documents | krushnasaruk |
| 29 Dec | Resolution review with evidence | Shivam Sirsat |
| 30 Dec | HackFusion extensions | Unknown-Shiva |
| 30 Dec | Phone calls, voice agent, citizen community, Cloudflare setup, phone app | pranavms09 |
| 30 Dec | 35 extension tasks, repairs and audits | samyy45 |
| 30 Dec | Six agents connected, all branches merged, database upgraded, Gemini connected, full tests | PR #7, merged |
| 30 Dec | Missing parts of the seven extensions, demo staff | not committed yet |

The commits named "Your GitHub Username" came from a computer where Git had no name set.

## 3. How it fits together

```
Website ----+
Telegram ---+--> one server (FastAPI) --> one database (PostgreSQL)
WhatsApp* --+        |                          ^
Phone* -----+        v                          |
             Agent 1 + rules check      background worker
             (before saving)            Agents 2, 3, 4, 5, 6 (after saving)
                     |                          |
                     +------ one AI model ------+
```

\* Built, but not connected to a real account.

## 4. The six agents

| # | Agent | Uses the language model | Main code | Checked with Gemini |
|---|---|---|---|---|
| 1 | Intake | Yes | `01_Source_Code/Backend/app/ai/orchestration/nodes.py` | Yes, web and Telegram |
| 2 | Safety and policy | No, fixed rules | `01_Source_Code/Backend/app/policy/engine.py` | Yes |
| 3 | Past cases | No, search by meaning | `01_Source_Code/Backend/app/historical/services/retrieval_service.py` | Yes |
| 4 | Duplicates | No, scores | `01_Source_Code/Backend/app/historical/services/duplicate_detection_service.py` | Yes |
| 5 | Late-case prediction | No, trained model | `01_Source_Code/Backend/app/prediction/services/sla_prediction_service.py` | Yes |
| 6 | Action | Yes, then checked by code | `01_Source_Code/Backend/app/ai/action_planner.py`, `01_Source_Code/Backend/app/ai/tools.py` | Yes |

Steps 2 to 6 run as a saved job (`01_Source_Code/Backend/app/ai/orchestration/post_submission.py`). After a crash the job continues, and it does not create a second work order.

## 5. What we built

### For citizens
- Website with a chat and a form, and a Telegram bot with text and voice, on the same system.
- Marathi, Hindi and English, with automatic language detection in the chat.
- Questions when the place or a detail is missing. A draft that can be changed. Nothing is sent before the citizen confirms.
- Complaint number, status page, notices, and one-time codes to open a Telegram complaint on the website.
- "Yes, it is fixed" or "No, it is not fixed". A "no" opens the same case again.
- Reports can be kept on the device when the connection is lost.

### For officers and supervisors
- Case list and case page with AI suggestion, rule decision, similar cases, duplicates, risk of being late, mood and work orders.
- Take a case, ask the citizen, add notes, move, escalate, propose a fix.
- Citizen proof: a photo, video or voice note through Telegram or the web. The model describes it, and officers get a summary report. Protected cases show no story there.
- Evidence: before and after photos or a work note, warnings for reused photos, cut-outs, wrong time or place, a short text on what changed, supervisor review.
- Several departments on one case, with tasks that wait for each other.
- Pages for incidents, departments and AI steps. Live updates without reloading.

### Safety and privacy
- The official sheets decide department, deadline and sensitivity, not the AI.
- Sensitive cases always go to a person, hide the name and are never closed automatically.
- The AI cannot reject or close a complaint. Below 0.75 confidence a person reviews.
- Officers see only their department. The server checks it.
- The audit log cannot be changed, deleted or emptied through the application.
- Phone numbers, ID numbers and emails are removed before text goes to Gemini.
- Instructions hidden in a complaint are treated as plain text.

### Data
- Official data: 30 complaint types, 20 departments, 16 talukas, 800 past cases.
- 1,600 past cases searchable by meaning in all three languages (800 official and 800 of our own made-up cases).
- 29 database changes (migrations), joined into one line.

## 6. The seven compulsory extensions

| # | Extension | State |
|---|---|---|
| 1 | Change rules while running (V2, V3, V4) | Works. The four faulty files are refused. Not loaded in our real database |
| 2 | Harmful or tricky input | Works for text. Text inside pictures is not read |
| 3 | Tasks across departments, hand-off loops | Works. Staff can hand over a task, and a repeated back-and-forth stops and alerts a supervisor. Every task has an owner |
| 4 | Checking field evidence | Reused photos (also from other cases), cut-outs, other places and missing details are flagged. A new false photo cannot be proven |
| 5 | Silent citizens, offline, WhatsApp | Reminders work, and a report written offline is sent by itself later. WhatsApp only with a stand-in |
| 6 | Problems that come back | Works, suggests an inspection |
| 7 | Reopening and escalation | Works in tests. The real database has made-up staff for each level. It needs policy V2 |

## 7. The last round of work

**Connected and merged**
- All six agents on one shared model, for both Telegram and the website.
- Merged the GitHub updates, including pull request 5, and solved all conflicts.
- Local multilingual search model instead of the test stand-in, and local voice recognition.

**Moved from Qwen to Gemini**

| | Qwen, local | Gemini 3.5 Flash-Lite |
|---|---|---|
| Time for the full intake test | about 12 minutes | 51 seconds |
| Our 11 made-up complaints | not run on the same set | 11 of 11 correct |
| Known mistake | once filed a pothole under parks | none seen in this small test |

**Problems found and fixed**
- The website could not be built after pull request 5.
- The missing before/after evidence rule and the citizen's escalation history caused errors.
- Work orders did not follow a changed policy.
- The API could not start on Windows because a time zone package was missing.
- Waiting for the AI used up the citizen's time limit.
- A second complaint in one chat did not get its own number.
- Staff notes did not appear live.
- Private pages could be stored by the browser after an error.

**The real database**
- Backed up, a restore rehearsed, then upgraded. No rows were lost.
- Search index rebuilt: 1,619 entries.
- API, website, worker and Telegram bot started against it.
- On 30 December one complaint (street light) came in through the real Telegram bot. It was saved and the background agents finished their work on it.

## 8. Test results

| Check | Result |
|---|---|
| Unit tests | 458 passed |
| Tests with a real test database | 108 passed |
| Website: types, style, 14 tests, build | Passed |
| Full run with Gemini, intake | 17 of 17 |
| Full run with Gemini, dashboard and agents | 30 of 30 |
| Full run with Gemini, browser | 14 of 14. An earlier run failed 2 checks because it hit the request limit |
| Wrong AI key or no connection | Falls back to choosing the type by hand |

The full runs used a temporary database and a stand-in for Telegram. The database tests were repeated after the last changes.

**The required scenarios**

| Scenario | Result |
|---|---|
| Normal complaint | Sorted, one work order created, fix proposed, citizen said no, opened again, fixed, confirmed, closed |
| Sensitive complaint | Went to a person, name hidden, no work order |
| Same problem reported twice (Telegram and web) | One incident, two complaint numbers |
| AI not available | Citizen continues by hand |

## 9. What is not finished

| Gap | Why it matters |
|---|---|
| **Public trace link is off** | Our notes say the brief asks for it |
| **Gemini key must be replaced** | It was shown in a session log |
| **Sensitive complaints go to Gemini** | Names and the story are included. To be decided. Use made-up complaints until then |
| **No large accuracy test** | 11 examples are not enough. Our target is 85% |
| **Only made-up people in the office hierarchy** | `01_Source_Code/Other_Files/scripts/seed_demo_staff.py` adds demo staff. Real officers must be entered before real use |
| Nothing is hosted | Everything runs on one laptop |
| Department messages are simulated | No real office receives them |
| WhatsApp and phone calls | Need paid or approved accounts |
| Phone app | Never run on a real phone |
| Real Telegram bot | One real complaint went through. Voice messages, status and closing were tested only with the stand-in |
| Marathi and Hindi speech | Not properly tested |
| Sign-in for new website users | Only a test sign-in |
| Late-case prediction | Trained on made-up data, only slightly better than a simple guess |

## 10. Next steps

1. Replace the Gemini key.
2. Test the rest by hand with the real Telegram bot: voice, status, "not fixed".
3. Review the changes and commit them.
4. Switch on the public trace link.
5. Assign demo people to the higher levels, or leave that part out of the talk.
6. Practise the demo and record a backup video.

More detail: [architecture](ARCH.md), [database](DB-SCHEMA.md), [security](SECURITY.md), [deployment](DEPLOYMENT.md).
