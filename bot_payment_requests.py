"""Persistent receipt requests and atomic, duplicate-safe access approval."""

import sqlite3

from access_policy import canonical_access_key, get_subject_price, has_subject_access


def _connect(db_path):
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bot_payment_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            amount INTEGER NOT NULL,
            prompt_message_id INTEGER,
            receipt_message_id INTEGER,
            approved_by INTEGER,
            approved_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS bot_payment_pending_subject
        ON bot_payment_requests(user_id, subject) WHERE approved_at IS NULL
    """)
    return conn


def start_payment_request(db_path, user_id, subject):
    subject = canonical_access_key(subject)
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT OR IGNORE INTO bot_payment_requests(user_id, subject, amount) "
                "VALUES (?, ?, ?)", (user_id, subject, get_subject_price(subject)),
            )
            row = conn.execute(
                "SELECT * FROM bot_payment_requests "
                "WHERE user_id=? AND subject=? AND approved_at IS NULL",
                (user_id, subject),
            ).fetchone()
            return dict(row)
    finally:
        conn.close()


def set_receipt_prompt(db_path, request_id, message_id):
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute(
                "UPDATE bot_payment_requests SET prompt_message_id=? WHERE id=?",
                (message_id, request_id),
            )
    finally:
        conn.close()


def attach_receipt(db_path, user_id, message_id, reply_message_id=None):
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            if reply_message_id is not None:
                rows = conn.execute(
                    "SELECT * FROM bot_payment_requests WHERE user_id=? "
                    "AND prompt_message_id=?", (user_id, reply_message_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM bot_payment_requests WHERE user_id=? "
                    "AND approved_at IS NULL", (user_id,),
                ).fetchall()
            if len(rows) != 1:
                return None
            request = dict(rows[0])
            conn.execute(
                "UPDATE bot_payment_requests SET receipt_message_id=? WHERE id=?",
                (message_id, request["id"]),
            )
            return request
    finally:
        conn.close()


def grant_paid_access_once(db_path, user_id=None, subject=None, *, request_id=None, admin_id=None):
    """Return (outcome, user_id, subject); only 'granted' may trigger bonuses/sales."""
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            if request_id is not None:
                row = conn.execute(
                    "SELECT * FROM bot_payment_requests WHERE id=?", (request_id,),
                ).fetchone()
                if not row or not row["receipt_message_id"]:
                    return "missing", None, None
                user_id, subject = row["user_id"], row["subject"]
                if row["approved_at"]:
                    return "already", user_id, subject
            subject = canonical_access_key(subject)
            purchases = dict(conn.execute(
                "SELECT subject, expires_at FROM purchases WHERE user_id=?", (user_id,),
            ).fetchall())
            already = has_subject_access(purchases, subject)
            if not already:
                conn.execute(
                    "INSERT INTO purchases(user_id, subject, expires_at) VALUES (?, ?, NULL) "
                    "ON CONFLICT(user_id, subject) DO UPDATE SET expires_at=NULL",
                    (user_id, subject),
                )
            # Close other pending receipts for the same product as well.
            conn.execute(
                "UPDATE bot_payment_requests SET approved_at=CURRENT_TIMESTAMP, approved_by=? "
                "WHERE user_id=? AND subject=? AND approved_at IS NULL",
                (admin_id, user_id, subject),
            )
            return ("already" if already else "granted"), user_id, subject
    finally:
        conn.close()
