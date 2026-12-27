# Connecting the agent to HubSpot

Once connected, the agent checks HubSpot for new tickets every 10 minutes. Each new ticket
goes through the same steps as the demo (customer lookup, help-article search, triage,
risk policy, approval) and gets an **internal note** on the ticket with what the agent
found, what it decided, and a draft reply. The agent never replies to the customer: a
person reads the draft in HubSpot and sends it.

Everything below happens in your own accounts. Nothing here needs a code change.

> **Before you start:** the public demo's console shows every request it holds, including
> the subject, sender and text of synced tickets. Use test tickets only in this HubSpot
> account while the console is public.

## 1. Create a free HubSpot account

Sign up for HubSpot's free Service Hub tools (free for up to 2 users). Note your **account
ID** (shown in the account menu, top right): the agent uses it to link back to tickets.

## 2. Create a service key

1. In HubSpot, open **Development**, then **Keys** > **Service keys**.
2. Click **Create service key** and name it, for example `support-operations-agent`.
3. Click **Add new scope** and tick:
   - tickets: read and write (`crm.objects.tickets.read`, `crm.objects.tickets.write`)
   - contacts: read (`crm.objects.contacts.read`)
4. Click **Create** and copy the key (it starts with `pat-`). Keep it private: anyone with it
   can read and change your tickets.

If your account has no **Service keys** page, stop here and say so: the fallback depends
on what your account offers.

If a note later fails with a "missing scope" message, the request's audit log in the
console shows HubSpot's exact message. Add that scope to the key and run the sync again.

## 3. Make a sync token

Make a long random string (for example 32 characters from a password generator). It
stops anyone else from triggering a sync on the public app.

## 4. Add the settings in Render

In the Render dashboard, open the service, then **Environment**, and add:

| Key | Value |
| --- | --- |
| `HELPDESK` | `hubspot` |
| `HUBSPOT_TOKEN` | the service key from step 2 |
| `HUBSPOT_PORTAL_ID` | your account ID from step 1 |
| `HELPDESK_SYNC_TOKEN` | the token from step 3 |

Save. Render restarts the app. The console's queue now says "Connected to HubSpot".

## 5. Turn on the 10-minute schedule

In GitHub, open the repository's **Settings** > **Secrets and variables** > **Actions** and
add two repository secrets:

| Name | Value |
| --- | --- |
| `HELPDESK_SYNC_URL` | the app's address, for example `https://support-operations-agent.onrender.com` |
| `HELPDESK_SYNC_TOKEN` | the same token as in step 3 |

The **Helpdesk sync** workflow then runs every 10 minutes. You can also run it by hand
from the **Actions** tab.

## 6. Try it

Create a contact in HubSpot with one of the demo customers' emails, for example
`mia.thornton@harbourhvac.example`, then a ticket for that contact:

- Subject: `Duplicate payment`
- Description: `We were charged twice for December. Please refund the duplicate $49.`

Within 10 minutes (or after running the workflow by hand) the ticket appears in the
console as a HubSpot ticket, the $49 refund runs in the mock billing system, and the
ticket in HubSpot has the agent's note with the draft reply. Try `$900` to see it wait for
the billing lead, or mention a lawyer to see it go straight to a person.

Customers the demo CRM doesn't know can still be triaged and answered, but anything that
changes an account (refunds, plan changes) goes to a person, because the agent can't
confirm whose account it is. Looking customers up in HubSpot's own contacts is the next
step on the build plan.

## Turning it off

Set `HELPDESK` to `none` in Render (or delete the key). The schedule keeps running but
gets "No helpdesk is connected" and changes nothing.
