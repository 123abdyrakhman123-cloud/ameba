import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from access_policy import canonical_access_key
from bot_payment_requests import (
    attach_receipt, grant_paid_access_once, set_receipt_prompt, start_payment_request,
)


ROOT = Path(__file__).resolve().parents[1]


class PaymentRequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "test.db")
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE purchases(user_id INTEGER, subject TEXT, expires_at TEXT, "
                         "PRIMARY KEY(user_id, subject))")

    def tearDown(self):
        self.tmp.cleanup()

    def receipt(self, subject="histology"):
        request = start_payment_request(self.db, 101, subject)
        return attach_receipt(self.db, 101, 555)

    def test_repeated_request_reuses_pending_id_and_canonicalizes_subject(self):
        first = start_payment_request(self.db, 101, "normanat")
        second = start_payment_request(self.db, 101, "normanat_summer")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["subject"], "normanat_summer")
        self.assertEqual(first["amount"], 300)

    def test_receipt_context_survives_new_connections(self):
        request = start_payment_request(self.db, 101, "histology")
        set_receipt_prompt(self.db, request["id"], 77)
        attached = attach_receipt(self.db, 101, 555, 77)
        self.assertEqual(attached["id"], request["id"])
        self.assertEqual(grant_paid_access_once(
            self.db, request_id=request["id"], admin_id=200,
        ), ("granted", 101, "histology"))

    def test_ambiguous_receipt_requires_reply_and_cannot_claim_another_users_prompt(self):
        first = start_payment_request(self.db, 101, "histology")
        second = start_payment_request(self.db, 101, "surgery5")
        set_receipt_prompt(self.db, first["id"], 77)
        set_receipt_prompt(self.db, second["id"], 78)
        self.assertIsNone(attach_receipt(self.db, 101, 555))
        self.assertIsNone(attach_receipt(self.db, 102, 555, 77))
        self.assertIsNone(attach_receipt(self.db, 101, 555, 999))
        self.assertEqual(attach_receipt(self.db, 101, 555, 78)["subject"], "surgery5")

    def test_cannot_approve_request_without_receipt_or_nonexistent_request(self):
        request = start_payment_request(self.db, 101, "histology")
        for request_id in (request["id"], 999):
            self.assertEqual(grant_paid_access_once(self.db, request_id=request_id)[0], "missing")

    def test_parallel_admins_grant_only_once(self):
        request = self.receipt()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(
                lambda admin: grant_paid_access_once(
                    self.db, request_id=request["id"], admin_id=admin,
                )[0], [200, 201],
            ))
        self.assertCountEqual(outcomes, ["granted", "already"])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM purchases").fetchone()[0], 1)
            approved = conn.execute("SELECT approved_by, approved_at FROM bot_payment_requests").fetchone()
            self.assertIn(approved[0], (200, 201))
            self.assertIsNotNone(approved[1])

    def test_existing_access_is_not_counted_as_new_sale(self):
        request = self.receipt("normanat_summer")
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO purchases VALUES (101, 'normanat', NULL)")
        self.assertEqual(grant_paid_access_once(self.db, request_id=request["id"])[0], "already")

    def test_expired_access_can_be_granted_but_same_receipt_cannot_reopen_after_revoke(self):
        request = self.receipt()
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO purchases VALUES (101, 'histology', '2000-01-01')")
        self.assertEqual(grant_paid_access_once(self.db, request_id=request["id"])[0], "granted")
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM purchases")
        self.assertEqual(grant_paid_access_once(self.db, request_id=request["id"])[0], "already")

    def test_legacy_button_also_closes_request_and_is_duplicate_safe(self):
        request = self.receipt()
        self.assertEqual(grant_paid_access_once(self.db, 101, "histology")[0], "granted")
        self.assertEqual(grant_paid_access_once(self.db, request_id=request["id"])[0], "already")


def load_handler(name, namespace):
    # Exercise handlers without starting polling or importing init_db against /data.
    tree = ast.parse((ROOT / "deploy" / "bot_receipt_handlers.py").read_text())
    handler = next(node for node in tree.body if getattr(node, "name", None) == name)
    handler.decorator_list = []
    exec(compile(ast.Module(body=[handler], type_ignores=[]), str(ROOT / "main.py"), "exec"), namespace)
    return namespace[name]


class PaymentHandlerTests(unittest.IsolatedAsyncioTestCase):
    def namespace(self):
        return {
            "Message": object, "CallbackQuery": object,
            "InlineKeyboardButton": lambda **kw: kw,
            "InlineKeyboardMarkup": lambda **kw: kw,
            "DB_PATH": "test.db", "ADMIN_IDS": {200, 201}, "CODER_CHAT_ID": 200,
            "ALL_SUBJECT_KEYS": {"histology"}, "canonical_access_key": canonical_access_key,
            "subject_name": lambda key: "Гистология",
            "_queue_paid_grant_analytics": Mock(),
            "bot": SimpleNamespace(send_photo=AsyncMock(), send_document=AsyncMock(), send_message=AsyncMock()),
        }

    async def test_payment_prompt_is_saved_even_when_admin_notification_fails(self):
        ns = self.namespace()
        ns.update(start_payment_request=Mock(return_value={"id": 12}), set_receipt_prompt=Mock())
        ns["bot"].send_message.side_effect = RuntimeError("blocked")
        handler = load_handler("qr_payment_confirm", ns)
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=101, full_name="[Student]_"),
            data="qr_paid_histology_forever", answer=AsyncMock(),
            message=SimpleNamespace(answer=AsyncMock(return_value=SimpleNamespace(message_id=77))),
        )
        await handler(callback)
        ns["start_payment_request"].assert_called_once_with("test.db", 101, "histology")
        ns["set_receipt_prompt"].assert_called_once_with("test.db", 12, 77)
        callback.answer.assert_awaited_once()

    async def test_receipt_without_context_is_not_forwarded_with_wrong_subject(self):
        ns = self.namespace()
        ns["attach_receipt"] = Mock(return_value=None)
        handler = load_handler("handle_payment_receipt", ns)
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=101, username="student"), message_id=123,
            reply_to_message=None, answer=AsyncMock(),
        )
        await handler(message)
        ns["bot"].send_photo.assert_not_awaited()
        ns["bot"].send_document.assert_not_awaited()
        self.assertIn("Не удалось определить", message.answer.await_args.args[0])

    async def test_receipt_sent_to_all_admins_with_same_compact_button_for_photo_and_pdf(self):
        for media in ("photo", "document"):
            ns = self.namespace()
            ns["attach_receipt"] = Mock(return_value={"id": 12, "subject": "histology", "amount": 300})
            handler = load_handler("handle_payment_receipt", ns)
            message = SimpleNamespace(
                from_user=SimpleNamespace(id=101, username="student", full_name="Student"),
                message_id=123, reply_to_message=None, answer=AsyncMock(),
                document=SimpleNamespace(file_id="pdf") if media == "document" else None,
                photo=[SimpleNamespace(file_id="photo")] if media == "photo" else None,
            )
            await handler(message)
            send = ns["bot"].send_photo if media == "photo" else ns["bot"].send_document
            self.assertEqual(send.await_count, 2)
            for call in send.await_args_list:
                button = call.kwargs["reply_markup"]["inline_keyboard"][0][0]
                self.assertEqual(button["callback_data"], "admin_receipt_12")
                self.assertIn("300", call.kwargs["caption"])

    async def test_no_success_message_when_receipt_delivery_fails(self):
        ns = self.namespace()
        ns["attach_receipt"] = Mock(return_value={"id": 12, "subject": "histology", "amount": 300})
        ns["bot"].send_photo.side_effect = RuntimeError("blocked")
        handler = load_handler("handle_payment_receipt", ns)
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=101, username="student"), message_id=123,
            reply_to_message=None, document=None, photo=[SimpleNamespace(file_id="photo")],
            answer=AsyncMock(),
        )
        await handler(message)
        self.assertIn("Не удалось отправить", message.answer.await_args.args[0])

    async def test_unauthorized_click_cannot_touch_database(self):
        ns = self.namespace()
        ns.update(is_admin=lambda user_id: False, grant_paid_access_once=Mock())
        handler = load_handler("admin_grant_from_notification", ns)
        callback = SimpleNamespace(from_user=SimpleNamespace(id=999), answer=AsyncMock())
        await handler(callback)
        ns["grant_paid_access_once"].assert_not_called()

    async def test_duplicate_click_does_not_award_points_or_notify_buyer(self):
        ns = self.namespace()
        ns.update(is_admin=lambda user_id: True, grant_paid_access_once=Mock(return_value=("already", 101, "histology")), add_points=Mock())
        handler = load_handler("admin_grant_from_notification", ns)
        callback = SimpleNamespace(from_user=SimpleNamespace(id=200), data="admin_receipt_12", answer=AsyncMock())
        await handler(callback)
        ns["add_points"].assert_not_called()
        ns["_queue_paid_grant_analytics"].assert_not_called()
        ns["bot"].send_message.assert_not_awaited()

    async def test_success_notifies_buyer_even_if_admin_message_edit_fails(self):
        ns = self.namespace()
        ns.update(
            is_admin=lambda user_id: True,
            grant_paid_access_once=Mock(return_value=("granted", 101, "histology")),
            add_points=Mock(return_value=False), get_referrer_id=lambda user_id: None,
            POINTS_OWN_PURCHASE=40,
        )
        handler = load_handler("admin_grant_from_notification", ns)
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=200), data="admin_receipt_12", answer=AsyncMock(),
            message=SimpleNamespace(edit_reply_markup=AsyncMock(side_effect=RuntimeError("missing"))),
        )
        await handler(callback)
        self.assertEqual(ns["bot"].send_message.await_args.args[0], 101)
        self.assertEqual(ns["add_points"].call_count, 1)
        ns["_queue_paid_grant_analytics"].assert_called_once_with(101, "histology", "receipt-12")

    async def test_malformed_button_is_rejected(self):
        for data in ("admin_receipt_bad", "admin_receipt_-1", "admin_grant_101_unknown", "admin_grant_bad"):
            ns = self.namespace()
            ns.update(is_admin=lambda user_id: True, grant_paid_access_once=Mock())
            handler = load_handler("admin_grant_from_notification", ns)
            callback = SimpleNamespace(from_user=SimpleNamespace(id=200), data=data, answer=AsyncMock())
            await handler(callback)
            ns["grant_paid_access_once"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
