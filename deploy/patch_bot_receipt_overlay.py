"""Patch only receipt approval handlers in the pinned production bot image."""

import ast
from pathlib import Path
import sys


def patch_photo_handler(source):
    old = '''@dp.message(F.photo, F.from_user.id.in_(ADMIN_IDS))
async def get_photo(message: Message):
    file_id = message.photo[-1].file_id
    await message.answer(f"ID фото:\\n`{file_id}`", parse_mode="Markdown")'''
    new = '''@dp.message(F.photo, F.caption == "/photo_id")
async def get_photo(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Нет прав для служебной команды.")
        return
    file_id = message.photo[-1].file_id
    await message.answer(f"ID фото:\\n`{file_id}`", parse_mode="Markdown")'''
    if source.count(old) != 1:
        raise ValueError("Unexpected photo debug handler")
    return source.replace(old, new, 1)


def patch_source(source, handlers):
    replacement_tree = ast.parse(handlers)
    names = {"admin_grant_from_notification", "qr_payment_confirm", "handle_payment_receipt"}
    replacements = {
        node.name: node for node in replacement_tree.body
        if isinstance(node, ast.AsyncFunctionDef)
    }
    if set(replacements) != names:
        raise ValueError("Unexpected replacement handlers")
    if "def _queue_paid_grant_analytics(" not in source:
        raise ValueError("Production analytics hook is missing")
    if "from bot_payment_requests import" in source:
        raise ValueError("Receipt overlay is already applied")
    lines = source.splitlines(keepends=True)
    template_lines = handlers.splitlines(keepends=True)
    functions = [
        node for node in ast.parse(source).body
        if isinstance(node, ast.AsyncFunctionDef) and node.name in names
    ]
    if len(functions) != len(names):
        raise ValueError("Expected one instance of each production handler")
    for node in sorted(functions, key=lambda node: node.lineno, reverse=True):
        replacement = replacements[node.name]
        first = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
        template_first = min([replacement.lineno] + [d.lineno for d in replacement.decorator_list]) - 1
        lines[first:node.end_lineno] = template_lines[template_first:replacement.end_lineno]
    source = patch_photo_handler("".join(lines))
    # Opening the payment screen is not a paid receipt; keep its notification informational.
    old = '''                parse_mode="MarkdownV2",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(
                        text="✅ Выдать доступ",
                        callback_data=f"admin_grant_{user_id}_{subject}"
                    )]
                ])'''
    if source.count(old) != 1:
        raise ValueError("Unexpected purchase-screen notification")
    source = source.replace(old, '                parse_mode="MarkdownV2",', 1)
    source = (
        "from bot_payment_requests import (attach_receipt, grant_paid_access_once, "
        "set_receipt_prompt, start_payment_request)\n" + source
    )
    compile(source, "main.py", "exec")
    return source


if __name__ == "__main__":
    main_path, handlers_path = map(Path, sys.argv[1:])
    main_path.write_text(patch_source(main_path.read_text(), handlers_path.read_text()))
    print("Applied isolated receipt approval overlay; analytics hooks preserved")
