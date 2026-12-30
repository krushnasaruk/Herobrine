# Samarth: safety rules, privacy, roles, routing

**Your job:** make the judges feel that this system is safe to use for serious complaints.

## Your script (1:30)

*Slide: "AI recommends, rules decide" with the path of one complaint.*

> Thank you, Pranav. You saw the AI suggest things. Now, who decides?
>
> **Not the AI. Every complaint goes through fixed rules before anything happens. The rules come from the official category sheet, not from our code and not from the AI.**
>
> The sheet says which department is responsible, how many days it has, and whether the case is sensitive. A pothole goes to Public Works with five days. A harassment complaint goes to the Women Support Cell with one day.
>
> **For sensitive cases three things are locked. A person must review it. The name is hidden in staff views. And it can never be closed automatically. This is checked in our code and again in the database.**
>
> The AI can never reject a complaint. If it is less than 75% sure, a person looks at it. If the rules cannot be loaded, nothing is automated.
>
> **Access is limited too. An officer sees only the cases of their own department, and the server checks this, not just the screen.**
>
> **Every decision is written to a log that cannot be changed or deleted by the application: which model, how sure it was, when, and why.**
>
> And when a rule changes, an admin loads the new sheets while the system runs. Open cases are checked again, and a faulty file is refused completely.
>
> Shivam will show how the system learns from past cases.

## Know these well

**Five sensitive types:** exposed wire, women's safety, child protection, public threat, confidential medical access.

**Six roles:** citizen, local officer, local supervisor, authority head, collector, system admin. The demo sign-in shows four of them.

**If a deadline is missed or a citizen says "not fixed":** the case goes up one level. First the department supervisor, then the head of the authority, then it is marked for urgent human attention. Repeated checks do not raise it twice. **Tested, but our live database has no people assigned to the higher levels yet, so do not show this step live.**

**What Gemini receives:** the complaint text, without phone numbers, ID numbers and emails. **Names and the story are still sent, also for sensitive complaints.** Do not hide this if asked.

**Changing rules live:** the organisers supplied policy versions V2, V3 and V4 with 40, 50 and 60 complaint types. The new version is applied completely or not at all.

## Questions for you

### Basic

**Is my data safe?**
Only you and the responsible staff can open your complaint, and sensitive names are hidden. It is a prototype, so we use made-up data only.

**Can other people see my complaint?**
Not your private one. In the app you may share a normal complaint with your area, without your name, number or exact place. Sensitive ones are never shown.

**Can the AI delete or reject my complaint?**
No. Rejection by the AI is blocked in the rules and in the database.

**Who decides which department gets it?**
The official sheet. The AI suggests the type of problem, and the sheet says which department is responsible.

**What if it goes to the wrong department?**
A supervisor can move it. The history stays.

**Can I complain without giving my name?**
For sensitive types the name is hidden from staff. It is not complete anonymity, because authorised people can trace a case when the law requires it.

**What is an audit log?**
A diary of the system. Each important step is written down and cannot be changed later.

### Medium

**How do you know a complaint is sensitive?**
The AI suggests the type and the sheet says if that type is sensitive. Once marked sensitive, a later decision cannot remove the mark.

**What if the AI puts a harassment case in the wrong type?**
That is the most serious risk. The AI can also flag a message as sensitive, and low confidence goes to a person. The citizen confirms the draft too. It can still be missed, so we want a separate word check on our own server.

**How do officers sign in?**
The demo has a simple test sign-in. In production it is switched off and refuses to start with it. A real office would connect its own staff sign-in.

**How are passwords stored?**
App passwords are stored as a slow one-way hash, never as text. Five wrong tries lock the account for a while.

**Why should rules decide and not the AI? AI is smarter.**
Rules give the same answer every time and can be explained to a citizen or a court. AI can give two answers to the same question.

**What if a citizen lies?**
We do not judge that. An officer investigates. The system never accuses anyone or decides about guilt.

**What happens if an officer closes cases without doing the work?**
The citizen is asked. If they say no, the case opens again and goes up a level.

### Hard

**You send women's safety complaints to Google?**
Today, yes, without phone numbers and emails, but with the story. That is why we use only made-up complaints. We see two ways: a check on our own server that sends such cases directly to a person, or the local model, which we also ran. We would decide this with the district before any real use.

**Does Google train on this data?**
That depends on the plan. Free use may allow it, paid use has different terms. For real complaints we would use only a plan that rules it out in writing, or the local model.

**Do you comply with India's data protection law?**
We do not claim that yet. We have access control, hidden names and logs. Still missing are a privacy notice, consent text, and rules for how long data is kept. A legal review is needed.

**Is the data encrypted?**
The connection to the database is encrypted. The complaint text itself is not separately encrypted by our application. That is a known gap.

**What if a hacker gets an officer's account?**
They could see that department's cases, but not others, and every action is in the log. Two-step sign-in should be added for staff.

**Can your own database admin change the log?**
The database refuses to change, delete or empty the log. Someone with full control of the database could remove that protection. In production the application must not have that right, and a copy should be kept elsewhere.

**Did somebody outside test your security?**
No. We did our own review and have automatic tests for access and privacy. An outside test is needed before launch.

**What happens if the rules change while a case is open?**
The case is checked again under the new rules. The original date, number and earlier decisions stay. The new deadline counts from the original date.

**What if the new rules file is faulty?**
It is refused as a whole, with the row and the reason, and the old rules stay active. We tested the four faulty files supplied by the organisers.

**Two departments are needed for one problem. What then?**
A case can have several tasks, and one can wait for another. If two departments keep passing a task back and forth, it stops and a supervisor decides.

**How do you show the judges what the AI did?**
On the "AI steps" page in our dashboard. A public link through an outside tool is prepared but not switched on. *(Update this if we switch it on.)*
