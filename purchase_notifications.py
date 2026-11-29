"""Select payment notification recipients without changing administrator roles."""

import logging
import os
import re


logger = logging.getLogger(__name__)
PURCHASE_NOTIFY_SECRET = "AMEBA_PURCHASE_NOTIFY_ADMIN_IDS"


def purchase_notification_admin_ids(admin_ids, *, fallback_ids, environ=None):
    env = os.environ if environ is None else environ
    raw = env.get(PURCHASE_NOTIFY_SECRET)
    if raw is None:
        return set(fallback_ids)
    selected = set()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if not re.fullmatch(r"[0-9]+", item) or int(item) <= 0:
            # A typo must never broaden delivery to every administrator.
            logger.error("%s is invalid; purchase notifications disabled", PURCHASE_NOTIFY_SECRET)
            return set()
        selected.add(int(item))
    eligible = set(admin_ids)
    if selected - eligible:
        logger.warning("Some purchase recipients lack administrator rights and were excluded")
    return selected & eligible
