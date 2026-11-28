# Bot Receipt Approval Release

This is an isolated overlay on the previously deployed bot image, pinned by
digest in `Dockerfile.bot-receipts`. It does not deploy the repository's older
`main.py`, local question databases, or unrelated website changes.

The patch replaces three Telegram handlers, restricts the legacy photo-ID
utility to photos explicitly captioned `/photo_id` (with a current admin-role
check), and removes the premature grant
button from the QR-view notification. Approval buttons are attached to the
actual photo/document receipt. Existing analytics, referral bonus code,
access synchronization and `/grant`, `/barter`, `/revoke` handlers remain.

`access_policy.py` is the unchanged production helper, included in Git so the
new module's tests can run from a clean checkout; the overlay does not replace
that helper in production.

## Verification

```sh
python3 -m unittest tests.test_bot_payment_requests
flyctl config validate -c fly.bot-receipts.toml
```

Check the generated main-module diff before deploying: only
`get_photo`, `show_purchase_page`, `qr_payment_confirm`, `handle_payment_receipt`, and
`admin_grant_from_notification` should change, plus the new helper import.

## Deployment

Take an online SQLite backup using `sqlite3.Connection.backup` first. Then:

```sh
flyctl deploy -c fly.bot-receipts.toml --remote-only --strategy immediate --image-label bot-receipts-20261128
```

The added request table is initialized lazily when a payment request is made.
It stores the purchaser, product, price, prompt/receipt message IDs and the
approving administrator. Existing purchases are not rewritten during startup.
Receipts sent before this release have no new button: the buyer must choose
the product, press the paid button and resend their receipt.

## Rollback

```sh
flyctl deploy -c fly.bot-receipts.toml --image registry.fly.io/ameba-bot@sha256:66100de45bbc720e85db1b0442ae2a14ce43dec85dcd09c74f15ddc3ed38a32c --strategy immediate
```

The old image ignores the additive request table. Do not restore the entire
database as a routine code rollback, because that would discard newer writes.
