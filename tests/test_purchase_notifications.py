import os
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from purchase_notifications import PURCHASE_NOTIFY_SECRET, purchase_notification_admin_ids


class PurchaseRecipientsTests(unittest.TestCase):
    def select(self, raw, admins=(1, 2, 3)):
        env = {} if raw is None else {PURCHASE_NOTIFY_SECRET: raw}
        return purchase_notification_admin_ids(admins, fallback_ids={1, 2, 3}, environ=env)

    def test_unset_preserves_existing_recipients(self):
        self.assertEqual(self.select(None), {1, 2, 3})

    def test_explicit_list_never_includes_other_admins(self):
        self.assertEqual(self.select("1,3"), {1, 3})

    def test_whitespace_and_duplicate_ids(self):
        self.assertEqual(self.select(" 1, 1, 3, "), {1, 3})

    def test_empty_disables_notifications_without_fallback(self):
        for value in ("", " ", ",,,"):
            self.assertEqual(self.select(value), set())

    def test_non_admin_receives_nothing_and_gains_no_role(self):
        admins = {1, 2, 3}
        self.assertEqual(self.select("1,99", admins), {1})
        self.assertEqual(admins, {1, 2, 3})

    def test_invalid_values_fail_closed_instead_of_broadcasting(self):
        for value in ("1,abc", "-1,2", "0", "1;2", "@admin", "+1", "1.0", "1e3"):
            self.assertEqual(self.select(value), set())

    def test_reads_process_environment_on_each_call(self):
        with patch.dict(os.environ, {PURCHASE_NOTIFY_SECRET: "2"}):
            self.assertEqual(purchase_notification_admin_ids({1, 2}, fallback_ids={1}), {2})


class WebRecipientsTests(unittest.TestCase):
    def namespace(self):
        from deploy.patch_purchase_notifications import patch_web
        # Minimal deploy-shaped fixture checks both payment paths and leaves support untouched.
        source = '''
def _support_notification_admin_ids(settings, db_path):
    return set(settings.support_admin_chat_ids or settings.admin_ids) | _managed_web_admin_ids(db_path)
async def notify_purchase_admins(settings, db_path):
    admin_chats = _support_notification_admin_ids(settings, db_path)
    return admin_chats
async def handle_web_purchase_request(request):
    admin_chats = request.app[WEB_SETTINGS_KEY].support_admin_chat_ids or request.app[WEB_SETTINGS_KEY].admin_ids
    notified = 0
    return not request.app[WEB_SETTINGS_KEY].support_bot_token or notified < len(admin_chats)
async def handle_purchase_select(request):
    _admin_ids = {1427715527, 1347147831, 905937261}
    return _admin_ids
'''
        result = patch_web(source)
        ns = {"purchase_notification_admin_ids": purchase_notification_admin_ids,
              "_managed_web_admin_ids": lambda db: {3, 4},
              "WEB_SETTINGS_KEY": "settings", "_REQUEST_DB_PATH": SimpleNamespace(get=lambda: "db")}
        exec(compile(result, "web_notifications.py", "exec"), ns)
        return ns

    def test_managed_admins_do_not_get_implicitly_added_to_purchase_recipients(self):
        ns = self.namespace()
        settings = SimpleNamespace(admin_ids={1, 2}, support_admin_chat_ids={1, 2})
        with patch.dict(os.environ, {PURCHASE_NOTIFY_SECRET: "1,3"}):
            self.assertEqual(ns["_purchase_notification_admin_ids"](settings, "db"), {1, 3})
            self.assertEqual(ns["_support_notification_admin_ids"](settings, "db"), {1, 2, 3, 4})
        self.assertEqual(settings.admin_ids, {1, 2})

    def test_support_only_recipient_does_not_gain_purchase_permissions(self):
        ns = self.namespace()
        settings = SimpleNamespace(admin_ids={1}, support_admin_chat_ids={99})
        with patch.dict(os.environ, {PURCHASE_NOTIFY_SECRET: "99"}):
            self.assertEqual(ns["_purchase_notification_admin_ids"](settings, "db"), set())


class BotRecipientsTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_purchase_paths_target_only_the_secret_list(self):
        from deploy.patch_purchase_notifications import patched
        source = '''
async def show_purchase_page():
    for admin_id in SUPER_ADMIN_IDS:
        await bot.send_message(admin_id, "QR opened")
async def pay_with_points():
    for admin_id in SUPER_ADMIN_IDS:
        await bot.send_message(admin_id, "Points purchase")
async def handle_payment_receipt():
    for admin_id in tuple(ADMIN_IDS):
        await bot.send_message(admin_id, "Receipt")
async def qr_payment_confirm():
    try:
        await bot.send_message(
            CODER_CHAT_ID,
            "Pending request",
        )
    except Exception:
        pass
'''
        send = AsyncMock()
        ns = {"ADMIN_IDS": {1, 2, 3}, "SUPER_ADMIN_IDS": {1, 3}, "CODER_CHAT_ID": 1,
              "bot": SimpleNamespace(send_message=send)}
        exec(compile(patched(source, "bot"), "bot_recipients.py", "exec"), ns)
        for value, expected in (("2", [2]), ("2,99", [2]), ("", []), ("bad", [])):
            with patch.dict(os.environ, {PURCHASE_NOTIFY_SECRET: value}):
                for name in ("show_purchase_page", "pay_with_points", "handle_payment_receipt", "qr_payment_confirm"):
                    send.reset_mock()
                    await ns[name]()
                    self.assertEqual([call.args[0] for call in send.await_args_list], expected)


if __name__ == "__main__":
    unittest.main()
