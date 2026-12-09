from pathlib import Path


path = Path("/app/webapp_schema.py")
source = path.read_text(encoding="utf-8")
old = """        conn.executescript(WEB_SCHEMA)
        if seed_legacy_bot_admins and not conn.execute(
"""
new = """        conn.executescript(WEB_SCHEMA)
        from question_update_notifications import (
            capture_question_bank_updates,
            ensure_question_update_schema,
        )
        ensure_question_update_schema(conn)
        updates = capture_question_bank_updates(conn)
        if updates:
            print(f\"[QUESTION UPDATE] Созданы новости сайта: {len(updates)}\")
        if seed_legacy_bot_admins and not conn.execute(
"""
if source.count(old) != 1:
    raise RuntimeError(f"Expected one web schema startup hook, found {source.count(old)}")
path.write_text(source.replace(old, new, 1), encoding="utf-8")
