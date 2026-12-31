# Design tokens

Editorial data dashboard: a white canvas on light grey, big numbers, hairlines, one blue. Tokens are in `01_Source_Code/Frontend/src/app/globals.css`. Use the token, never a hex value in a page.

| Token | Value | Use |
|---|---|---|
| `page`, `canvas`, `surface` | `#f0f1f3`, `#ffffff`, `#f7f8fa` | Page, canvas and panels, quiet fills |
| `ink` | `#17191d` | Text, active pill, dark blocks |
| `iron` | `#686e78` | Secondary text. `#737983` (`muted`) is below 4.5:1, so it is not for text |
| `brand-100` | `#e5e7eb` | Hairlines and panel borders |
| `line` | `#8c929c` | Field borders, 3:1 |
| `brand`, `brand-pale` | `#2457c5`, `#eaf0ff` | Main action, link, active data; selection |
| `ok`, `warn`, `danger` | `#1f7a4d`, `#8f5a00`, `#b42318` | Resolved, pending, critical or overdue. Always with a word |
| `radius-control`, `-panel`, `-canvas` | 8, 12, 24px | Buttons and fields, panels, canvas |

- Type: Inter, with Noto Sans Devanagari. Page title 44px (32 on phones), figures 56px, section 20px, panel 17px, text 14 to 16px.
- Spacing: steps of 4px.
- Shadows only on the canvas and pop-ups. No gradients. Photos keep their natural colours.
- Charts (`charts.tsx`): blue for the main value, grey for the rest. Line charts have a tooltip, arrow keys and a table.
- Shared parts are in `01_Source_Code/Frontend/src/components/`: `AppShell` (signed-in frame, navigation, search, alerts, account), `PublicFrame` (no sign-in), `ui`, `charts`, `Progress`, `StatusBadge`.
- App (`01_Source_Code/Other_Files/mobile/lib/style.dart`): same colours and 12px corners, font Instrument Sans, photos on top of a page. A dark fade is allowed only behind words on a photo. Without a photo: an ink block, never a stock picture.
- Citizens see no AI trace links. Staff open the trace from the case.
