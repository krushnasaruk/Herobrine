# App texts

For the store page, posters and posts. The page `/app` shows the short version. Say only what the app does today.

| | English | हिन्दी | मराठी |
|---|---|---|---|
| Line | See it. Snap it. Get it fixed. | देखिए। फोटो लीजिए। ठीक करवाइए। | पहा. फोटो काढा. दुरुस्त करून घ्या. |
| Short text | Report a civic problem in Nanded district in one minute. | नांदेड़ जिले की नागरिक समस्या एक मिनट में दर्ज करें। | नांदेड जिल्ह्यातील नागरी समस्या एका मिनिटात नोंदवा. |
| Button | Report a problem | समस्या दर्ज करें | समस्या नोंदवा |

**Long text.** Take a photo on the spot, say what is wrong, and send it. TakrarSetu finds the right department and the deadline. You follow each step, support problems of your village, and you say at the end whether the repair is real. Without a signal the report waits on your phone.

**Must be on every poster and page:** "Hackathon prototype. Not a government service. In danger, call 112."

**Do not say:** official, guaranteed repair, anonymous, available in the Play Store.

## Publish a test version

1. Set the repository variable `API_BASE_URL` to the public API address. GitHub then builds a release APK for it: **Actions**, **App and types**, the last run, `takrarsetu-apk`.
2. Attach the APK to a GitHub release, or put it on another `https://` address.
3. Set the repository variable `APP_DOWNLOAD_URL` to that address and deploy the website again. The page `/app` then shows the download button.

The APK is signed with a debug key. The Play Store needs your own signing key and a developer account.
