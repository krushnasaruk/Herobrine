# Composition brief

- **Output:** `composition/`, rendered to `brag.mp4`, 1920x1080, 30 fps, 60 s. Storyboard: [brag-plan.md](brag-plan.md).
- **Look:** `02_Documentation/Project_Docs/DESIGN-TOKENS.md`. Page `#f0f1f3`, ink `#17191d`, blue `#2457c5`, pale blue `#eaf0ff`, green `#1f7a4d`, red `#b42318`. Inter, Noto Sans Devanagari, IBM Plex Mono for code names.
- **Structure:** one file per scene in `composition/compositions/`. `guide.html` holds the dot and the 1 to 7 bar above all scenes. Cameras are shared in `index.html` (`FX.CAMS`), so the dot stays on the interface while the camera moves.

## Source of every claim

| On screen | Source |
|---|---|
| 40 and 50 types, 28 departments | `04_Test_Cases/Sample_Test_Data/policy_updates/README.txt` |
| Potholes 4 days to 2 days, "Is access blocked?" | `V2` and `V3` category files, `V3/fields.csv` |
| `parse_policy_bundle()`, 24,000 cases | `app/policy/runtime.py`, `test_supplied_policy_cases.py` |
| Order ignored, `untrusted_instruction_ignored` | `app/core/untrusted_report.py`, `app/services/complaint_service.py` |
| `_would_loop()`, `MAX_TRANSFERS = 5` | `app/services/work_order_workflow.py` |
| 100 m, "You are too far away" | `Other_Files/mobile/lib/language.dart` and the app design screen |
| `is_crop_of_other()`, `is_near_copy()` | `app/services/evidence_assessment.py` |
| Saved, sent once | `Frontend/src/lib/offlineDrafts.ts`, `test_extension_05_retry_and_silence` |
| `post_resolution_recurrence`, 3 days | `app/services/hotspots.py` |
| 24 hours, 12 hours, human help queue | `02_Documentation/Project_Docs/EXTENSIONS_GUIDE.md`, section 7 |
| 6 agents, 701 tests, public trace | `02_Documentation/JUDGING_GUIDE.md` |
| 5 sensitive topics | `02_Documentation/README.md`, "Safety and privacy" |

## Render again

In `composition/`: `npx hyperframes check`, then `npx hyperframes render --quality delivery --output ../brag.mp4`.
