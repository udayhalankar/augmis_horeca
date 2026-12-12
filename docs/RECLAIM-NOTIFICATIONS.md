# RECLAIM notifications

RECLAIM tells people about:

| Event | Who is told | Email | WhatsApp |
|---|---|---|---|
| A request goes live | Every approved provider who may respond (service, city, subscription when a fee applies). When a request widens to the next nearest city, providers there are told too | Yes | Yes, if opted in |
| A provider responds | The requester | Yes | Yes, if opted in |
| The requester chooses a provider | The chosen provider | Yes | Yes, if opted in |
| The requester chooses someone else | The other providers who responded | Yes | No |

Messages never carry contact details; they link back to RECLAIM. Each person chooses email and WhatsApp on their Account page; WhatsApp needs an explicit opt-in (at registration or on the Account page).

Messages are written to an outbox with the event and sent by a background job every 20 seconds. A failed message is tried 5 times, then marked failed with the reason (table `reclaim_notifications`).

## Email

Uses the server's mail settings (`MAIL_ENABLED`, `MAIL_HOST`, `MAIL_FROM_EMAIL` …). The sender's domain must be verified with the mail provider, or Gmail and others will reject or spam the messages.

## WhatsApp (Meta WhatsApp Cloud API)

There is no free official way to send automatic WhatsApp messages. Meta charges per delivered message (utility messages in India are roughly ₹0.12–₹0.15 each; check Meta's rate card). Unofficial "free" tools automate a personal WhatsApp account, break WhatsApp's terms and get numbers banned; RECLAIM does not use them.

Setup:
1. Create a Meta Business account and a WhatsApp Business app at developers.facebook.com; complete business verification.
2. Add a phone number that is not used on the WhatsApp app.
3. Create a permanent (system user) access token with `whatsapp_business_messaging`.
4. In WhatsApp Manager, create these three templates: category **Utility**, language **English (en)**, parameter format **Named**. Meta must approve them.
5. Put the values in `.env` and restart the API:
   ```
   WHATSAPP_ACCESS_TOKEN=...
   WHATSAPP_PHONE_NUMBER_ID=...
   WHATSAPP_API_VERSION=v27.0
   WHATSAPP_TEMPLATE_LANGUAGE=en
   ```

Template texts (Meta may ask for small wording changes before approving; keep the parameter names):

**reclaim_new_request**
> New RECLAIM request: {{service}} in {{city}}, date {{date}}, budget {{budget}}. Accept it as posted or offer your terms: {{link}}

**reclaim_response**
> {{provider}} {{offer}} for your RECLAIM request "{{request}}". Compare the responses and choose: {{link}}

**reclaim_chosen**
> You were chosen for the RECLAIM request "{{request}}" at {{price}}. See the details: {{link}}
