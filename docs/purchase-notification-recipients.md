# Purchase Notification Recipients

Set `AMEBA_PURCHASE_NOTIFY_ADMIN_IDS` in Fly Secrets on **both** applications:

- `ameba-bot`
- `ameba-web-prod`

Value: comma-separated positive Telegram user IDs, for example `123456789,987654321`.
Use the same list on both apps if the same administrators should receive both
channels. Fly Secrets are application-specific; changing one does not change
the other. Apply/deploy staged Secrets after saving them.

This setting controls purchase-intent notifications, submitted receipts, and
points-purchase requests in the bot, and payment-receipt requests on the site.
It also applies to the legacy Mini App purchase notification. It does not
change admin roles, access approval authorization, analytics, ordinary support
messages, customer confirmations, or referral-reward messages.

Only existing administrators in the effective list can be selected. Adding an
ID here does not grant a role. Recipients must have started the relevant bot
and not blocked it: the main bot for bot purchases, the support bot for website
purchases.

- Secret missing: preserve the previous recipient behavior during rollout.
- Nonempty Secret: use only listed IDs that are already administrators.
- Empty/whitespace/comma-only Secret: no purchase notifications.
- Invalid item: log an error and disable purchase notifications; never fall
  back to broadcasting. Fix the value and apply Secrets again.
- Admin role removed: that person is excluded from an explicit list.

Website purchase requests are still saved when notification delivery fails;
the pending flag reflects an empty recipient list. No database migration is
needed. Previously delivered messages cannot be recalled by changing this
setting.

Deployment configs are `fly.bot-purchase-notifications.toml` and
`fly.web-purchase-notifications.toml`. Their Dockerfiles layer only the shared
selector and targeted call-site patches onto pinned production images. Never
deploy the older, unrelated repository main/server files for this release.
