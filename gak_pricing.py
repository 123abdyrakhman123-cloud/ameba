"""Time-based GAK pricing shared by the website and Telegram bot."""

from datetime import datetime, timezone


GAK_PRICE_EFFECTIVE_AT = datetime(2026, 11, 30, 5, 0, 0, tzinfo=timezone.utc)
GAK_PREVIOUS_PRICE = 500
GAK_NEW_PRICE = 1000


def get_gak_price(at=None):
    instant = datetime.now(timezone.utc) if at is None else at
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError('GAK pricing requires an explicit timezone')
    return GAK_NEW_PRICE if instant >= GAK_PRICE_EFFECTIVE_AT else GAK_PREVIOUS_PRICE
