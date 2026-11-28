"""Exercise real aiogram filters so admin photos cannot bypass receipt handling."""

from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, Update

from deploy.patch_bot_receipt_overlay import patch_photo_handler
from tests import test_bot_payment_requests as payment_tests


LEGACY_PHOTO_HANDLER = '''@dp.message(F.photo, F.from_user.id.in_(ADMIN_IDS))
async def get_photo(message: Message):
    file_id = message.photo[-1].file_id
    await message.answer(f"ID фото:\\n`{file_id}`", parse_mode="Markdown")
'''


class PhotoRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def dispatch_photo(self, user_id, caption=None):
        dp = Dispatcher()
        ns = payment_tests.PaymentHandlerTests().namespace()
        ns.update(
            dp=dp, F=F, Message=Message, is_admin=lambda uid: uid in {200, 201},
            attach_receipt=Mock(return_value={"id": 12, "subject": "histology", "amount": 300}),
        )
        exec(compile(patch_photo_handler(LEGACY_PHOTO_HANDLER), "photo_handler.py", "exec"), ns)
        handler = payment_tests.load_handler("handle_payment_receipt", ns)
        dp.message.register(handler, F.content_type.in_({"document", "photo"}))
        api = Bot(token="123456789:" + "A" * 35)
        message = Message(
            message_id=55, date=datetime.now(timezone.utc),
            chat={"id": user_id, "type": "private"},
            from_user={"id": user_id, "is_bot": False, "first_name": "Test", "username": "student"},
            photo=[{"file_id": "photo", "file_unique_id": "unique", "width": 100, "height": 100}],
            caption=caption,
        )
        answer = AsyncMock()
        try:
            with patch.object(Message, "answer", answer):
                await dp.feed_update(api, Update(update_id=1, message=message))
        finally:
            await api.session.close()
        return ns, answer

    async def test_admin_and_regular_user_photos_both_deliver_receipts_with_buttons(self):
        for user_id in (101, 200):
            ns, answer = await self.dispatch_photo(user_id)
            self.assertEqual(ns["bot"].send_photo.await_count, 2)
            self.assertEqual(ns["attach_receipt"].call_args.args[1], user_id)
            self.assertNotIn("ID фото", answer.await_args.args[0])
            button = ns["bot"].send_photo.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(button["callback_data"], "admin_receipt_12")

    async def test_photo_with_normal_caption_is_still_a_receipt(self):
        ns, _ = await self.dispatch_photo(200, "Чек за гистологию")
        self.assertEqual(ns["bot"].send_photo.await_count, 2)

    async def test_debug_tool_requires_explicit_caption_and_current_admin_role(self):
        ns, answer = await self.dispatch_photo(200, "/photo_id")
        ns["bot"].send_photo.assert_not_awaited()
        self.assertIn("ID фото", answer.await_args.args[0])
        ns, answer = await self.dispatch_photo(101, "/photo_id")
        ns["bot"].send_photo.assert_not_awaited()
        self.assertNotIn("ID фото", answer.await_args.args[0])

    def test_patch_fails_closed_if_legacy_handler_changes(self):
        with self.assertRaises(ValueError):
            patch_photo_handler("async def get_photo(message): pass")


if __name__ == "__main__":
    unittest.main()
