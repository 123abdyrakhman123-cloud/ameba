"""Expand the paid GAK practice stream to the full question bank."""

import ast
import sys
from pathlib import Path

root = Path(sys.argv[1])
server = root / "webapp_server.py"
text = server.read_text()
replacements = [
    (
        '            trial_row = conn.execute(\n'
        '                f"SELECT count FROM {trials_table} WHERE {account_column}=? AND subject=?",',
        '            if subject == "gak" and not has_access:\n'
        '                return {"status": "gak_access_required"}\n\n'
        '            trial_row = conn.execute(\n'
        '                f"SELECT count FROM {trials_table} WHERE {account_column}=? AND subject=?",',
    ),
    (
        '                question = next_practice_question_for_subjects(\n'
        '                    conn, provider, account, GAK_SUBJECT_KEYS, cycle_subject="gak",\n'
        '                )',
        '                all_subjects = tuple(row[0] for row in conn.execute(\n'
        '                    "SELECT DISTINCT LOWER(subject) FROM questions ORDER BY LOWER(subject)"\n'
        '                ).fetchall())\n'
        '                question = next_practice_question_for_subjects(\n'
        '                    conn, provider, account, all_subjects, cycle_subject="gak",\n'
        '                )',
    ),
    (
        '    subjects = tuple(GAK_SUBJECT_KEYS) if subject == "gak" else (subject,)\n',
        '    if subject == "gak":\n'
        '        subjects = tuple(row[0] for row in conn.execute(\n'
        '            "SELECT DISTINCT LOWER(subject) FROM questions"\n'
        '        ).fetchall())\n'
        '    else:\n'
        '        subjects = (subject,)\n',
    ),
    (
        '        "gak_subject_keys": list(GAK_SUBJECT_KEYS),\n',
        '        "gak_subject_keys": list(GAK_SUBJECT_KEYS),\n'
        '        "all_question_count": _global_question_count(),\n',
    ),
]
for old, new in replacements:
    if text.count(old) != 1:
        raise SystemExit(f"Expected one server anchor, found {text.count(old)}: {old[:70]!r}")
    text = text.replace(old, new, 1)
text = text.replace(
    'def _web_learning_config(identity):',
    'def _global_question_count():\n'
    '    conn = _db_conn()\n'
    '    try:\n'
    '        return conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]\n'
    '    finally:\n'
    '        conn.close()\n\n\n'
    'def _web_learning_config(identity):',
    1,
)
ast.parse(text)
server.write_text(text)

client = root / "web_static/app.js"
text = client.read_text()
old = '''        const gakTrialUsed = Math.max(0, Math.min(5, Number(cfg.gak_trial_used) || 0));
        const gakTrialLeft = 5 - gakTrialUsed;
        const gakPracticeMeta = cfg.gak_access
            ? 'Вопросы доступны без ограничений'
            : `Осталось ${formatRussianCount(gakTrialLeft, ['бесплатный вопрос', 'бесплатных вопроса', 'бесплатных вопросов'])}`;
        const gakPracticeAction = cfg.gak_access || gakTrialLeft > 0
            ? '<button class="action-primary mode-card-action" type="button" onclick="navigate(\\'test/gak\\')">Начать поток <span aria-hidden="true">→</span></button>'
            : '<button class="action-secondary mode-card-action" type="button" onclick="navigate(\\'purchase/gak\\')">Посмотреть доступ <span aria-hidden="true">→</span></button>';'''
new = '''        const gakPracticeMeta = cfg.gak_access
            ? 'Доступ по подписке ГАК'
            : 'Доступно после покупки ГАК';
        const gakPracticeAction = cfg.gak_access
            ? '<button class="action-primary mode-card-action" type="button" onclick="navigate(\\'test/gak\\')">Начать поток <span aria-hidden="true">→</span></button>'
            : '<button class="action-secondary mode-card-action" type="button" onclick="navigate(\\'purchase/gak\\')">Посмотреть доступ <span aria-hidden="true">→</span></button>';'''
if text.count(old) != 1:
    raise SystemExit(f"Expected one UI access anchor, found {text.count(old)}")
text = text.replace(old, new, 1)
text = text.replace(
    'Вопросы идут по одному из всех дисциплин ГАК без экзаменационного таймера.',
    'Вопросы идут по одному из всей базы: все курсы и предметы, без таймера.',
    1,
)
text = text.replace(
    "${gakQuestionCount ? formatRussianCount(gakQuestionCount, ['вопрос в банке ГАК', 'вопроса в банке ГАК', 'вопросов в банке ГАК']) : 'Банк вопросов ГАК'}",
    "${formatRussianCount(Number(cfg.all_question_count) || 0, ['вопрос во всей базе', 'вопроса во всей базе', 'вопросов во всей базе'])}",
    1,
)
client.write_text(text)
print("Expanded paid GAK stream to all question banks")
