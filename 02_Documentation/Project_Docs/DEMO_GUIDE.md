# Demonstration guide

How to show the platform to judges. Use made-up complaints only. The roles follow [the workflow](TAKRARSETU_COMPLAINT_WORKFLOW.md).

## Before you start

1. The API, the worker, the Telegram bot and the website run (commands: [START_HERE](implementation/START_HERE.md)).
2. The database has the policy versions V2, V3 and V4, loaded in that order on the Admin page. They hold the deadlines. Without them no case moves up.
3. `01_Source_Code/Other_Files/scripts/seed_demo_staff.py` has run after the policy versions. It adds made-up officers, supervisors, an authority head and a collector. Real staff sign in with accounts from the page **Staff accounts** ([rules](STAFF_ACCOUNTS.md)).
4. Use two browser windows, one for the citizen and one private window for staff.
5. As the citizen, choose a taluka as your area, for example Loha, and allow camera and location.

**Which supervisor:** a supervisor of a department sees all its cases, also Telegram cases without an area. The supervisor for all departments has the made-up posting for the talukas and works on cases with a taluka. Cases without a confirmed area, such as Telegram ones, are read-only for them, and sensitive ones are hidden. A case that moves up goes to that supervisor first when its place is known.

## Ways to report

| Way | How | Needs |
|---|---|---|
| Website | `/login`, citizen, then **Report a problem**: type, photo with place, check, confirm | Nothing more |
| App | The same steps in the app | An APK built with the address of the API |
| Telegram | Write the problem to the bot in English, Marathi or Hindi, send a photo, confirm | The bot token |
| Phone (off, a teammate adds it) | Call, choose a language, say the problem, press the key to confirm. The number is spoken and sent by SMS | A Twilio account and number, a public API address |
| WhatsApp | The same talk as on Telegram | Meta settings ([setup](WHATSAPP_SETUP.md)) |

Every way ends with one number, `HF-2026-...`, in the same list. Staff see under **Came in by** how it arrived and solve it in the same way.

The Sarvam phone agent is set up outside this repository. Its complaints arrive as website complaints, in the database of the API that it calls.

## Who does what

| Level | Page | Controls | Watches |
|---|---|---|---|
| Local officer | Workspace | Start, proof photo and report, question to the citizen, move to another department | Own cases |
| Local supervisor | Team, Departments, Staff accounts | Add officers, give a case to an officer, check a fix, instruct | Officers |
| Authority head | Team, District, Staff accounts | Add supervisors, take a case from the human help queue, give it to an officer, instruct | Supervisors and officers |
| Collector | District, Critical matters, Talukas and map, Audit (example data), Currently filing, Team, Staff accounts | Add authority heads, instruct, sign off sensitive cases on record | Every level |
| System admin | Admin, Staff accounts, Currently filing | Accounts of every level, policy. Never decides a case | The platform |

The collector's sign-off and every instruction are saved on the case and in the audit log. They change no status, person or deadline.

## Main story

1. **Citizen:** report a pothole. Show the number and the deadline. Potholes belong to the Road Inspection Cell.
2. **Local supervisor**, all departments: open **Team**. The case is under **Without an officer**. Open it, then **Give to an officer**.
3. **Local officer**, Road Inspection Cell: open the case in **Workspace** and send the proof. A pothole needs a photo before and a photo after the work.
4. **Local supervisor:** open the case, compare the photos and approve. Nobody can approve their own work.
5. **Citizen:** the solved message appears on the channel they used. Answer **No, it is not fixed** with a reason.
6. **Local supervisor:** the case is under **Moved up to you**, with the same number and history. Give it to the officer again.
7. **Officer and supervisor:** proof and approval again.
8. **Citizen:** answer **Yes, it is fixed**.
9. **Local supervisor:** the policy wants a person to check these cases, so press **Close as solved**. Only now is it resolved.
10. **Collector:** open **District** and show that every step was visible from above.

## Escalation

A missed deadline moves a case one step:

1. Officer to the local supervisor.
2. Supervisor to the authority head.
3. Authority head to the human help queue. Nobody owns it until an authority head presses **Take this case**.

Real deadlines last days. For a quick look on throwaway data, run `python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py`: it moves the clock and shows every step. A dispute by the citizen moves a case up at once.

## Honest answers

- Staff, postings and policy files are made up. No department is contacted.
- AI suggests the type and the urgency. Rules decide the department and the deadline, and people decide private cases.
- The workflow does not say who must finally close a disputed case, or who takes the human help queue. We let the authority head take it.
