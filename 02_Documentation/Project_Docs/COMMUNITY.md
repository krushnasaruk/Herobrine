# Citizen and Staff App

The citizen pages of the website (`/track`) and the Flutter app (`01_Source_Code/Other_Files/mobile/`): the area feed with votes, photos taken on the spot, and the work of officers. App screens: [01_Source_Code/Other_Files/design/mobile-app-v2](../../01_Source_Code/Other_Files/design/mobile-app-v2/overview.png).

## 1. What it does

- The first page asks: citizen or officer? The language can be changed there.
- A citizen creates an account with a username, a mobile number and a password. The app finds the village from the phone's position; the citizen confirms it or chooses another one. The phone looks up the place name (Google's service on most Android phones). Our server gets only the names.
- Home shows the most supported problem, three numbers, confirmed fixes, the week in one sentence and what still waits. Top ranks the open ones by votes.
- Report sends a complaint. The citizen chooses each time whether neighbours see it.
- Mine shows the citizen's own current and past complaints with ID, dates and status.
- Complaints made by phone call from the account's number are listed there too. Until a fix is proposed, the citizen can attach a photo and post the complaint to neighbours, in the area of the account.
- Neighbours can answer "Is it really fixed?" while a fix is proposed or resolved. Only answers about the latest fix count. They never change the complaint.
- A fix or the week can be shared as a picture without photo, text, ID or place.
- Accounts: a username and password in the app; an email address and password, or Google, on the website. Website accounts with a password also work in the app, but have no mobile number ([FIREBASE_SIGN_IN.md](FIREBASE_SIGN_IN.md)).
- The website has the citizen functions in Marathi, Hindi and English, plus a dashboard with figures at `/track`. Neighbours' answers, area numbers and sharing are in the app only.
- Officers see the ranking at `/dashboard/community`, and the photo, place and votes on the case page.

## 2. Who sees what

| Data | Neighbours | Reporter | Officer of the department |
|---|---|---|---|
| Type, text with phone numbers and emails masked, photo, village, status, votes | Yes | Yes | Yes |
| Place where the photo was taken | No | Yes | Yes |
| Complaint ID | No | Yes | Yes |
| Reporter | No | Yes | Masked reference |

A complaint is in the feed only when the citizen shared it, a policy decision exists, and no decision marks it sensitive or identity-hiding. This is checked on every read, so a later marking removes it. Phone calls start private. Complaints from WhatsApp, Telegram and code sign-ins are never shown.

## 3. Photos

- The app opens the camera itself. There is no gallery option. The place is read when the photo is taken.
- The website opens the camera on a phone and a file window on a computer. It reads the place when the photo is added, so stand at the problem. It refuses a file older than one day.
- The server refuses an account complaint without a photo and a place within 200 m. A computer often cannot find that place; the page then says to use a phone. The five sensitive categories need no photo.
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

1. Staff sign in with the accounts of the website ([STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md)). They see the open cases of their department, the earliest deadline first.
2. "Work is finished" opens the camera. The shutter works only within 100 m of the citizen's photo, with a location exact to 50 m. The server checks both again (`POST /staff/complaints/{id}/completion`).
3. The photo, its place and the note become evidence and a review. A different supervisor approves or sends it back. Then the citizen confirms. Submitting never closes a case.
4. A complaint without a photo place cannot be compared. The supervisor is told so.
5. Neighbours see the photo of the fix only if the supervisor marks it as free of faces, number plates and documents. For a routine case accepted automatically, the vision model must be sure of the same; otherwise the photo stays private. A new fix replaces the old photo.
6. A routine case that passes every automatic check goes to the citizen without waiting for a supervisor.

The website still accepts evidence files without a place.

An officer needs a posting for the area (`user_assignments`). It comes with the account.

**Demo data:** `01_Source_Code/Other_Files/scripts/seed_app_demo.py` adds seven made-up complaints in Bhokar Town. It refuses every database that is not on the same computer.

## 7. Known limits

| Limit | Effect | Action |
|---|---|---|
| Mobile numbers are not verified (the owner's decision for the demo) | Whoever enters another person's number sees that person's phone-call complaints, sensitive ones too, and can share the ordinary ones, answer the officer or confirm a fix | Verify the number before public use |
| Email addresses are not proven | One person can make several accounts | Send a code before public use |
| Calls to the Sarvam agent carry the caller's number only when its tools send it ([DEPLOYMENT.md](DEPLOYMENT.md), section 5) | Other calls, and all calls before that, do not appear in the app | Set the two headers |
| The guided chat on the website can send without a photo | The page moves accounts to the form, but the chat API itself does not check this | Check it in the API before public use |
| The phone reports the time and place | A changed phone or app can send a false place or an old picture, for completed work too | Treat the photo as a hint, not as proof |
| Villages outside the stored list are not found | The app proposes the taluka, or the list | Load the full village list |
| A shared photo appears without a check first | A face or number plate can be visible until an officer hides it | Decide on a check before public use |
| Names in the text are not found | A name can be visible | The app asks people to remove names |
| Rate limits count by IP address | Many phones behind one mobile network address can be refused together | Count by account before public use |

Not built: comments, push messages, account deletion (app stores require it), email or Google sign-in in the app, store release. The Marathi and Hindi texts were not checked by a native speaker.

## 8. Run the app

See [01_Source_Code/Other_Files/mobile/README.md](../../01_Source_Code/Other_Files/mobile/README.md).
