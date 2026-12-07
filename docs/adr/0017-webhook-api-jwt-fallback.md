# Desk webhooks via API, JWT on events, paste-URL fallback

After OAuth the module creates the Desk webhook (Department Map filters, `ignoreSourceId`). A later Register updates that same webhook. Unregister deletes it in Desk and clears the stored id; deleting the Connection does the same before the row is removed. Event POSTs must verify Zoho JWT; the subscription GET may be unsigned and must return 200. If API create fails (missing `Desk.webhooks.CREATE`), the admin pastes the Connection URL in the Desk UI. Paste-only was rejected: maps and ignore-source would live outside Odoo.
