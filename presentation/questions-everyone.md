# Questions for everyone

Any of us can get these. Learn the idea of each answer, not the exact words. Your own file has the questions for your part.

## 1. Very simple questions

**Explain it to my grandmother.**
"If the street light is broken, you tell your phone in Marathi. It finds the right office. When they say it is repaired, it asks you if that is true."

**Is this an app I can download?**
Not yet. You can use the website or Telegram.

**Is it real or just a design?**
It really works. You just saw it running with a real database and a real AI model. The data is made up.

**Why Nanded?**
The task is about Nanded district, and the official data has its 16 talukas.

**Can it repair my road?**
No. It gets the right people to know about it, and it does not let them forget.

**Will it replace government officers?**
No. It takes away the sorting. People still inspect, repair and decide.

**What if I send "hello" or a joke?**
It asks what the problem is. Nothing is saved until you confirm a complaint.

**What if I complain about my neighbour, my exam or my girlfriend?**
If it fits none of the public categories, it asks again or leaves it to a person. It does not invent a category.

**Can I complain about a politician or an officer?**
You can write it. A person looks at it. The system makes no judgement about anyone.

**Is it like ChatGPT?**
ChatGPT talks. This follows a complaint from the first message to the repair, with rules and a record.

**What is a backend?**
The part you do not see. It stores data, checks rules and answers the website.

**What is an API?**
A fixed way for two programs to talk to each other.

**What is a database?**
A well-organised store for all complaints.

**What does "SLA" mean?**
The number of days a department has to solve a complaint.

**Who made the logo, the design, the name?**
*(Agree on this answer in the team.)*

**How long did it take?**
*(Agree on one honest answer.)*

**Did you use AI to write the code?**
*(Read the event rules first. If you used it, say so.)* "Yes, we used AI coding tools. We decided what to build, tested it, and can explain how it works." **Never deny it: the repository shows it.**

**Who did what?**
Each person names two things from their own work. Krushna: the rebuild and the connection of the agents. Pranav: the portal, phone and app. Samarth: roles, hierarchy and access. Shivam: the evidence review and the extensions.

## 2. Problem and value

**How did you find out this is a real problem?**
From the official problem statement, and from what we see around us. We have not done a formal survey. We would talk to one department and some citizens before a pilot.

**What changes for a citizen?**
No department to choose, own language, a number to follow, and the last word on whether it is fixed.

**What changes for an officer?**
Less sorting, repeated reports in one place, and early warning before a deadline.

**What changes for the district?**
It sees which departments are overloaded and which problems return.

**How would you measure success?**
Correct category, days until solved, share of complaints opened again, and share of late cases. Compare before and after a pilot.

**Who pays for it?**
The district or the state, as a public service. The first pilot should be small. We have not made a full cost plan.

**What is the business model?**
Set-up and support for districts and city councils, never selling citizens' data. That is an idea, not a tested plan.

**Who are your competitors?**
National and state complaint portals, and city apps. We would rather connect to them. Our focus is language, grouping, safe AI and the citizen's confirmation.

**Why would officers use it? It shows their delays.**
It also saves them sorting work and shows when a department has too much to do. Support from the district leadership is needed.

**Can it work in another district?**
Categories and departments come from sheets, so those can be replaced. Places and a few settings must be set up as well. We have tried only Nanded.

## 3. Technical, for anyone

**Draw your system in one line.**
Website or Telegram, then our server, then rules and agents, then one database, then the officer's dashboard.

**Why PostgreSQL?**
Complaints, history and search by meaning stay in one reliable place.

**Why a separate background worker?**
The citizen should not wait for duplicate search and prediction. If something fails, the worker tries again.

**What happens if the AI is down?**
The citizen chooses the category by hand. We tested a wrong key and a lost connection. Nothing is lost.

**What happens if the database is down?**
No complaint can be saved, and the system says so. On the website the text can be kept on the phone and sent again later.

**What happens if the worker is down?**
Complaints are still saved. The remaining steps run when it is back.

**How do you test?**
394 unit tests and 105 tests with a real test database, plus full runs through the browser, the website and a stand-in for Telegram.

**What is your weakest point?**
We have no accuracy measurement on a large, new set of complaints. After that, sensitive text going to an outside AI.

**What does not work yet?**
Hosting, real department connections, WhatsApp and phone lines without accounts, sign-in for new web users, and the public trace link.

**Is the code open?**
*(Check whether the repository is public before you answer.)*

## 4. Tough and unfriendly questions

**This is just a Gemini wrapper.**
Take Gemini out and you still have rules, routing, duplicate search, predictions, work orders and the citizen's confirmation. We replaced Qwen with Gemini by changing settings. That shows the AI is one part.

**There are a hundred complaint systems. Why will this one work?**
Technology alone will not make it work. What we change is that nobody can quietly close a normal case, because the citizen is asked. It still needs a department that takes part.

**You use fake data. So this proves nothing.**
It proves that the process works from start to end, not that it is accurate in real life. For that we need approved real data and a pilot.

**What if citizens always say "not fixed"?**
The case goes up to a supervisor, who looks at the evidence. We would watch for misuse in a pilot.

**What if the citizen never answers?**
They get reminders. The case is not closed just because they are silent. A final rule for this has to come from the district.

**Someone dies because an exposed wire was sorted wrongly. Who is responsible?**
The responsible department, not a computer. So exposed wires are always seen by a person and have a one-day limit. And for danger to life people should call the emergency number, not use a form.

**Your AI could be biased against Marathi or poor spelling.**
Possible. We tested all three languages, but only a few examples. A fair test needs many examples for each language.

**Why should we give you the prize?**
Because we built the difficult part, not only the chat: what happens after the complaint, and what the AI must not do. And we can show it running.

**You seem to say "not yet" often.**
Yes. For a system about trust, we prefer to tell you exactly what works.

## 5. If you get stuck

- "Good question. The short answer is ..."
- "Can I check that I understood you? Do you mean ... or ...?"
- "I don't have that number. I would measure it like this ..."
- "That is a real limit today. Our next step is ..."
- "Samarth worked on that part and can explain it better."

## 6. Practice plan

1. Everyone reads their script aloud three times with a timer.
2. One person plays the judge and asks 10 questions: 4 simple, 4 medium, 2 unfriendly.
3. Everyone answers 5 questions from **another** person's file. Judges often ask the "wrong" person.
4. Do the whole demo once with the internet switched off, to practise the backup.
