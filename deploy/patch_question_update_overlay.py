from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text(encoding="utf-8")
    occurrences = source.count(old)
    if occurrences != 1:
        raise RuntimeError(f"Expected one patch target in {path}, found {occurrences}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


replace_once(
    Path("/app/webapp_schema.py"),
    """        conn.executescript(WEB_SCHEMA)
        if seed_legacy_bot_admins and not conn.execute(
""",
    """        conn.executescript(WEB_SCHEMA)
        from question_update_notifications import (
            capture_question_bank_updates,
            ensure_question_update_schema,
        )
        ensure_question_update_schema(conn)
        updates = capture_question_bank_updates(conn)
        if updates:
            print(f\"[QUESTION UPDATE] Созданы новости сайта: {len(updates)}\")
        if seed_legacy_bot_admins and not conn.execute(
""",
)

replace_once(
    Path("/app/web_main.py"),
    "    seed_predgak(settings.db_path)\n",
    """    try:
        seed_predgak(settings.db_path)
    except ValueError as exc:
        print(f\"[PREDGAK SEED] Import skipped; preserving existing questions: {exc}\")
""",
)
