# Pranav: live demo, languages, channels, hosting

**Your job:** show that it works. Talk about what the person on screen needs, not about buttons.

## Prepare before you go on

1. Browser window A: signed in as **Citizen**. Window B (private window): signed in as **Admin**. A phone or Telegram Desktop with the bot open.
2. File these beforehand, because background work takes a minute or two:
   - **Duplicate pair:** the same street light in the same place, once by Telegram and once by the website. Check that both appear in one incident on the **Incidents** page. If they do not, group them by hand and say so.
   - **Sensitive case:** a made-up harassment complaint.
   - **Spare normal case** that is already waiting for the citizen, in case the live one is slow.
3. Have this text ready to paste:
   `लोहा येथील बाजार चौकात मोठा खड्डा पडला आहे, दोन दुचाकी घसरल्या`
   ("There is a big pothole in the market square in Loha, two bikes slipped.")
4. Use made-up complaints only. No real names or numbers.

## Your script (2:30)

| Time | Do | Say |
|---|---|---|
| 0:00 | Window A, **Report a problem**, chat, paste the Marathi text | **"I am a citizen in Loha. I write in Marathi, the way I would tell a neighbour. I do not choose a department."** |
| 0:15 | Wait for the draft (about 15 seconds) | "The system finds the language, the problem and the place. If the place was missing, it would ask me." |
| 0:35 | Point at the draft, press **Confirm & Submit** | **"Nothing is sent until I confirm. Now I have a number to follow it."** |
| 0:50 | Show the Telegram chat | "The same works in Telegram, also with a voice message. Both use the same system and the same database." |
| 1:05 | Window B, **Complaints**, open the new case | **"This is the officer's side. The AI suggestion is here, and what the rules decided is here, separately."** |
| 1:20 | **Take this case**, write a short fix, **Send fix to the citizen** | "The officer does the work and says what was fixed. The officer cannot simply close it." |
| 1:40 | Window A, open the case, **No, it is not fixed**, give a reason | **"The citizen is asked: is it really fixed? I say no, and the same complaint opens again, with its history."** |
| 2:00 | Window B, open the sensitive case | **"This one is sensitive. The name is hidden and a person must handle it. No automatic work order."** |
| 2:15 | Open **Incidents** | "And here two reports of one street light are one incident. Samarth will explain why the AI is not allowed to decide everything." |

**If the AI is slow:** "While it reads, notice that the page tells the citizen it is working." Then open the spare case.
**If it fails:** "Here the system falls back to choosing the category by hand, so the citizen is never stuck." Then play the video.
**If you see "too many requests":** wait a minute. The limit is 120 requests a minute from one computer. Do not refresh again and again.

Do not show a supervisor-only step you have not practised. Do not open `.env` or a terminal.

## What works and what does not

| Channel | Status |
|---|---|
| Website, form and chat | Works |
| Telegram, text and voice | Works. The automatic tests used a stand-in, so test it by hand with the real bot |
| WhatsApp | Built, tested with a stand-in, needs an official account |
| Phone call | Built, tested with simulated calls, needs a paid Twilio account |
| Phone app (Flutter) | Code written, not yet tried on a real phone |
| Hosting on Cloudflare | Setup written, not deployed |

## Questions for you

### Basic

**Which languages does it support?**
Marathi, Hindi and English.

**Must the citizen choose the language?**
Not in the chat. It detects the language and answers in it.

**What if someone cannot read or write?**
They can send a voice message. A phone line is built too, but needs a paid account before it can go live.

**What if there is no internet?**
On the website, a report can be kept on the phone and sent when the connection is back. Without any internet, the phone line would be the answer.

**Is it free for citizens?**
Yes, that is the plan. They pay only for their own internet or call.

**Do I need an account?**
For the demo we use a test sign-in. A complaint from Telegram can be followed on the website with a one-time code. Proper sign-in for new website users is still to be built.

**Can I send a photo?**
Yes. In Telegram, send a photo, video or voice note with the complaint, or add one later with /proof. The website and the app take photos too. The AI describes what it sees, and an officer checks it.

**How do I know what is happening?**
You have a complaint number. The website shows each step, and Telegram sends a message when the status changes.

**Why does it take 15 seconds?**
The AI needs about 3. We think most of the rest is the distance to our database, which is not in India. Hosting both close together should cut it.

### Medium

**What if a person mixes Marathi and English?**
The model usually understands mixed text. If it is unsure, it asks or sends the case to a person. We have not measured this on a large set.

**How good is the voice recognition?**
It uses Whisper on our own machine. We tested an English voice message from start to end. Marathi and Hindi speech is not properly tested yet, so the citizen always reads and confirms the text.

**Can old people use it?**
It is a normal chat with large text and few steps. We have not yet tested it with older users, and that should be part of a pilot.

**What if the citizen gives the wrong place?**
They see the place in the draft and can change it. If it is missing, the system asks.

**What if somebody taps "Send" five times?**
One complaint is saved. We tested double taps and repeated messages.

**What if the server restarts in the middle of a chat?**
The draft is in the database, so the chat continues. We tested that by stopping the server.

**Why Telegram and not only WhatsApp?**
A Telegram bot is free and quick to set up. WhatsApp needs an approved business account. The same system serves both.

**What technology do you use?**
Next.js for the website, FastAPI in Python for the server, PostgreSQL for data, LangGraph for the intake steps, and Gemini for language.

### Hard

**Is it deployed? Can I open it on my phone now?**
The website runs on this laptop. The Telegram bot can be used from any phone while the laptop is on. The Cloudflare setup is written but we have not deployed it.

**How many users can it handle?**
We have not done a load test, so I will not give a number. The server and the background worker are separate and can grow separately. The likely first limits are the AI provider and the database connections.

**What happens if 10,000 people complain after a flood?**
Complaints from the form are saved first and the AI work waits in a queue, so nothing depends on the AI being fast. Repeated reports are grouped. The chat would become slow, because it needs the AI for each message. That needs a load test before a real launch.

**How would you connect to a real department?**
A work order is already sent as a signed web message with retries. Each department needs to give us an address and agree on the format. Departments without a system can use our dashboard.

**Can somebody flood you with fake complaints?**
There is a request limit, and similar reports are grouped. Without proven phone numbers this is not solved. SMS sign-in is the next step.

**Can a photo or its place be faked?**
Yes, a changed phone can send a false place. So a photo is a hint for the officer, not proof.

**Why not a simple Google Form and a spreadsheet?**
A form cannot ask what is missing, hide a victim's name, link ten reports of one pothole, or ask the citizen if it was really fixed.
