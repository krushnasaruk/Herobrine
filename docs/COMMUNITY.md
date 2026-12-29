# Citizen App and Area Feed

The Flutter app (`mobile/`), the area feed with votes, and photos taken on the spot. Screens: [design/mobile-app](../design/mobile-app/overview.png).

## 1. What it does

- A citizen creates an account with a phone number and password, then chooses a village, a town or a whole taluka.
- Home shows shared complaints from that area. Top ranks the open ones by votes.
- Report sends a complaint. The citizen chooses each time whether neighbours see it.
- Mine shows the citizen's own current and past complaints with ID, dates and status.
- Officers see the ranking at `/dashboard/community`, and the photo, place and votes on the case page.

## 2. Who sees what

| Data | Neighbours | Reporter | Officer of the department |
|---|---|---|---|
| Type, text with phone numbers and emails masked, photo, village, status, votes | Yes | Yes | Yes |
| Place where the photo was taken | No | Before sending | Yes |
| Complaint ID | No | Yes | Yes |
| Reporter | No | Yes | Masked reference |

A complaint is in the feed only when the citizen shared it, a policy decision exists, and no decision marks it sensitive or identity-hiding. This is checked on every read, so a later marking removes it. Complaints from the website, WhatsApp and phone calls are never shown.

## 3. Photos

- The app opens the camera itself. There is no gallery option. The place is read when the photo is taken.
- The server refuses an app complaint without a photo and place. The five sensitive categories need no photo.
- The server checks type and size, makes a new JPEG and drops all hidden data, including GPS.
- Any neighbour can flag a photo. An officer can hide it. The complaint and its votes stay.
- Photos are stored in PostgreSQL (`complaint_photos`). Move them to object storage when the database grows too large.

## 4. Votes

One vote for each account and complaint; it can be changed or removed. No vote on an own complaint, outside the area, or on a finished complaint. The score is upvotes minus downvotes. Votes change only the ranking, never urgency, status or closure.

## 5. Known limits

| Limit | Effect | Action |
|---|---|---|
| Phone numbers are not proven | One person can make several accounts, or register another person's number | Add an SMS code before public use |
| The phone reports the time and place | A changed phone or app can send a false place or an old picture | Treat the photo as a hint, not as proof |
| A shared photo appears without a check first | A face or number plate can be visible until an officer hides it | Decide on a check before public use |
| Names in the text are not found | A name can be visible | The app asks people to remove names |
| Rate limits count by IP address | Many phones behind one mobile network address can be refused together | Count by account before public use |
| A forgotten password needs `scripts/reset_citizen_password.py` | Existing sign-ins stay valid for up to 7 days | Add a reset with an SMS code |

Not built: comments, push messages, Marathi and Hindi menus, account deletion in the app (app stores require it), website sign-in with these accounts, store release.

## 6. Run the app

See [mobile/README.md](../mobile/README.md).
