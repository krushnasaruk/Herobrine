# TakrarSetu, seen by the people who use it

**A complaint is closed when the citizen says it is fixed.**

Asha lives in Loha, in Nanded district. There is a deep pothole in the market square, and two motorbikes have already slipped. She does not know which department repairs roads. With TakrarSetu she does not need to.

[Live demo](https://takrarsetu-web.pranavms09.workers.dev) · [Technical README](../02_Documentation/README.md) · [Demo script](../02_Documentation/Project_Docs/DEMO_GUIDE.md)

![TakrarSetu home page](Screenshots/web-home.jpg)

> A HackFusion 4.0 prototype for Nanded district. All complaints shown here are made up.

## Why this approach is stronger

| What usually goes wrong | What Asha gets here |
|---|---|
| She must know the right department | She describes the problem. Fixed district rules choose the department and the deadline |
| The form is in one language | Marathi, Hindi or English, typed or spoken |
| She needs a certain app or a smartphone | Website, app, Telegram, WhatsApp or a phone call, all leading to one system |
| "Closed", but the pothole is still there | She is asked if it is really fixed. "No" reopens the same complaint and moves it one level up |
| Nobody notices a missed deadline | The case moves up by itself, from officer to supervisor to authority head |
| AI makes decisions nobody can explain | AI only suggests. Rules decide, people check, and every step is recorded |

## Five ways to report, one complaint number

Every way ends with a number such as `HF-2026-GB5QSM9W`, in the same list for the officer.

| Way | Best for | State today |
|---|---|---|
| **Website** | Anyone with a browser | Live in the demo |
| **Telegram** | People who prefer to chat | Works. Voice and the closing step are still to be tried on the real bot |
| **Mobile app** | Photos on the spot, neighbours, field officers | Built and tested by code. Not yet tried on a real phone or offered for download |
| **WhatsApp** | The app most people already have | Built and tested with a simulated Meta. Not open to the public yet |
| **Phone call** | People without a smartphone or internet, or who cannot read | Built and tested with simulated calls. Needs a Twilio account to go live |

### Telegram: like telling a neighbour

Asha writes one sentence in Marathi. The bot asks only for what is missing, reads the complaint back, and sends nothing until she taps **हो, पाठवा** ("Yes, send it"). She can add a photo, video or voice note.

When the department says the work is done, the question comes to the same chat. She answers that only part of it is fixed, and the case reopens.

![Telegram conversation: reporting a pothole, and later saying that it is not fixed](Screenshots/telegram-chat.jpg)

### Phone call: no internet and no reading needed

The caller chooses a language with a key and then simply speaks. This is a real exchange with our call system, in a simulated call:

| Who | What is said |
|---|---|
| System | "Welcome to TakrarSetu. I am an automated assistant. For English, press one." Hindi and Marathi follow |
| Caller | Presses **1** |
| System | "Please tell me your complaint and where the problem is. To hear the status of your earlier complaints, press two." |
| Caller | "There has been no water in our lane in Shivaji Nagar, Nanded for three days" |
| System | "Please check your complaint. Category: Water Supply: Irregular water supply. Place: Shivaji Nagar, Nanded. [...] To submit, press one. To say it again, press two. To cancel, press three." |
| Caller | Presses **1** |
| System | "Your complaint is registered." It then reads the number aloud, twice |

With the phone service connected, the number also arrives by SMS.

### WhatsApp: the same conversation

The same steps and the same safety checks, so nobody has to learn something new. This example is in Hindi.

<img src="Screenshots/whatsapp-chat.jpg" alt="WhatsApp conversation in Hindi about a missing water supply" width="480">

### Website: guided chat or a simple form

Both are available in three languages. If someone is in danger, the page says to call 112 instead of filling in a form.

![Report form with Marathi selected](Screenshots/web-report-marathi.jpg)

### App: see it, photograph it, follow it

![Five app screens: area feed, camera, status, "Is it really fixed?" and the 100 m rule](Screenshots/app-screens.jpg)

From left to right:

1. **Her area:** what is fixed, what is waiting, and what neighbours support most.
2. **Photo on the spot:** the app takes the photo itself, with its place.
3. **Status:** the department, the due date and each update.
4. **Is it really fixed?** Neighbours can give a hint, but Asha decides.
5. **For officers:** the camera for the finished work opens only within 100 m of the reported place.

Without a signal, a report waits on the phone and is sent once when the connection returns.

## The most important screen

The department says that the work is done. The citizen has the last word.

![The question "Is it really fixed?" with the answers yes and no](Screenshots/web-is-it-fixed.jpg)

## What it does for the people who do the work

**The officer** gets a clear case instead of a raw message: a short summary, what the rules decided, similar past cases and the next steps.

![Case page with the AI summary, the rule decision and an action plan](Screenshots/web-case.jpg)

**The department** sees several reports of the same problem as one incident. One repair answers everyone, and each citizen keeps their own number.

![Incidents page with linked complaints](Screenshots/web-incidents.jpg)

**The supervisor and the Collector** see what is open, late and moved up, before people have to complain again.

![Overview with totals and charts](Screenshots/web-overview.jpg)

**Anyone who checks the system** can follow the AI steps for a complaint.

![Map of the AI steps for one complaint](Screenshots/web-ai-steps.jpg)

## What we considered for the user

| Concern | Our answer |
|---|---|
| "I made a mistake" | The complaint is read back and can be changed before it is sent |
| "I tapped twice" | Only one complaint is saved |
| "Will people know it was me?" | Neighbours never see the reporter or the exact place |
| "It is about harassment" | Sensitive cases always go to a person, the identity is hidden, and they never close automatically |
| "What if the AI is wrong or down?" | Unsure cases go to a person. If the AI fails, guided steps continue |
| "Did they really repair it?" | Before and after photos are compared, and reused or distant photos are flagged |
| "It broke again" | Problems that return at the same place are shown to supervisors |

## Proof, not promises

- **772 automated tests passed** on 31 December 2026: 701 for the backend and 36 for the website ([CI run](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595503)), and 35 for the app ([CI run](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595500)).
- **AI accuracy, small test:** 160 made-up complaints written by an AI assistant: 120 of 120 clear ones and 38 of 40 hard ones got the right type. All 29 sensitive ones stayed with a person. [Data and results](../04_Test_Cases/Sample_Test_Data/)
- **All seven HackFusion extensions pass** in one scripted run: live policy change, prompt injection, work in order, field evidence, no signal and silent citizens, returning problems, and reopening with escalation.
- **All 24,000 supplied policy cases** match a separate calculation from the rules.

## What is still open

Department connections are simulated, so no real office is contacted. Marathi and Hindi speech still has to be checked with real speakers. Delay prediction learned from synthetic cases, so it is only a hint.

## About the pictures

- **Website and dashboards:** captured from the running system with made-up data, mostly on 30 December 2026. Some pages have changed since.
- **App:** design screens.
- **Telegram and WhatsApp:** real bot replies from a local test run with the mock AI model, drawn as a chat. In that run, a script did the officer's part.
