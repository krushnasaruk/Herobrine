# Shivam: past cases, duplicates, late-case warnings, proof of work

**Your job:** show that the system helps the officer to work better, not only the citizen to complain.

## Your script (1:30)

*Slide: three boxes. "Seen before?", "Same problem?", "Will it be late?"*

> Thank you, Samarth. When a complaint reaches an officer, three questions matter.
>
> **First: have we seen this before? The system searches past cases by meaning, not by exact words.** "Street light not working" and "the road is dark at night" can match, even in different languages. The officer sees how similar cases were handled. It is help, not an order.
>
> **Second: is it the same problem? Ten people report one broken street light. We compare meaning, place, time and type. If they match, they become one incident with one work order. But every citizen keeps their own number and their own updates.**
>
> Place is important here. The same problem in two different villages is never joined automatically.
>
> **Third: will it be late? A trained model looks at the type, the department and the workload, and warns before the deadline, not after it.** I want to be open: it is trained on made-up data, so today it shows the method. It must be trained again on real cases.
>
> **And when an officer says "done", we can ask for proof. The system warns if a photo was used before, cut out of another one, or taken somewhere else. A person makes the decision.**
>
> So the officer starts with answers instead of a pile of papers. Krushna will close.

## Know these well

**How the duplicate score is made**

| Signal | Weight |
|---|---|
| Meaning of the text | 45% |
| Place | 30% |
| Time | 15% |
| Type of complaint | 10% |

- 0.80 and above: likely the same. 0.60 to 0.80: related, a person can look.
- Joining automatically needs a strong match of the text as well (0.84).
- No clear place means no automatic joining.

**The delay model**

| | Our model | Simple guess (median) |
|---|---|---|
| Average error | 2.5 days | 2.7 days |
| Telling late from on time (0.5 is a coin toss, 1.0 is perfect) | 0.73 | 0.64 |

It learned from 595 made-up cases, was tuned on 198 and tested on 199 later ones. A simpler model did about as well. The gain is small, so never oversell it.

**Words to explain simply**

- **Embedding:** a text turned into a list of numbers, so texts with similar meaning are close together. Ours has 384 numbers.
- **pgvector:** the add-on that lets our PostgreSQL database search those numbers.
- **RAG:** looking up relevant past cases first, and using them as support.
- **XGBoost:** many small decision trees that correct each other.

## Questions for you

### Basic

**What is a duplicate complaint?**
Two people reporting the same problem in the same place.

**Do you delete duplicates?**
No, never. They are linked. Everyone keeps their number and gets updates.

**What does the officer see?**
The complaint, a summary, the deadline, similar past cases, possible duplicates and the risk of being late.

**What does "risk of being late" mean?**
An estimate of whether the case will pass its deadline, so the officer can start with the urgent ones.

**Where does the past data come from?**
The organisers gave 800 made-up complaints. We added more made-up ones for search and training.

**Is that real data?**
No. None of it is real.

### Medium

**How can it match Marathi with English?**
The search model was trained on many languages, so the same meaning in two languages gives similar numbers.

**Why not simply search for keywords?**
"Road is broken" and "big pothole" share no word but mean nearly the same. Keywords would miss it.

**What if two different potholes are in one village?**
If the place is described differently, for example another street, they stay apart. If both only say the village name, it is unclear, and a person should check. It is a real weakness.

**What if it joins the wrong complaints?**
Staff see why they were linked. The original complaints stay complete, so nothing is lost.

**Why do you need prediction when there is a deadline?**
A deadline tells you when it is too late. A prediction tells you early enough to act.

**Can the prediction change what happens to a case?**
It only warns and helps to sort. It cannot close, reject or move a case.

**How do you check that work was really done?**
Depending on the rules, the officer adds before and after photos or a work note, and a supervisor can review it. Then the citizen confirms.

**Can you find problems that keep coming back?**
Yes. If a fixed problem returns at the same place, the system suggests an inspection. Ten reports of one problem count as one event, not ten.

### Hard

**2.5 days against 2.7 is almost nothing. Why use machine learning?**
You are right, the gain is small. The data is made up, so there is little to learn from. The value today is the complete path: training, testing on later cases, version control and a fallback. With real data we would compare again, and if a simple rule is as good, we would use the rule.

**A simpler model was about as good. Why XGBoost?**
It had the best combined score on the validation set, which we chose before looking at the test set. On the test set the simple linear model was about equal. With real data the choice stays open.

**How did you avoid leaking the answer into training?**
We split by time: train on older cases, test on later ones. We use only facts that are known when the complaint arrives.

**Why these weights: 45, 30, 15, 10?**
We chose them by judgement: meaning first, then place. They are settings, not learned values. With enough confirmed pairs we could learn them.

**How accurate is the duplicate detection?**
We have no proven number. It joined the same street light from Telegram and the website in our full test. A labelled set of real pairs is needed.

**What model do you use for search?**
A small multilingual model called e5. It runs on our own machine, so this step sends nothing outside.

**The model gives high similarity for everything. How do you handle that?**
That is true for e5. We rescale its scores, and never use the text score alone. Place and type must fit too.

**What if bad data gets into the history?**
Past text is treated as data, instructions in it are removed, and sensitive cases show no text. The officer sees it only as support.

**Can photo checking catch a fake photo?**
It catches the same photo used again, also from another case, a cut-out of it, a wrong time, and a place far away. The AI also says if two photos seem to show different places. Missing details are a question, not an accusation. It cannot prove that a new photo is honest. That is why the citizen confirms.

**What if the prediction model is broken or missing?**
The page says there is no estimate. It never invents a number. The model file is also checked for changes before it is loaded.

**Will the model be unfair to some villages?**
It could be. If one area was always served slowly, the model learns that. It is only a warning, so it should bring help sooner. We would still compare results by area before real use.
