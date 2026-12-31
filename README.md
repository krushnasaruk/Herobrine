<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="01_Source_Code/Other_Files/design/logo/logo-white.svg">
  <img src="01_Source_Code/Other_Files/design/logo/logo.svg" alt="TakrarSetu" width="320">
</picture>

### The complaint is closed when the citizen says it is fixed.

Six agents help the people of Nanded district report a problem in Marathi, Hindi or English, get it to the right department, and follow it until it is solved. Built for HackFusion 4.0.

[**Live demo**](https://takrarsetu-web.pranavms09.workers.dev) · [**Judging guide**](02_Documentation/JUDGING_GUIDE.md) · [Public trace of one case](https://takrarsetu-web.pranavms09.workers.dev/track/HF-2026-Q2SH4TNH/trace) · [Architecture and mock APIs](02_Documentation/README.md) · [Showcase](03_Demo/SHOWCASE.md) · [Installation](06_Setup_Instructions/Installation_Guide.md)

</div>

![TakrarSetu home page](03_Demo/Screenshots/web-home.jpg)

> **AI recommends. Fixed rules decide. The citizen confirms.**

A prototype on made-up data, not a government service. The live demo runs on a temporary server.

## Problem and solution

| Today | With TakrarSetu |
|---|---|
| Citizens must know the right department | They describe the problem. The district's rules choose the department and the deadline |
| A case is "closed" while the pothole is still there | Only the citizen's confirmation resolves it. "Not fixed" reopens the same number, one level up |
| Officers get the same broken pipe many times | Reports are grouped into one incident. Every citizen keeps an own number |
| A missed deadline is noticed too late | The case moves up by itself: officer, supervisor, authority head, human help queue |
| Nobody can explain an AI decision | AI steps, confidence, similar cases and the rule are recorded for each case |

## Six agents

Two use a language model. The others use rules, search or a trained model, so their results can be checked.

| Agent | Job | Works with |
|---|---|---|
| 1. Conversational intake | Understands the report, asks for what is missing, prepares a draft | Language model |
| 2. Safety and policy | Department, deadline, sensitivity, human review | Fixed rules |
| 3. Case memory | Similar past cases, with their source | Vector search |
| 4. Duplicate detection | Groups reports by meaning, place, time and type | Vector search and rules |
| 5. Prediction | Warns about late cases and problems that return | XGBoost |
| 6. Real-world action | Creates the work order, or calls a person | Language model, allowed tools only |

## Try it without any API key

After [step 1 of the installation](06_Setup_Instructions/Installation_Guide.md), this runs all seven extensions on a temporary database with mock AI:

```bash
python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py
```

## Tests

| Part | Passed | CI run of 31 December 2026 |
|---|---:|---|
| Backend, with a real PostgreSQL | 701 | [CI/CD](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595503) |
| Website | 36 | [CI/CD](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595503) |
| Phone app | 35 | [App and types](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595500) |

## What is not finished

- **Demo video:** not recorded yet.
- **Langfuse:** the export is built but has no keys. The trace link above is our own public page.
- **Accuracy:** measured only on 160 complaints written by an AI assistant, not on texts from citizens.
- **Speech:** Marathi and Hindi are not checked with real speakers.
- **Channels:** department webhooks are simulated. WhatsApp and phone calls are not open to the public. The app has not been tried on a real phone.
- **Privacy:** names are not removed before text goes to Gemini. Phone numbers and e-mail addresses are.

## Folders

| Folder | Content |
|---|---|
| [01_Source_Code](01_Source_Code) | Website, backend, database files, phone app, scripts |
| [02_Documentation](02_Documentation) | Architecture, mock APIs, judging guide, project documents |
| [03_Demo](03_Demo) | Showcase and screenshots |
| [04_Test_Cases](04_Test_Cases) | Test cases, policy versions, accuracy data and results |
| [05_Presentation](05_Presentation) | Slides |
| [06_Setup_Instructions](06_Setup_Instructions) | Installation, requirements, settings |

## Team

Krushna Saruk (agents, product) · Pranav Suryawanshi (channels, languages, hosting) · Samarth Devgaonkar (safety, privacy, roles, routing) · Shivam Sirsat (case memory, duplicates, prediction, proof of work)
