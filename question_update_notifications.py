"""Create website announcements when subject question banks grow."""

import re
import sqlite3


DEFAULT_TITLE_TEMPLATE = "📚 Новые вопросы по предмету «{subject}» 🤯"
DEFAULT_BODY_TEMPLATE = (
    "Добавлено: {added_count}.\n"
    "Всего вопросов в предмете: {total_count}.\n\n"
    "Чтобы открыть тесты, перейди: {path} → «Решать тесты».\n\n"
    "Новые вопросы уже доступны на сайте и в боте Амёба. Проверь себя на обновлённой базе 🔥"
)

_TEMPLATE_KEYS = {"subject", "added_count", "old_count", "total_count", "path"}


def ensure_question_update_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS question_bank_snapshots (
            subject TEXT PRIMARY KEY,
            question_count INTEGER NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS question_update_template (
            id INTEGER PRIMARY KEY CHECK(id=1),
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS web_announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    conn.execute(
        "INSERT OR IGNORE INTO question_update_template(id, title, body) VALUES (1, ?, ?)",
        (DEFAULT_TITLE_TEMPLATE, DEFAULT_BODY_TEMPLATE),
    )


def get_question_update_template(conn: sqlite3.Connection) -> tuple[str, str]:
    ensure_question_update_schema(conn)
    row = conn.execute(
        "SELECT title, body FROM question_update_template WHERE id=1"
    ).fetchone()
    return row if row else (DEFAULT_TITLE_TEMPLATE, DEFAULT_BODY_TEMPLATE)


def set_question_update_template(conn: sqlite3.Connection, title: str, body: str) -> None:
    title = (title or "").strip()
    body = (body or "").strip()
    if not title or not body or len(title) > 300 or len(body) > 3000:
        raise ValueError("Template title/body length is invalid")
    ensure_question_update_schema(conn)
    conn.execute(
        """INSERT INTO question_update_template(id, title, body) VALUES (1, ?, ?)
           ON CONFLICT(id) DO UPDATE SET title=excluded.title, body=excluded.body,
           updated_at=CURRENT_TIMESTAMP""",
        (title, body),
    )


def _subject_path(subject: str) -> tuple[str, str]:
    try:
        from faculty_catalog import FACULTIES

        for faculty in FACULTIES.values():
            faculty_name = _plain_catalog_name(faculty.get("name", ""))
            for course, items in faculty.get("subjects", {}).items():
                for item in _walk_subjects(items):
                    if item.get("key", "").lower() == subject.lower():
                        name = _plain_catalog_name(item.get("name", ""))
                        return name, f"{faculty_name} → {course} курс → {name}"
    except (ImportError, AttributeError, TypeError):
        pass
    name = subject.replace("_", " ").strip().capitalize()
    return name, name


def _walk_subjects(items):
    for item in items:
        if item.get("type") == "subject":
            yield item
        else:
            yield from _walk_subjects(item.get("children", []))


def _plain_catalog_name(value: str) -> str:
    return re.sub(r"^[^A-Za-zА-Яа-яЁё0-9]+", "", value).strip()


def _render(template: str, values: dict[str, str | int]) -> str:
    fields = set(re.findall(r"\{([a-z_]+)\}", template))
    if not fields.issubset(_TEMPLATE_KEYS):
        raise ValueError("Unknown placeholder in question update template")
    return template.format_map(values)


def capture_question_bank_updates(conn: sqlite3.Connection) -> list[dict]:
    """Publish one update per subject whose question count grew since last startup."""
    ensure_question_update_schema(conn)
    current = {
        subject: count
        for subject, count in conn.execute(
            "SELECT LOWER(subject), COUNT(*) FROM questions "
            "WHERE subject IS NOT NULL GROUP BY LOWER(subject)"
        )
    }
    snapshots = dict(conn.execute(
        "SELECT subject, question_count FROM question_bank_snapshots"
    ))

    # First run only records the baseline; existing banks are not announced as new.
    if not snapshots:
        conn.executemany(
            "INSERT INTO question_bank_snapshots(subject, question_count) VALUES (?, ?)",
            current.items(),
        )
        return []

    title_template, body_template = get_question_update_template(conn)
    created = []
    for subject, total_count in current.items():
        old_count = snapshots.get(subject)
        if old_count is None:
            # A bank added after the baseline is itself new content.
            old_count = 0
        added_count = total_count - old_count
        if added_count > 0:
            name, path = _subject_path(subject)
            values = {
                "subject": name,
                "added_count": added_count,
                "old_count": old_count,
                "total_count": total_count,
                "path": path,
            }
            try:
                title = _render(title_template, values)
                body = _render(body_template, values)
            except (KeyError, ValueError):
                title = _render(DEFAULT_TITLE_TEMPLATE, values)
                body = _render(DEFAULT_BODY_TEMPLATE, values)
            cursor = conn.execute(
                "INSERT INTO web_announcements(title, body) VALUES (?, ?)",
                (title, body),
            )
            created.append({"id": cursor.lastrowid, "subject": subject, **values, "title": title, "body": body})
        conn.execute(
            """INSERT INTO question_bank_snapshots(subject, question_count) VALUES (?, ?)
               ON CONFLICT(subject) DO UPDATE SET question_count=excluded.question_count,
               updated_at=CURRENT_TIMESTAMP""",
            (subject, total_count),
        )
    for subject in snapshots.keys() - current.keys():
        conn.execute(
            "UPDATE question_bank_snapshots SET question_count=0, updated_at=CURRENT_TIMESTAMP WHERE subject=?",
            (subject,),
        )
    return created
