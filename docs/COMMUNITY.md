# Citizen and Staff App

The Flutter app (`mobile/`): the area feed with votes, photos taken on the spot, and the work of officers. Screens: [design/mobile-app-v2](../design/mobile-app-v2/overview.png).

## 1. What it does

- The first page asks: citizen or officer? The language can be changed there.
- A citizen creates an account with a phone number and password. The app finds the village from the phone's position; the citizen confirms it or chooses another one. The phone looks up the place name (Google's service on most Android phones). Our server gets only the names.
- Home shows the most supported problem, three numbers, confirmed fixes, the week in one sentence and what still waits. Top ranks the open ones by votes.
- Report sends a complaint. The citizen chooses each time whether neighbours see it.
- Mine shows the citizen's own current and past complaints with ID, dates and status.
- Neighbours can answer "Is it really fixed?" while a fix is proposed or resolved. Only answers about the latest fix count. They never change the complaint.
- A fix or the week can be shared as a picture without photo, text, ID or place.
- Officers see the ranking at `/dashboard/community`, and the photo, place and votes on the case page.

## 2. Who sees what

| Data | Neighbours | Reporter | Officer of the department |
|---|---|---|---|
| Type, text with phone numbers and emails masked, photo, village, status, votes | Yes | Yes | Yes |
| Place where the photo was taken | No | Yes | Yes |
| Complaint ID | No | Yes | Yes |
| Reporter | No | Yes | Masked reference |

A complaint is in the feed only when the citizen shared it, a policy decision exists, and no decision marks it sensitive or identity-hiding. This is checked on every read, so a later marking removes it. Complaints from the website, WhatsApp and phone calls are never shown.

## 3. Photos

- The app opens the camera itself. There is no gallery option. The place is read when the photo is taken.
- The server refuses an app complaint without a photo and place. The five sensitive categories need no photo.
- The server checks type and size, makes a new JPEG and drops all hidden data, including GPS.
- The server draws a geotag on every photo it sends. Officers and the reporter see place, coordinates, accuracy and time. Neighbours see the village and the date. The stored photo stays clean. Thumbnails have no tag.
- Any neighbour can flag a photo. An officer can hide it. The complaint and its votes stay.
- Photos are stored in PostgreSQL (`complaint_photos`). Move them to object storage when the database grows too large.

## 4. Votes

One vote for each account and complaint; it can be changed or removed. No vote on an own complaint, outside the area, or on a finished complaint. The score is upvotes minus downvotes. Votes change only the ranking, never urgency, status or closure.

## 5. Numbers on Home

| Number | Meaning |
|---|---|
| Fixed this month | The reporter confirmed the latest fix this month, India time |
| Usual time to fix | Middle value from report to confirmation over 90 days; needs three fixes |
| Still waiting | Shared complaints that are not resolved or closed |

Private and sensitive complaints are never counted.

## 6. Officers and supervisors

1. Staff sign in with the accounts of the website. They see the open cases of their department, the earliest deadline first.
2. "Work is finished" opens the camera. The shutter works only within 100 m of the citizen's photo, with a location exact to 50 m. The server checks both again (`POST /staff/complaints/{id}/completion`).
3. The photo, its place and the note become evidence and a review. A different supervisor approves or sends it back. Then the citizen confirms. Submitting never closes a case.
4. A complaint without a photo place cannot be compared. The supervisor is told so.

The website still accepts evidence files without a place.

An officer needs a posting for the area (`user_assignments`). `scripts/seed_demo_staff.py` gives one to `officer_roads`, `officer_water`, `supervisor_roads` and `supervisor_water`.

**Demo data:** `scripts/seed_app_demo.py` adds seven made-up complaints in Bhokar Town. It refuses every database that is not on the same computer.

## 7. Known limits

| Limit | Effect | Action |
|---|---|---|
| Phone numbers are not proven | One person can make several accounts, or register another person's number | Add an SMS code before public use |
| The phone reports the time and place | A changed phone or app can send a false place or an old picture, for completed work too | Treat the photo as a hint, not as proof |
| Staff passwords are for demos only | Production switches this sign-in off | Add SSO before public use |
| Villages outside the stored list are not found | The app proposes the taluka, or the list | Load the full village list |
| A shared photo appears without a check first | A face or number plate can be visible until an officer hides it | Decide on a check before public use |
| Names in the text are not found | A name can be visible | The app asks people to remove names |
| Rate limits count by IP address | Many phones behind one mobile network address can be refused together | Count by account before public use |
| A forgotten password needs `scripts/reset_citizen_password.py` | Existing sign-ins stay valid for up to 7 days | Add a reset with an SMS code |

Not built: comments, push messages, account deletion in the app (app stores require it), website sign-in with these accounts, store release.

## 8. Run the app

See [mobile/README.md](../mobile/README.md).
