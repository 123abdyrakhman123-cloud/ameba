"""Add the paid all-bank question stream to the Telegram bot."""

import ast
import sys
from pathlib import Path

root = Path(sys.argv[1])
main_path = root / "main.py"
text = main_path.read_text()
replacements = [
    (
        "    next_practice_question,\n",
        "    next_practice_question,\n",
    ),
    (
        'def get_next_practice_question(user_id, subject):\n'
        '    conn = db_conn()\n'
        '    try:\n'
        '        with conn:\n'
        '            conn.execute("BEGIN IMMEDIATE")\n'
        '            return next_practice_question(conn, "telegram", user_id, subject)\n'
        '    finally:\n'
        '        conn.close()',
        'def get_next_practice_question(user_id, subject):\n'
        '    conn = db_conn()\n'
        '    try:\n'
        '        with conn:\n'
        '            conn.execute("BEGIN IMMEDIATE")\n'
        '            return next_practice_question(conn, "telegram", user_id, subject)\n'
        '    finally:\n'
        '        conn.close()\n\n'
        'def get_next_global_practice_question(user_id):\n'
        '    conn = db_conn()\n'
        '    cycle_key = "__all_questions__"\n'
        '    try:\n'
        '        with conn:\n'
        '            conn.execute("BEGIN IMMEDIATE")\n'
        '            question = conn.execute(\n'
        '                "SELECT q.* FROM questions q WHERE NOT EXISTS ("\n'
        '                "SELECT 1 FROM question_cycle_seen s WHERE s.provider=\\\'telegram\\\' "\n'
        '                "AND s.account_key=? AND s.subject=? AND s.question_id=q.id) "\n'
        '                "ORDER BY RANDOM() LIMIT 1", (str(user_id), cycle_key),\n'
        '            ).fetchone()\n'
        '            if question is None:\n'
        '                conn.execute(\n'
        '                    "DELETE FROM question_cycle_seen WHERE provider=\\\'telegram\\\' "\n'
        '                    "AND account_key=? AND subject=?", (str(user_id), cycle_key),\n'
        '                )\n'
        '                question = conn.execute("SELECT * FROM questions ORDER BY RANDOM() LIMIT 1").fetchone()\n'
        '            if question is not None:\n'
        '                conn.execute(\n'
        '                    "INSERT OR IGNORE INTO question_cycle_seen(provider, account_key, subject, question_id) "\n'
        '                    "VALUES (\\\'telegram\\\', ?, ?, ?)", (str(user_id), cycle_key, question[0]),\n'
        '                )\n'
        '                mark_question_shown(conn, "telegram", user_id, str(question[1]).lower(), question[0])\n'
        '            return question\n'
        '    finally:\n'
        '        conn.close()',
    ),
    (
        '    sections = FACULTIES["lech"]["subjects"][6][0]["children"]\n'
        '    buttons = [[InlineKeyboardButton(text="📝 Симуляция экзамена ГАК", callback_data="mode_exam_gak")]]',
        '    sections = FACULTIES["lech"]["subjects"][6][0]["children"]\n'
        '    buttons = [\n'
        '        [InlineKeyboardButton(text="📝 Симуляция экзамена ГАК", callback_data="mode_exam_gak")],\n'
        '        [InlineKeyboardButton(text="🔀 Все вопросы подряд", callback_data="mode_tests_all")],\n'
        '    ]',
    ),
    (
        '    # Экзамен — только с оплатой\n'
        '    if mode == "exam":',
        '    if mode == "tests" and subject == "all":\n'
        '        if not has_access(user_id, "gak"):\n'
        '            await callback.message.edit_text(\n'
        '                "🔒 Общий поток доступен после покупки ГАК.",\n'
        '                reply_markup=InlineKeyboardMarkup(inline_keyboard=[\n'
        '                    [InlineKeyboardButton(text="💳 Посмотреть доступ к ГАК", callback_data="buy_access_gak")],\n'
        '                    [InlineKeyboardButton(text="⬅️ Назад", callback_data="gak_lech_6")],\n'
        '                ]),\n'
        '            )\n'
        '            await callback.answer()\n'
        '            return\n'
        '        await mode_tests_real(callback)\n'
        '        return\n\n'
        '    # Экзамен — только с оплатой\n'
        '    if mode == "exam":',
    ),
    (
        'async def confirm_tests_start(callback: CallbackQuery):\n'
        '    subject = canonical_question_bank_key(callback.data.split("_", 2)[2])\n'
        '    user_id = callback.from_user.id\n\n'
        '    q = get_next_practice_question(user_id, subject)',
        'async def confirm_tests_start(callback: CallbackQuery):\n'
        '    subject = canonical_question_bank_key(callback.data.split("_", 2)[2])\n'
        '    user_id = callback.from_user.id\n'
        '    if subject == "all" and not has_access(user_id, "gak"):\n'
        '        await callback.answer("Общий поток доступен после покупки ГАК.", show_alert=True)\n'
        '        return\n\n'
        '    if subject == "all":\n'
        '        conn = db_conn()\n'
        '        try:\n'
        '            with conn:\n'
        '                conn.execute("BEGIN IMMEDIATE")\n'
        '                q = next_practice_question_all(conn, "telegram", user_id)\n'
        '        finally:\n'
        '            conn.close()\n'
        '    else:\n'
        '        q = get_next_practice_question(user_id, subject)',
    ),
    (
        '        f"📖 *Решение тестов по {subject_name(subject)}*\\n\\n"',
        '        ("📖 *Общий поток вопросов*\\n\\n" if subject == "all" else f"📖 *Решение тестов по {subject_name(subject)}*\\n\\n") +',
    ),
    (
        '    if is_unlimited_free_subject(subject):\n'
        '        question_text = f"📖 {radiology_subject_name(subject)}\\n\\n{format_question_text(q)}"\n'
        '    else:\n'
        '        question_text = f"📖 Тест по {subject.capitalize()}\\n\\n{format_question_text(q)}"',
        '    if subject == "all":\n'
        '        question_text = f"🔀 Общий поток · {subject_name(q[1])}\\n\\n{format_question_text(q)}"\n'
        '    elif is_unlimited_free_subject(subject):\n'
        '        question_text = f"📖 {radiology_subject_name(subject)}\\n\\n{format_question_text(q)}"\n'
        '    else:\n'
        '        question_text = f"📖 Тест по {subject.capitalize()}\\n\\n{format_question_text(q)}"',
    ),
    (
        '    # ---------- ПРОБНЫЙ ДОСТУП ----------\n'
        '    trial_limit_applies = should_enforce_trial_limit(subject, has_access(user_id, subject))',
        '    # ---------- ПРОБНЫЙ ДОСТУП ----------\n'
        '    access_subject = "gak" if subject == "all" else subject\n'
        '    trial_limit_applies = subject != "all" and should_enforce_trial_limit(subject, has_access(user_id, access_subject))',
    ),
    (
        '    new_question = get_next_practice_question(user_id, subject)',
        '    if subject == "all":\n'
        '        conn = db_conn()\n'
        '        try:\n'
        '            with conn:\n'
        '                conn.execute("BEGIN IMMEDIATE")\n'
        '                new_question = next_practice_question_all(conn, "telegram", user_id)\n'
        '        finally:\n'
        '            conn.close()\n'
        '    else:\n'
        '        new_question = get_next_practice_question(user_id, subject)',
    ),
    (
        '    question_text = f"━━━━━━━━━━━━━━━━\\n▶️ Следующий вопрос:\\n━━━━━━━━━━━━━━━━\\n\\n{format_question_text(new_question)}"',
        '    if subject == "all":\n'
        '        question_text = f"━━━━━━━━━━━━━━━━\\n▶️ Следующий вопрос · {subject_name(new_question[1])}\\n━━━━━━━━━━━━━━━━\\n\\n{format_question_text(new_question)}"\n'
        '    else:\n'
        '        question_text = f"━━━━━━━━━━━━━━━━\\n▶️ Следующий вопрос:\\n━━━━━━━━━━━━━━━━\\n\\n{format_question_text(new_question)}"',
    ),
]
for old, new in replacements:
    if text.count(old) != 1:
        raise SystemExit(f"Main anchor mismatch ({text.count(old)}): {old[:75]!r}")
    text = text.replace(old, new, 1)
ast.parse(text)
main_path.write_text(text)
print("Added GAK-purchase-gated all-question stream to bot")
