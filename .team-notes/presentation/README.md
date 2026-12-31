# TakrarSetu: presentation pack

Read this page first, then your own file, then `questions-everyone.md`.

| File | For |
|---|---|
| `1-krushna.md` | Opening, the six agents, closing |
| `2-pranav.md` | Live demo, languages, channels, hosting |
| `3-samarth.md` | Safety rules, privacy, roles, routing |
| `4-shivam.md` | Past cases, duplicates, late-case warnings, proof of work |
| `questions-everyone.md` | Questions any of us can get, from very basic to very hard |

The parts follow what each person worked on in the Git history. If you swap parts, swap the whole file.

> **Keep this folder private.** It lists our weak points. Do not push it to a public repository.

## The one sentence we all know by heart

> "TakrarSetu lets a citizen of Nanded report a problem in Marathi, Hindi or English, sends it to the right department, and closes it only when the citizen says it is fixed."

And our rule:

> **"AI recommends. Fixed rules decide. The citizen confirms."**

## Running order (8 minutes)

| Time | Who | Part |
|---|---|---|
| 0:00 to 1:30 | Krushna | The problem and our idea |
| 1:30 to 4:00 | Pranav | Live demo, citizen and officer |
| 4:00 to 5:30 | Samarth | Safety, privacy, routing |
| 5:30 to 7:00 | Shivam | Memory, duplicates, late-case warnings |
| 7:00 to 8:00 | Krushna | The six agents, honest status, close |

We do not know the exact time slot yet. Ask the organisers.

- **5 minutes:** Krushna 1:00, Pranav 2:00, Samarth 0:45, Shivam 0:45, Krushna 0:30.
- **3 minutes:** Krushna 0:40, Pranav 1:30, Samarth 0:20, Shivam 0:20, Krushna 0:10. Use only the lines in **bold** in your script.

## What judges score

This table comes from our own audit file. Check it against the official page before the day.

| Points | Topic | Who covers it |
|---|---|---|
| 20% | Understanding the real problem | Krushna |
| 20% | Technical quality, working agents | Krushna, Shivam |
| 15% | Innovation, sensible use of AI | Krushna, Shivam |
| 15% | Feasibility, integration | Pranav |
| 10% | Security, privacy, responsible AI | Samarth |
| 10% | Accessibility, inclusion | Pranav |
| 10% | Traceability, demo quality | Pranav shows it, Samarth explains it |

## Numbers we may say

Everyone uses the same numbers. If a number is not here, say "I don't have that number with me."

| Fact | Number |
|---|---|
| Official sample data | 30 complaint types, 20 departments, 16 talukas, 800 past complaints. All made up by the organisers |
| Sensitive types | 5: exposed wire, women's safety, child protection, public threat, confidential medical access |
| Agents | 6. Two use the language model, four use rules, search or a trained model |
| Language model | Gemini 3.5 Flash-Lite. It replaced the local model Qwen |
| Category test | 11 of 11 correct, on 11 complaints **we wrote ourselves**. Always add "small test" |
| Automatic tests | 394 unit tests and 105 database tests pass |
| Full run with Gemini | 17 of 17 intake checks, 30 of 30 officer checks, 14 of 14 browser checks |
| Speed | About 15 seconds for a reading on our current setup, where the database is far away |
| Late-case model | Off by about 2.5 days on average, against 2.7 for a simple guess. Trained on made-up data |
| AI confidence limit | Below 0.75 a person must review |

## Never say these

| Do not say | Why | Say instead |
|---|---|---|
| "It is 100% accurate" | 11 examples prove very little | "All 11 in our small test were correct. A larger test is next" |
| "It is live in Nanded" | It is a prototype | "It is a working prototype on made-up data" |
| "It is hosted on Cloudflare" | Only prepared, never deployed | "The setup is ready, we have not deployed it" |
| "It contacts real departments" | Those deliveries are simulated | "It creates a real work order in our system. The outside message is simulated" |
| "WhatsApp is live" | It runs against a stand-in | "The connection is built, it needs an official account" |
| "The citizen is fully anonymous" | Authorised people can trace a case | "The name is hidden from staff views" |
| "No data leaves our server" | Gemini receives the complaint text | "Phone numbers and emails are removed first. The text goes to Gemini" |
| "The AI solves complaints" | People do the work | "The AI sorts and prepares. People fix and decide" |

## How to answer any question

1. **Answer first**, in one sentence. Then give one reason or example. Then stop.
2. Know who takes what: Krushna for the idea and AI, Pranav for channels and hosting, Samarth for safety and data, Shivam for search and prediction.
3. If it is not yours, say "Samarth built that part," and hand over. Do not correct each other in front of the judges. Add "One more point" instead.
4. If you do not know, say: "I don't know that for certain. I would check it by ..." This is better than a guess.
5. If a judge finds a real weakness, agree, then say how you would fix it.
6. If something breaks, say what should have happened and move to the backup video.

## Fix or decide before the day

- [ ] **Public trace link.** Our notes say the brief asks for one. The code exists but it is switched off. We only have our own "AI steps" page and the complaint trace page.
- [ ] **Replace the Gemini key.** The present one was shown in a session log.
- [ ] **Decide whether sensitive complaints go to Gemini.** Until then use made-up complaints only.
- [ ] Record a backup video of the demo, 2 to 5 minutes: one normal case, one sensitive case, one duplicate.
- [ ] Slides: at most 6, in the official template. Title, solution, technical approach, feasibility, impact, references.
- [ ] Check whether the slide template link must be public on Google Drive.
- [ ] Read the event's rule on AI coding tools and agree on one honest answer.

## Morning of the event

- [ ] Laptop charged and plugged in, sleep mode off, phone hotspot ready.
- [ ] API, website, worker and Telegram bot are running.
- [ ] `http://127.0.0.1:8000/health/ready` shows `ok`.
- [ ] One full test complaint filed, then the demo cases prepared (see `2-pranav.md`).
- [ ] Notifications off, browser zoom 125%, no `.env` file or terminal open on the shared screen.
- [ ] Two full practice runs with a timer. One of them with someone asking the hard questions.
