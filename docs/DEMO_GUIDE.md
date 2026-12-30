# Demonstration guide

How to show the platform to judges. Use made-up complaints only. The roles follow [the workflow](../TAKRARSETU_COMPLAINT_WORKFLOW.md).

## Before you start

1. The API, the worker, the Telegram bot and the website run (commands: [START_HERE](implementation/START_HERE.md)).
2. The database has the policy versions V2, V3 and V4, loaded in that order on the Admin page. They hold the deadlines. Without them no case moves up.
3. `scripts/seed_demo_staff.py` has run after the policy versions. It adds made-up officers, supervisors, an authority head and a collector.
4. Use two browser windows, one for the citizen and one private window for staff.

## Ways to report

| Way | How | Needs |
|---|---|---|
| Website | `/login`, citizen, then **Report a problem**: type, photo with place, check, confirm | Nothing more |
| App | The same steps in the app | An APK built with the address of the API |
| Telegram | Write the problem to the bot in English, Marathi or Hindi, send a photo, confirm | The bot token |
| Phone | Call, choose a language, say the problem, press the key to confirm. The number is spoken and sent by SMS | A Twilio account and number, a public API address |
| WhatsApp | The same talk as on Telegram | Meta settings ([setup](WHATSAPP_SETUP.md)) |

Every way ends with one number, `HF-2026-...`, in the same list. Staff see under **Came in by** how it arrived and solve it in the same way.

The Sarvam phone agent is set up outside this repository. Its complaints arrive as website complaints, in the database of the API that it calls.

## Who does what

| Level | Page | Controls | Watches |
|---|---|---|---|
| Local officer | Workspace | Start, proof photo and report, question to the citizen, move to another department | Own cases |
| Local supervisor | Team, Departments | Give a case to an officer, check a fix, instruct | Officers |
| Authority head | Team, District | Take a case from the human help queue, give it to an officer, instruct | Supervisors and officers |
| Collector | District, Team | Instruct, sign off sensitive cases on record | Every level |
| System admin | Admin | Postings and policy. Never decides a case | The platform |

The collector's sign-off and every instruction are saved on the case and in the audit log. They change no status, person or deadline.

## Main story, about six minutes

1. **Citizen:** report a pothole. Show the number and the deadline.
2. **Supervisor:** open **Team**. The case is under **Without an officer**. Open it, then **Give to an officer**.
3. **Officer** of that department: open **Workspace**, start the case, add the proof photo and send the report.
4. **Supervisor:** check the fix if it asks for a check. Private and uncertain cases always do.
5. **Citizen:** the message "solved" appears on the channel they used. Answer **no, not fixed**.
6. **Supervisor:** the case is under **Moved up to you**, with the same number and history. Give it to the officer again.
7. **Citizen:** after the second fix, answer **yes**. Only now is it resolved.

## Escalation

A missed deadline moves a case one step:

1. Officer to the local supervisor.
2. Supervisor to the authority head.
3. Authority head to the human help queue. Nobody owns it until an authority head presses **Take this case**.

Real deadlines last days. For a quick look on throwaway data, run `python scripts/demo_hackfusion_extensions.py`: it moves the clock and shows every step. A dispute by the citizen moves a case up at once.

## Honest answers

- Staff, postings and policy files are made up. No department is contacted.
- AI suggests the type and the urgency. Rules decide the department and the deadline, and people decide private cases.
- The workflow does not say who must finally close a disputed case, or who takes the human help queue. We let the authority head take it.
