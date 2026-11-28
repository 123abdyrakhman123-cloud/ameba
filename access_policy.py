"""Shared subject pricing and purchase-access rules."""

from datetime import datetime

from faculty_catalog import GAK_SUBJECT_KEYS


DEFAULT_SUBJECT_PRICE = 300
SUBJECT_PRICES = {"normanat": 300, "normanat_summer": 300, "normanat_winter": 300, "gak": 500}


def canonical_access_key(subject_key):
    subject_key = subject_key.lower()
    if subject_key in GAK_SUBJECT_KEYS or subject_key == "gak":
        return "gak"
    if subject_key == "normanat":
        return "normanat_summer"
    return subject_key


def is_individual_gak_key(subject_key):
    return subject_key.lower() in GAK_SUBJECT_KEYS


def canonical_question_bank_key(subject_key):
    """Resolve only legacy question-bank aliases; do not collapse GAK banks."""
    subject_key = str(subject_key or "").lower()
    return "normanat_summer" if subject_key == "normanat" else subject_key


def purchase_key_for_subject(subject_key):
    return canonical_access_key(subject_key)


def get_subject_price(subject_key):
    return SUBJECT_PRICES.get(canonical_access_key(subject_key), DEFAULT_SUBJECT_PRICE)


def has_subject_access(purchases, subject_key, now=None):
    """Check canonical access without crossing faculty-specific subject keys."""
    now = now or datetime.now()
    direct_key = canonical_access_key(subject_key)
    for stored_key, expires_at in purchases.items():
        if canonical_access_key(stored_key) != direct_key:
            continue
        if expires_at is None:
            return True
        try:
            expires = expires_at if isinstance(expires_at, datetime) else datetime.fromisoformat(expires_at)
            if now <= expires:
                return True
        except (TypeError, ValueError):
            return True
    return False
