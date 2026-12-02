"""Restrict the paid mixed stream to the official GAK question banks."""

import ast
import sys
from pathlib import Path

root = Path(sys.argv[1])
server = root / "webapp_server.py"
text = server.read_text()
replacements = [
    (
        '                all_subjects = tuple(row[0] for row in conn.execute(\n'
        '                    "SELECT DISTINCT LOWER(subject) FROM questions ORDER BY LOWER(subject)"\n'
        '                ).fetchall())\n'
        '                question = next_practice_question_for_subjects(\n'
        '                    conn, provider, account, all_subjects, cycle_subject="gak",\n'
        '                )',
        '                question = next_practice_question_for_subjects(\n'
        '                    conn, provider, account, GAK_SUBJECT_KEYS, cycle_subject="gak",\n'
        '                )',
    ),
    (
        '    if subject == "gak":\n'
        '        subjects = tuple(row[0] for row in conn.execute(\n'
        '            "SELECT DISTINCT LOWER(subject) FROM questions"\n'
        '        ).fetchall())\n'
        '    else:\n'
        '        subjects = (subject,)\n',
        '    subjects = tuple(GAK_SUBJECT_KEYS) if subject == "gak" else (subject,)\n',
    ),
    (
        '        "all_question_count": _global_question_count(),\n',
        '',
    ),
    (
        'def _global_question_count():\n'
        '    conn = _db_conn()\n'
        '    try:\n'
        '        return conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]\n'
        '    finally:\n'
        '        conn.close()\n\n\n',
        '',
    ),
]
for old, new in replacements:
    if text.count(old) != 1:
        raise SystemExit(f"Server anchor mismatch ({text.count(old)}): {old[:60]!r}")
    text = text.replace(old, new, 1)
ast.parse(text)
server.write_text(text)

client = root / "web_static/app.js"
text = client.read_text()
replacements = [
    (
        'Вопросы идут по одному из всей базы: все курсы и предметы, без таймера.',
        'Вопросы идут вперемешку из всех предметов ГАК, без экзаменационного таймера.',
    ),
    (
        "${formatRussianCount(Number(cfg.all_question_count) || 0, ['вопрос во всей базе', 'вопроса во всей базе', 'вопросов во всей базе'])}",
        "${gakQuestionCount ? formatRussianCount(gakQuestionCount, ['вопрос в банке ГАК', 'вопроса в банке ГАК', 'вопросов в банке ГАК']) : 'Банк вопросов ГАК'}",
    ),
]
for old, new in replacements:
    if text.count(old) != 1:
        raise SystemExit(f"Client anchor mismatch ({text.count(old)}): {old[:60]!r}")
    text = text.replace(old, new, 1)
client.write_text(text)
print("GAK practice stream is restricted to GAK banks")
