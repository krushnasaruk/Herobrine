# Krushna: opening, the six agents, closing

**Your job:** make the judges care about the problem in the first 30 seconds, and leave them with one clear idea at the end.

## Part 1: opening (1:30)

*Slide: title, then solution.*

> Good morning. We are the team behind TakrarSetu. "Takrar" is a complaint and "setu" is a bridge.
>
> **Imagine a woman in Loha. There is a big pothole near the market. She speaks Marathi. She opens a complaint website, sees a long form in English, and has to choose a department. She does not know which one. So she gives up.**
>
> If she does file it, a second problem starts. An officer sorts it by hand. Ten neighbours report the same pothole, so it looks like ten problems. And one day the website says "closed", but the pothole is still there.
>
> **TakrarSetu fixes both sides. The citizen just describes the problem, by text or voice, in Marathi, Hindi or English. The system finds the category and the department, and she confirms before anything is sent.**
>
> The officer gets a clear summary, similar past cases, possible duplicates and a warning if the case may run late.
>
> **And our main rule is this: AI recommends, fixed rules decide, and the citizen confirms. A normal complaint is closed only after the citizen says it is fixed.**
>
> Pranav will show you this live.

## Part 2: the six agents and closing (1:00)

*Slide: the six agents.*

> What you saw is six agents working on one complaint.
>
> **One talks to the citizen. One checks the safety rules. One finds similar past cases. One finds duplicates. One warns about delays. And one creates the work order.**
>
> **Only two of the six use a language model. That is on purpose.** A language model is good at understanding people. It should not decide who sees a harassment case. Fixed rules do that.
>
> To be honest about where we are: this is a working prototype on made-up data. We tested the full path on Telegram and on the web. Hosting, real department connections and a larger accuracy test come next.
>
> **A complaint should not end when a file is closed. It should end when the problem is gone. That is TakrarSetu. Thank you.**

## The six agents, in plain words

| # | Agent | What it does | How it works |
|---|---|---|---|
| 1 | Intake | Understands the message, asks what is missing, prepares a draft | Language model (Gemini) |
| 2 | Safety and policy | Department, deadline, sensitive or not, person needed or not | Fixed rules from the official sheets |
| 3 | Case memory | Finds similar past cases | Search by meaning |
| 4 | Duplicates | Links reports of the same problem | Scores for meaning, place, time and type |
| 5 | Prediction | Warns if a case may run late | Trained model (XGBoost) |
| 6 | Action | Creates one work order, or asks for a person | Language model proposes, our code checks and acts |

**The path of one complaint:** message, draft, rules check, citizen confirms, saved. Then in the background: rules, past cases, duplicates, prediction, action.

## Questions for you

### Basic

**What does your project do?**
It takes a citizen's complaint in their own language, sends it to the right department, and follows it until the citizen says it is fixed.

**Why this name?**
Takrar means complaint, setu means bridge. It is a bridge between the citizen and the office.

**Who will use it?**
Citizens, department officers, supervisors and the district administration.

**Is this just a chatbot?**
No. The chat is only the entrance. Behind it there are safety rules, duplicate search, delay warnings, work orders and the citizen's final confirmation.

**Is it a website or an app?**
A website and a Telegram bot work today. There is also a phone app in code, but we have not tested it on a real phone.

**What is an agent?**
A part of the system with one job. It gets a task, uses only the tools it is allowed to use, and hands over its result.

**What is AI doing here?**
It reads messy human text and turns it into a clear complaint. It also suggests the next action.

**Did you make your own AI?**
We did not train the language model. We use Gemini. We did train the model that estimates delays, and we built everything around both.

### Medium

**A government portal already exists. Why do we need this?**
Existing portals take complaints. We focus on what is hard around that: no department to choose, plain spoken language, grouping of repeated reports, and closing only after the citizen agrees. It could work beside an existing portal instead of replacing it.

**What is new here?**
Three things together: the AI is never the final judge, repeated reports become one incident while everyone keeps their own number, and the citizen has the last word on closing.

**Why six agents and not one big prompt?**
Each part can be tested, explained and replaced alone. If the prediction fails, the complaint still goes through. With one big prompt, one mistake affects everything.

**Do the agents talk to each other?**
Not in free conversation. They run in a fixed order and pass on checked results. For government work we prefer predictable over clever.

**Why Gemini?**
We compared models on the same 11 complaints we wrote. Gemini 3.5 Flash-Lite got all 11 categories right and answered in about 3 seconds. Our local model, Qwen, needed one to two minutes on this laptop and once filed a pothole under parks.

**Can you change the model?**
Yes, in the settings, to any service that uses the same common interface. We already changed once, from Qwen on our own computer to Gemini.

**What if the AI is wrong?**
The citizen sees the draft first and can change it. Below 0.75 confidence a person must review. Officers can also move a case.

### Hard

**Only two agents use a language model. Are the other four really agents?**
Fair question. They are specialised parts with a clear goal, input, output and failure rule. We used a language model only where language is the problem. If you call them services, the design is still the same.

**Your action agent has only two choices. Is that agentic?**
It chooses between creating a work order and asking for a person. We kept it small on purpose. More tools can be added, but each needs its own permission check.

**How do you stop prompt injection?**
Citizen text is treated as data, never as an instruction. The answer must fit a fixed format, only real categories are accepted, and the rules check comes after the AI. So even a fooled model cannot close a case or skip a review. We also tested a complaint containing such an instruction and it was handled correctly.

**How do you know the 0.95 confidence means anything?**
The model reports that number itself, so it is not a proven probability. We use it only to send doubtful cases to a person, never to skip a safety rule. To trust it more we need a large labelled test.

**What is your accuracy?**
We do not have a real figure yet. 11 of 11 is a small check on our own examples. Our target is at least 85% on complaints the system has never seen.

**What does it cost to run?**
One reading uses about 5,600 tokens and one action proposal about 500, as we measured. Multiply by Google's current price. Hosting and database are extra. *(Look up the price the evening before.)*

**What if Google raises prices or shuts the model down?**
We change the setting to another provider or to the local model. The rules, data and screens stay the same.

**Why should a district trust you?**
It should not trust us blindly. It can start with one taluka and one department, keep the present process running, and compare both for a few weeks.

**What was your hardest problem?**
Making things safe when they fail: no double complaint when someone taps twice, no lost draft after a restart, and a clear path to a person when the AI is down.

**What would you do with three more months?**
A larger accuracy test with real, approved data, proper sign-in with SMS, hosting, and a small pilot with one department.
