"""Add configurable recipients to the deployed bot/site without altering roles."""

import ast
from pathlib import Path
import sys


IMPORT = "from purchase_notifications import purchase_notification_admin_ids\n"


def edit_function(source, name, edit):
    nodes = [n for n in ast.parse(source).body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    if len(nodes) != 1:
        raise ValueError(f"Expected one function {name}")
    node = nodes[0]
    lines = source.splitlines(keepends=True)
    before = "".join(lines[node.lineno - 1:node.end_lineno])
    after = edit(before)
    if after == before:
        raise ValueError(f"No recipient change in {name}")
    lines[node.lineno - 1:node.end_lineno] = [after]
    return "".join(lines)


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one recipient expression: {old!r}")
    return source.replace(old, new, 1)


def patch_legacy(source):
    return edit_function(source, "handle_purchase_select", lambda text: replace_once(
        text, "_admin_ids = {1427715527, 1347147831, 905937261}",
        "_admin_ids = purchase_notification_admin_ids(ADMIN_IDS, "
        "fallback_ids={1427715527, 1347147831, 905937261})",
    ))


def patch_bot(source):
    for name in ("show_purchase_page", "pay_with_points"):
        source = edit_function(source, name, lambda text: replace_once(
            text, "for admin_id in SUPER_ADMIN_IDS:",
            "for admin_id in purchase_notification_admin_ids(ADMIN_IDS, fallback_ids=SUPER_ADMIN_IDS):",
        ))
    source = edit_function(source, "handle_payment_receipt", lambda text: replace_once(
        text, "for admin_id in tuple(ADMIN_IDS):",
        "for admin_id in purchase_notification_admin_ids(ADMIN_IDS, fallback_ids=ADMIN_IDS):",
    ))

    def patch_pending(text):
        tree = ast.parse(text)
        attempts = [node for node in ast.walk(tree) if isinstance(node, ast.Try)
                    and any(isinstance(call, ast.Call) and call.args
                            and isinstance(call.args[0], ast.Name) and call.args[0].id == "CODER_CHAT_ID"
                            for call in ast.walk(node))]
        if len(attempts) != 1:
            raise ValueError("Expected one pending-purchase notification")
        node = attempts[0]
        lines = text.splitlines(keepends=True)
        original = "".join(lines[node.lineno - 1:node.end_lineno])
        original = replace_once(original, "CODER_CHAT_ID,", "admin_id,")
        lines[node.lineno - 1:node.end_lineno] = [
            "    for admin_id in purchase_notification_admin_ids(ADMIN_IDS, fallback_ids={CODER_CHAT_ID}):\n"
            + "".join("    " + line for line in original.splitlines(keepends=True))
        ]
        return "".join(lines)

    return edit_function(source, "qr_payment_confirm", patch_pending)


def patch_web(source):
    helper = '''\n\ndef _purchase_notification_admin_ids(settings, db_path):
    return purchase_notification_admin_ids(
        set(settings.admin_ids) | _managed_web_admin_ids(db_path),
        fallback_ids=_support_notification_admin_ids(settings, db_path),
    )
'''
    nodes = [n for n in ast.parse(source).body
             if isinstance(n, ast.FunctionDef) and n.name == "_support_notification_admin_ids"]
    if len(nodes) != 1:
        raise ValueError("Support notification selector missing")
    lines = source.splitlines(keepends=True)
    lines.insert(nodes[0].end_lineno, helper)
    source = "".join(lines)
    source = edit_function(source, "notify_purchase_admins", lambda text: replace_once(
        text, "admin_chats = _support_notification_admin_ids(settings, db_path)",
        "admin_chats = _purchase_notification_admin_ids(settings, db_path)",
    ))
    source = edit_function(source, "handle_web_purchase_request", lambda text: replace_once(
        replace_once(text,
            "admin_chats = request.app[WEB_SETTINGS_KEY].support_admin_chat_ids or request.app[WEB_SETTINGS_KEY].admin_ids",
            "admin_chats = _purchase_notification_admin_ids(request.app[WEB_SETTINGS_KEY], _REQUEST_DB_PATH.get())"),
        "or notified < len(admin_chats)", "or not admin_chats or notified < len(admin_chats)",
    ))
    return patch_legacy(source)


def patched(source, mode):
    if IMPORT.strip() in source:
        raise ValueError("Purchase notification overlay already applied")
    source = {"bot": patch_bot, "web": patch_web, "legacy": patch_legacy}[mode](source)
    source = IMPORT + source
    compile(source, "notification-overlay.py", "exec")
    return source


if __name__ == "__main__":
    mode, filename = sys.argv[1:]
    path = Path(filename)
    path.write_text(patched(path.read_text(), mode))
    print(f"Configured purchase recipients ({mode}); administrator roles and support unchanged")
