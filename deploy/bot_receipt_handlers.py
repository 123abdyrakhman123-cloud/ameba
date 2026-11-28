@dp.callback_query(lambda c: c.data and c.data.startswith("admin_receipt_"))
@dp.callback_query(lambda c: c.data and c.data.startswith("admin_grant_") and not c.data.startswith("admin_grant_points_"))
async def admin_grant_from_notification(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет прав!", show_alert=True)
        return
    try:
        if callback.data.startswith("admin_receipt_"):
            request_id = int(callback.data.removeprefix("admin_receipt_"))
            if request_id <= 0:
                raise ValueError("Invalid request")
            outcome, target_user_id, subject = grant_paid_access_once(
                DB_PATH, request_id=request_id, admin_id=callback.from_user.id,
            )
        else:
            target_id, subject = callback.data.removeprefix("admin_grant_").split("_", 1)
            target_user_id = int(target_id)
            subject = canonical_access_key(subject)
            valid_subjects = {canonical_access_key(key) for key in ALL_SUBJECT_KEYS} | {"gak"}
            if target_user_id <= 0 or subject not in valid_subjects:
                raise ValueError("Invalid purchase")
            outcome, target_user_id, subject = grant_paid_access_once(
                DB_PATH, target_user_id, subject, admin_id=callback.from_user.id,
            )
    except (ValueError, TypeError):
        await callback.answer("Некорректная заявка.", show_alert=True)
        return
    if outcome == "missing":
        await callback.answer("Заявка с чеком не найдена.", show_alert=True)
        return
    if outcome == "already":
        await callback.answer("Доступ уже выдан. Повторная выдача не нужна.", show_alert=True)
        return

    event_id = (
        f"receipt-{request_id}" if callback.data.startswith("admin_receipt_")
        else f"qr-{callback.message.chat.id}-{callback.message.message_id}"
    )
    _queue_paid_grant_analytics(target_user_id, subject, event_id)

    subj_name = subject_name(subject)

    await callback.answer("✅ Доступ выдан!")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            f"Доступ к {subj_name} выдан пользователю {target_user_id}.",
        )
    except Exception as exc:
        print(f"[RECEIPT] Unable to update admin message: {exc}")

    # ── БАЛЛЫ за покупку ──
    # +40 баллов покупателю
    own_purchase_awarded = add_points(target_user_id, POINTS_OWN_PURCHASE, "own_purchase", subject=subject)

    # Проверяем реферера
    referrer_id = get_referrer_id(target_user_id)
    if referrer_id:
        conn = db_conn()
        c = conn.cursor()
        c.execute(
            "SELECT purchase_bonus_paid FROM referrals WHERE referrer_id=? AND referee_id=?",
            (referrer_id, target_user_id)
        )
        ref_row = c.fetchone()
        c.execute("SELECT referral_count FROM users WHERE user_id=?", (referrer_id,))
        rc_row = c.fetchone()
        ref_count = rc_row[0] if rc_row else 0
        conn.close()

        if ref_row and ref_row[0] == 0:
            old_name, _, _ = get_referral_level(ref_count)
            _, referrer_bonus, _ = get_referral_level(ref_count)
            referrer_awarded = add_points(
                referrer_id, referrer_bonus, "referral_purchase",
                related_user_id=target_user_id, subject=subject,
            )
            conn = db_conn()
            c = conn.cursor()
            c.execute("UPDATE users SET referral_count = referral_count + 1 WHERE user_id=?", (referrer_id,))
            c.execute("UPDATE referrals SET purchase_bonus_paid=1 WHERE referrer_id=? AND referee_id=?",
                      (referrer_id, target_user_id))
            conn.commit()
            conn.close()

            new_name, _, new_limit = get_referral_level(ref_count + 1)
            level_up_text = ""
            if new_name != old_name:
                level_up_text = f"\n\n🎊 Поздравляем! Новый уровень: {new_name}\nЛимит списания: {new_limit} баллов"
            if referrer_awarded:
                try:
                    await bot.send_message(
                        referrer_id,
                        f"🎉 Ваш реферал купил предмет {subj_name}!\n"
                        f"Вам начислено +{referrer_bonus} баллов.{level_up_text}"
                    )
                except Exception:
                    pass

    # Уведомляем покупателя
    try:
        await bot.send_message(
            target_user_id,
            f"🎉 Вам открыт доступ к {subj_name}!\n\n"
            f"Теперь вы можете проходить тесты и экзамены без ограничений!\n\n"
            f"{f'💎 За покупку вам начислено +{POINTS_OWN_PURCHASE} баллов!' if own_purchase_awarded else 'Начисление новых баллов временно отключено.'}\n"
            f"Нажми «💎 Мой баланс» чтобы проверить.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="▶️ Начать тесты", callback_data="show_faculties")]
            ])
        )
    except Exception:
        pass


@dp.callback_query(lambda c: c.data.startswith("qr_paid_"))
async def qr_payment_confirm(callback: CallbackQuery):
    try:
        subject, period = callback.data.removeprefix("qr_paid_").rsplit("_", 1)
    except ValueError:
        await callback.answer("Некорректная заявка.", show_alert=True)
        return
    subject = canonical_access_key(subject)
    if subject not in {canonical_access_key(key) for key in ALL_SUBJECT_KEYS} | {"gak"}:
        await callback.answer("Предмет не найден.", show_alert=True)
        return
    user_id = callback.from_user.id
    request = start_payment_request(DB_PATH, user_id, subject)
    product_name = "ГАК — все разделы" if subject == "gak" else subject_name(subject)
    prompt = await callback.message.answer(
        f"Заявка №{request['id']}: {product_name}.\n"
        "Отправьте квитанцию ответом на это сообщение. "
        "Администратор проверит оплату и откроет доступ."
    )
    set_receipt_prompt(DB_PATH, request["id"], prompt.message_id)
    try:
        await bot.send_message(
            CODER_CHAT_ID,
            f"Новый запрос №{request['id']}: {callback.from_user.full_name} (ID: {user_id})\n"
            f"Предмет: {product_name}\nОжидается квитанция.",
        )
    except Exception as exc:
        print(f"[RECEIPT] Unable to notify about pending request: {exc}")
    await callback.answer("Ожидайте подтверждения администратора.")


@dp.message(F.content_type.in_({"document", "photo"}))
async def handle_payment_receipt(message: Message):
    user_id = message.from_user.id
    sender = f"@{message.from_user.username}" if message.from_user.username else message.from_user.full_name
    request = attach_receipt(
        DB_PATH, user_id, message.message_id,
        message.reply_to_message.message_id if message.reply_to_message else None,
    )
    if not request:
        await message.answer(
            "Не удалось определить предмет для квитанции. Откройте нужный предмет, "
            "нажмите «Купить доступ» → «Я оплатил» и отправьте чек ответом "
            "на сообщение с номером заявки."
        )
        return
    product_name = subject_name(request["subject"])
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="✅ Предоставить доступ",
            callback_data=f"admin_receipt_{request['id']}",
        ),
    ]])
    caption = (
        f"Квитанция · заявка №{request['id']}\n"
        f"Пользователь: {sender}\nTelegram ID: {user_id}\n"
        f"Предмет: {product_name}\nСумма: {request['amount']} сом\n\n"
        "Проверьте чек перед выдачей доступа."
    )
    delivered = 0
    for admin_id in tuple(ADMIN_IDS):
        try:
            if message.document:
                await bot.send_document(
                    admin_id, message.document.file_id, caption=caption, reply_markup=markup,
                )
            else:
                await bot.send_photo(
                    admin_id, message.photo[-1].file_id, caption=caption, reply_markup=markup,
                )
            delivered += 1
        except Exception as exc:
            print(f"[RECEIPT] Delivery failed for admin {admin_id}: {exc}")
    if delivered:
        await message.answer("Заявка отправлена. После проверки оплаты мы откроем доступ.")
    else:
        await message.answer("Не удалось отправить квитанцию. Попробуйте ещё раз или напишите @Ameba_admin.")

