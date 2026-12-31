# Connect WhatsApp

The code is ready and tested with a simulated Meta. It needs a Meta account, which only the owner can make. **Admin**, **WhatsApp connection** in the web app shows which settings are still missing.

## 1. Public address

Meta calls the API, so the API needs a public `https://` address: the Cloudflare deployment ([DEPLOYMENT.md](DEPLOYMENT.md), section 6), or a named tunnel for a demo. A temporary tunnel gets a new address at each start, and then you must change it in Meta again.

- Callback URL: `https://<API address>/api/v1/channels/whatsapp/webhook`

## 2. Meta

1. Open developers.facebook.com, **My Apps**, **Create app**, type **Business**, and add **WhatsApp**.
2. **WhatsApp, API setup**: copy the phone number ID. Add the phones that will test the bot; a test number can write only to these.
3. **App settings, Basic**: copy the app secret. Put the address of the `/policies` page in **Privacy policy URL**.
4. For a token that does not expire after a day: **Business settings, System users**, add a system user, give it the app and the WhatsApp account, and make a token with `whatsapp_business_messaging` and `whatsapp_business_management`.

## 3. Settings

Put these in `01_Source_Code/Backend/.env`, or in Cloudflare with `npx wrangler secret put NAME`. Never send them in chat and never commit them.

| Name | Value |
|---|---|
| `WHATSAPP_ACCESS_TOKEN` | The token |
| `WHATSAPP_PHONE_NUMBER_ID` | The phone number ID |
| `WHATSAPP_APP_SECRET` | The app secret |
| `WHATSAPP_VERIFY_TOKEN` | Any long random text that you choose: `openssl rand -hex 24` |
| `WHATSAPP_PROVIDER` | `cloud_api`, last |

Restart the API and the worker.

## 4. Webhook

In **WhatsApp, Configuration**, enter the callback URL and the same verify token, press **Verify and save**, then subscribe to the field `messages`.

## 5. Test

1. Write "Namaste" from a test phone. The bot asks for the problem.
2. Report a made-up problem, confirm it, and find it under **Complaints**.
3. Propose a resolution as an officer. The citizen gets a message.

| Problem | Cause |
|---|---|
| Verification fails | Different verify token, or the API is not reachable |
| Messages arrive, no answer | The token expired, or the phone is not on the test list |
| 401 or 403 in the API log | Wrong app secret. Keep the signature check on |
| No message after 24 hours of silence | Meta then allows only approved templates |
