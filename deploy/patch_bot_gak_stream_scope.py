"""Restrict the paid mixed stream to the official GAK question banks."""

import ast
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "main.py"
text = path.read_text()
tree = ast.parse(text)
function = next(
    (node for node in tree.body if isinstance(node, ast.FunctionDef)
     and node.name == "get_next_global_practice_question"),
    None,
)
if function is None:
    raise SystemExit("Global question selector not found")
start = text.index("def get_next_global_practice_question(")
end = text.index("\ndef get_exam_questions(", start)
replacement = '''def get_next_global_practice_question(user_id):
    conn = db_conn()
    cycle_key = "__all_questions__"
    banks = tuple(key.lower() for key in GAK_SUBJECT_KEYS)
    placeholders = ",".join("?" for _ in banks)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            question = conn.execute(
                f"SELECT q.* FROM questions q WHERE LOWER(q.subject) IN ({placeholders}) "
                "AND NOT EXISTS (SELECT 1 FROM question_cycle_seen s "
                "WHERE s.provider='telegram' AND s.account_key=? "
                "AND s.subject=? AND s.question_id=q.id) ORDER BY RANDOM() LIMIT 1",
                (*banks, str(user_id), cycle_key),
            ).fetchone()
            if question is None:
                conn.execute(
                    "DELETE FROM question_cycle_seen WHERE provider='telegram' "
                    "AND account_key=? AND subject=?", (str(user_id), cycle_key),
                )
                question = conn.execute(
                    f"SELECT * FROM questions WHERE LOWER(subject) IN ({placeholders}) "
                    "ORDER BY RANDOM() LIMIT 1", banks,
                ).fetchone()
            if question is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO question_cycle_seen(provider, account_key, subject, question_id) "
                    "VALUES ('telegram', ?, ?, ?)", (str(user_id), cycle_key, question[0]),
                )
                mark_question_shown(conn, "telegram", user_id, str(question[1]).lower(), question[0])
            return question
    finally:
        conn.close()
'''
text = text[:start] + replacement + text[end:]
for old, new in (
    (
        '''    if subject == "all":
        conn = db_conn()
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                q = next_practice_question_all(conn, "telegram", user_id)
        finally:
            conn.close()
    else:
        q = get_next_practice_question(user_id, subject)
''',
        '''    q = get_next_global_practice_question(user_id) if subject == "all" else get_next_practice_question(user_id, subject)
''',
    ),
    (
        '''    if subject == "all":
        conn = db_conn()
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                new_question = next_practice_question_all(conn, "telegram", user_id)
        finally:
            conn.close()
    else:
        new_question = get_next_practice_question(user_id, subject)
''',
        '''    new_question = get_next_global_practice_question(user_id) if subject == "all" else get_next_practice_question(user_id, subject)
''',
    ),
):
    if text.count(old) != 1:
        raise SystemExit(f"Global stream handler anchor mismatch ({text.count(old)}): {old[:80]!r}")
    text = text.replace(old, new, 1)

for old, new in (
    ('text="🔀 Все вопросы подряд"', 'text="🔀 Все вопросы ГАК"'),
    ('"📖 *Общий поток вопросов*\\n\\n"', '"📖 *Общий поток вопросов ГАК*\\n\\n"'),
    ('"🔀 Общий поток · {subject_name(q[1])}', '"🔀 ГАК · {subject_name(q[1])}'),
    ('▶️ Следующий вопрос · {subject_name(new_question[1])}', '▶️ Следующий вопрос ГАК · {subject_name(new_question[1])}'),
):
    if text.count(old) != 1:
        raise SystemExit(f"Bot label anchor mismatch: {old!r}")
    text = text.replace(old, new, 1)
ast.parse(text)
path.write_text(text)
print("Bot practice stream is restricted to GAK banks")
