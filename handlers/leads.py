"""NORYVIA lead intake, admin-only dashboard and privacy commands.

Compatible with python-telegram-bot 22.8. No extra Python packages required.
"""
from __future__ import annotations

import copy
import html
import logging
import os
import re
import uuid

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.ext import (
    CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters,
)

from handlers import storage
from handlers.pricing import summary_text

LOG = logging.getLogger(__name__)
NAME, CONTACT, DESCRIPTION, CONFIRM = range(4)
# Form steps are now tracked explicitly per user instead of using
# ConversationHandler with mixed callback/text updates (PTB warning).
STATUS_TITLE = {
    "new": "🆕 Нова", "in_progress": "🟡 У роботі",
    "done": "✅ Виконана", "closed": "⚫ Закрита",
}
MAX_LEADS_PER_DAY = 5
RETENTION_DAYS = 180


def admins() -> set[int]:
    found = set()
    for item in os.getenv("ADMIN_IDS", "").split(","):
        item = item.strip()
        if item.isdecimal():
            found.add(int(item))
    return found


def is_admin(update: Update) -> bool:
    return (update.effective_chat is not None
            and update.effective_chat.type == ChatType.PRIVATE
            and update.effective_user is not None
            and update.effective_user.id in admins())


def is_private(update: Update) -> bool:
    return update.effective_chat is not None and update.effective_chat.type == ChatType.PRIVATE


def buttons(*rows):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=code)
         for label, code in row]
        for row in rows
    ])


def e(text) -> str:
    return html.escape(str(text or ""))


def trim(text: str, limit: int = 800) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def plain_quote(quote) -> tuple[str | None, str | None]:
    if not isinstance(quote, dict) or not quote.get("base"):
        return None, None
    market = quote.get("market")
    if market not in ("UA", "PL"):
        return None, None
    try:
        marked_up = summary_text(quote)
    except (ValueError, KeyError, TypeError):
        return None, None
    raw = html.unescape(re.sub(r"<[^>]*>", "", marked_up))
    return trim(raw, 2500), market


async def begin_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    if not is_private(update):
        await update.effective_message.reply_text(
            "🔒 Для заявки відкрийте приватний чат із ботом і натисніть /request."
        )
        return

    if storage.count_recent_by_user(update.effective_user.id) >= MAX_LEADS_PER_DAY:
        await update.effective_message.reply_text(
            "⚠️ Ви вже надіслали максимальну кількість заявок за добу (5). "
            "Спробуйте пізніше."
        )
        return

    # Freeze the quote at the beginning of the conversation. Do not expose
    # mutable context.user_data objects or internal pricing minimums.
    quote = (copy.deepcopy(context.user_data.get("noryvia_quote"))
             if update.callback_query and update.callback_query.data == "calc:request"
             else None)
    quote_text, market = plain_quote(quote)
    context.user_data["lead_form"] = {
        "quote_text": quote_text, "quote_market": market,
        "step": NAME, "request_key": uuid.uuid4().hex,
    }
    extra = "\n\n🧮 Ваш поточний розрахунок буде додано до заявки." if quote_text else ""
    await update.effective_message.reply_text(
        "📝 <b>Заявка до NORYVIA</b>\n\n"
        "Крок 1/4. Як до вас звертатися?\n"
        "Напишіть ваше ім'я (2–80 символів)." + extra +
        "\n\nДля скасування: /cancel",
        parse_mode="HTML",
    )
    return NAME


async def receive_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = (update.effective_message.text or "").strip()
    if not 2 <= len(value) <= 80 or "\n" in value:
        await update.message.reply_text("Введіть ім'я від 2 до 80 символів, одним рядком.")
        return NAME
    context.user_data["lead_form"]["client_name"] = value
    context.user_data["lead_form"]["step"] = CONTACT
    form_key = context.user_data["lead_form"]["request_key"]
    kb_rows = []
    if update.effective_user.username:
        kb_rows.append(
            [("✅ Використати мій @username", f"lead:use_telegram:{form_key}")])
    kb_rows.append([("❌ Скасувати", f"lead:cancel:{form_key}")])
    await update.message.reply_text(
        "Крок 2/4. Залиште контакт для відповіді: телефон, email або "
        "Telegram @username.\n\nМожна також натиснути кнопку нижче.",
        reply_markup=buttons(*kb_rows),
    )
    return CONTACT


def valid_contact(value: str) -> bool:
    if not 5 <= len(value) <= 140 or "\n" in value:
        return False
    if value.startswith("@"):
        return bool(re.fullmatch(r"@[A-Za-z0-9_]{5,32}", value))
    if "@" in value:
        return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value))
    digits = sum(ch.isdigit() for ch in value)
    return 7 <= digits <= 16 and all(ch.isdigit() or ch in " +-()." for ch in value)


async def receive_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = (update.message.text or "").strip()
    if not valid_contact(value):
        await update.message.reply_text(
            "Контакт не розпізнано. Напишіть телефон (+380...), email "
            "(name@example.com) або Telegram (@username)."
        )
        return CONTACT
    context.user_data["lead_form"]["contact"] = value
    context.user_data["lead_form"]["step"] = DESCRIPTION
    await update.message.reply_text(
        "Крок 3/4. Опишіть завдання: який бізнес, що потрібно створити, "
        "які функції важливі?\n\nВід 15 до 1500 символів."
    )
    return DESCRIPTION


async def use_telegram_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    username = update.effective_user.username
    if not username:
        await update.effective_message.reply_text("Username не задано. Введіть контакт повідомленням.")
        return CONTACT
    context.user_data["lead_form"]["contact"] = f"@{username}"
    context.user_data["lead_form"]["step"] = DESCRIPTION
    await update.effective_message.reply_text(
        "Крок 3/4. Опишіть свій проєкт (15–1500 символів)."
    )
    return DESCRIPTION


async def receive_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = (update.message.text or "").strip()
    if not 15 <= len(value) <= 1500:
        await update.message.reply_text("Опис має містити 15–1500 символів. Спробуйте ще раз.")
        return DESCRIPTION
    data = context.user_data["lead_form"]
    data["description"] = value
    data["step"] = CONFIRM
    quote_info = (
        "\n🧮 Розрахунок із калькулятора буде прикріплено."
        if data.get("quote_text") else ""
    )
    await update.message.reply_text(
        "Крок 4/4. <b>Перевірте заявку</b>\n\n"
        f"👤 Ім'я: {e(data['client_name'])}\n"
        f"📞 Контакт: {e(data['contact'])}\n"
        f"💬 Проєкт: {e(trim(data['description'], 800))}"
        f"{quote_info}\n\n"
        "🔒 Натискаючи «Надіслати», ви погоджуєтесь передати "
        "NORYVIA свої контактні дані та опис проєкту для відповіді "
        "на заявку. Дані зберігаються в базі бота й доступні "
        "лише адміністраторам. /privacy — деталі.",
        parse_mode="HTML",
        reply_markup=buttons(
            [("✅ Надіслати заявку", f"lead:confirm:{data['request_key']}")],
            [("❌ Скасувати", f"lead:cancel:{data['request_key']}")],
        ),
    )
    return CONFIRM


async def confirm_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    if not is_private(update):
        return
    data = context.user_data.get("lead_form")
    if not data or any(k not in data for k in ("client_name", "contact", "description", "request_key")):
        await update.effective_message.reply_text("Форма завершена. Почніть з /request.")
        return
    if storage.count_recent_by_user(update.effective_user.id) >= MAX_LEADS_PER_DAY:
        await update.effective_message.reply_text("⚠️ Ліміт заявок за 24 години: 5.")
        context.user_data.pop("lead_form", None)
        return

    try:
        storage.prune_old_leads(RETENTION_DAYS)
        lead_id, created = storage.create_lead_once(
            request_key=data["request_key"],
            user_id=update.effective_user.id,
            username=update.effective_user.username,
            telegram_name=update.effective_user.full_name,
            client_name=data["client_name"],
            contact=data["contact"],
            description=data["description"],
            quote_text=data.get("quote_text"),
            quote_market=data.get("quote_market"),
        )
    except Exception:
        LOG.exception("Failed to persist a lead")
        await update.effective_message.reply_text(
            "⚠️ Не вдалося зберегти заявку. Спробуйте пізніше."
        )
        return CONFIRM

    context.user_data.pop("lead_form", None)
    try:
        await update.callback_query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    await update.effective_message.reply_text(
        f"✅ <b>Заявку №{lead_id} отримано!</b>\n\n"
        "Команда NORYVIA зможе зв'язатися з вами за вказаним контактом.\n"
        "Щоб повернутися до головного меню: /menu",
        parse_mode="HTML",
    )

    # A retry for the same confirmation must not notify admins a second time.
    if not created:
        return

    await _notify_lead_admins(context, lead_id)
    return


async def _notify_lead_admins(context: ContextTypes.DEFAULT_TYPE, lead_id: int):
    record = storage.get_lead(lead_id)
    for admin_id in admins():
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=format_admin_lead(record, compact=True),
                parse_mode="HTML",
                reply_markup=buttons(
                    [("📋 Переглянути заявку", f"adm:view:{lead_id}")]
                ),
            )
        except Exception as exc:
            # E.g. admin has not pressed Start in the bot yet.
            LOG.warning("Admin notification failed for lead %s: %s",
                        lead_id, type(exc).__name__)


async def cancel_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
        try:
            await update.callback_query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
    context.user_data.pop("lead_form", None)
    await update.effective_message.reply_text("Заявку скасовано. Головне меню: /menu")
    return


async def expired_lead_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer(
        "Ця форма вже завершена. Введіть /request для нової.", show_alert=True
    )


async def lead_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Dispatch non-command text only while a form is active."""
    if not is_private(update):
        return
    form = context.user_data.get("lead_form")
    if not form:
        return
    step = form.get("step")
    if step == NAME:
        await receive_name(update, context)
    elif step == CONTACT:
        await receive_contact(update, context)
    elif step == DESCRIPTION:
        await receive_description(update, context)
    elif step == CONFIRM:
        await update.message.reply_text(
            "Для завершення натисніть «✅ Надіслати заявку» "
            "у попередньому повідомленні або введіть /cancel."
        )


async def lead_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    form = context.user_data.get("lead_form")
    code = update.callback_query.data or ""
    parts = code.split(":", 2)
    if (not form or len(parts) != 3
            or parts[2] != form.get("request_key")):
        return await expired_lead_callback(update, context)
    action = parts[1]
    if action == "cancel":
        return await cancel_request(update, context)
    if action == "use_telegram" and form.get("step") == CONTACT:
        return await use_telegram_contact(update, context)
    if action == "confirm" and form.get("step") == CONFIRM:
        return await confirm_request(update, context)
    return await expired_lead_callback(update, context)


async def guard_navigation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """A navigation click ends any in-progress form, except starting a new one."""
    if update.callback_query.data not in ("nav:request", "calc:request"):
        context.user_data.pop("lead_form", None)


async def guard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Leaving the form with another bot command cancels the draft."""
    command = (update.effective_message.text or "").split()[
        0].lower().split("@")[0]
    if command not in ("/request", "/cancel"):
        context.user_data.pop("lead_form", None)


def register_lead_handlers(application):
    """Register entry, text, and button handlers without ConversationHandler.

    No per_message PTB warning: form state is explicit in user_data.
    The application uses concurrent_updates(False) for sequential handling.
    """
    application.add_handler(CallbackQueryHandler(
        guard_navigation, pattern=r"^(?:nav:|calc:|cat:)",
    ), group=-1)
    application.add_handler(MessageHandler(
        filters.COMMAND, guard_command), group=-1)

    # Register before any generic nav or pricing callbacks.
    application.add_handler(CommandHandler("request", begin_request))
    application.add_handler(CommandHandler("cancel", cancel_request))
    application.add_handler(CallbackQueryHandler(
        begin_request, pattern=r"^(?:nav:request|calc:request)$"
    ))
    application.add_handler(CallbackQueryHandler(
        lead_button, pattern=r"^lead:"))
    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
        lead_text,
    ))


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        f"🆔 Ваш Telegram ID: <code>{update.effective_user.id}</code>\n"
        "Для налаштування адмінпанелі додайте це число в ADMIN_IDS у .env.",
        parse_mode="HTML",
    )


async def privacy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "🔐 <b>Дані заявок NORYVIA</b>\n\n"
        "Для обробки звернення зберігаються: Telegram ID, ім'я, "
        "username (якщо є), контакт, опис проєкту та розрахунок "
        "(якщо він є). Дані записуються в локальну SQLite-базу "
        "й передаються адміністраторам бота лише для зв'язку "
        "та ведення заявки.\n\n"
        "Записи старше 180 днів очищуються під час запуску бота "
        "і при створенні нових заявок. Резервні копії SQLite "
        "зберігаються на пристрої адміністратора до 7 днів, "
        "та очищуються під час видалення ваших заявок.\n\n"
        "Видалити всі свої заявки: /delete_my_data.\n"
        "Перед публічним запуском агентству потрібно опублікувати "
        "повну політику конфіденційності та контакти відповідальної особи.",
        parse_mode="HTML",
    )


async def delete_my_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_private(update):
        await update.effective_message.reply_text("Напишіть цю команду в приватному чаті з ботом.")
        return
    total = storage.count_user_leads(update.effective_user.id)
    await update.effective_message.reply_text(
        f"🗑 У базі знайдено ваших заявок: {total}.\n"
        "Видалити їх без можливості відновлення?",
        reply_markup=buttons(
            [("Так, видалити", "priv:delete_yes")],
            [("Ні", "priv:delete_no")],
        ),
    )


async def privacy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    if not is_private(update):
        return
    if update.callback_query.data == "priv:delete_yes":
        n = storage.delete_user_leads(update.effective_user.id)
        try:
            cleaned = storage.scrub_user_from_backups(update.effective_user.id)
            note = f"Перевірено локальних резервних копій: {cleaned}. "
        except Exception:
            LOG.exception("Unable to scrub all local backups after deletion")
            note = ("⚠️ Не всі локальні резервні копії вдалося очистити. "
                    "Зверніться до адміністратора для завершення видалення. ")
        await update.callback_query.edit_message_text(
            f"✅ Видалено ваших заявок з основної бази: {n}.\n"
            + note
            + "Ця дія не відкликає повідомлення, які адміністратори "
              "вже отримали в Telegram, та зовнішні копії даних."
        )
    else:
        await update.callback_query.edit_message_text("Видалення скасовано.")


def format_admin_lead(row, compact: bool = False) -> str:
    if row is None:
        return "Заявку не знайдено."
    parts = [
        f"📝 <b>Заявка №{row['id']}</b> · {STATUS_TITLE[row['status']]}",
        f"🕒 {e(row['created_at'])} UTC",
        f"👤 {e(row['client_name'])}",
        f"📞 {e(row['contact'])}",
        f"📨 Telegram: @{e(row['username'])}" if row['username'] else f"📨 Telegram ID: {row['user_id']}",
        f"💬 {e(trim(row['description'], 650 if compact else 1400))}",
    ]
    if row["quote_text"]:
        parts.append(
            f"🧮 Розрахунок:\n{e(trim(row['quote_text'], 600 if compact else 1600))}")
    return "\n".join(parts)[:3900]


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        if is_private(update) and not admins():
            await update.effective_message.reply_text(
                "Адмінпанель ще не налаштована. Введіть /id і додайте "
                "свій Telegram ID у ADMIN_IDS файлу .env."
            )
        else:
            await update.effective_message.reply_text("⛔ Немає доступу до адмінпанелі.")
        return
    await show_admin_home(update)


async def backup_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Create a private, local SQLite snapshot (not sent through Telegram)."""
    if not is_admin(update):
        await update.effective_message.reply_text("⛔ Немає доступу.")
        return
    try:
        path = storage.backup_leads()
        if path is None:
            message = "База заявок не знайдена."
        else:
            message = f"✅ Резервну копію створено: {path.name}\nЗберігається локально в папці backups/."
    except Exception:
        LOG.exception("Database backup failed")
        message = "⚠️ Не вдалося створити резервну копію. Перевірте журнал PyCharm."
    await update.effective_message.reply_text(message)


async def admin_show(update: Update, text: str, rows):
    markup = buttons(*rows)
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode="HTML", reply_markup=markup
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode="HTML", reply_markup=markup
        )


async def show_admin_home(update: Update):
    counts = storage.status_counts()
    all_count = sum(counts.values())
    await admin_show(update,
                     "🛡 <b>NORYVIA · Адмінпанель</b>\n\n"
                     f"📋 Усього заявок: <b>{all_count}</b>\n"
                     f"🆕 Нові: {counts['new']}\n"
                     f"🟡 У роботі: {counts['in_progress']}\n"
                     f"✅ Виконані: {counts['done']}\n"
                     f"⚫ Закриті: {counts['closed']}\n\n"
                     "Доступ дозволений лише Telegram ID з ADMIN_IDS.",
                     [[("📋 Усі заявки", "adm:list:all:0")],
                         [("🆕 Нові", "adm:list:new:0"),
                          ("🟡 У роботі", "adm:list:in_progress:0")],
                         [("✅ Виконані", "adm:list:done:0"), ("⚫ Закриті", "adm:list:closed:0")]],
                     )


async def show_admin_list(update: Update, status: str, page: int):
    if status not in ("all", *storage.STATUSES):
        status = "all"
    page = min(max(0, page), 999999)
    rows, count = storage.list_leads(status, page)
    last_page = max(0, (count - 1) // 6)
    if page > last_page:
        page = last_page
        rows, count = storage.list_leads(status, page)
    labels = []
    for row in rows:
        labels.append([(
            f"№{row['id']} {STATUS_TITLE[row['status']]} · {trim(row['client_name'], 16)}",
            f"adm:view:{row['id']}",
        )])
    nav = []
    if page > 0:
        nav.append(("⬅️", f"adm:list:{status}:{page - 1}"))
    if page < last_page:
        nav.append(("➡️", f"adm:list:{status}:{page + 1}"))
    if nav:
        labels.append(nav)
    labels.append([("🛡 Адмінпанель", "adm:home")])
    await admin_show(update,
                     f"📋 <b>Заявки: {e(status)}</b>\n"
                     f"Усього: {count} · Сторінка {page + 1}/{last_page + 1}", labels)


async def show_admin_detail(update: Update, lead_id: int):
    row = storage.get_lead(lead_id)
    if row is None:
        return await show_admin_home(update)
    action_rows = [
        [("🆕 Нова", f"adm:set:{lead_id}:new"),
         ("🟡 У роботі", f"adm:set:{lead_id}:in_progress")],
        [("✅ Виконана", f"adm:set:{lead_id}:done"),
         ("⚫ Закрита", f"adm:set:{lead_id}:closed")],
        [("⬅️ Усі заявки", "adm:list:all:0")],
    ]
    await admin_show(update, format_admin_lead(row), action_rows)


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update):
        await query.answer("Немає доступу", show_alert=True)
        return
    await query.answer()
    data = query.data or ""
    parts = data.split(":")
    try:
        if data == "adm:home":
            return await show_admin_home(update)
        if len(parts) == 4 and parts[1] == "list":
            return await show_admin_list(update, parts[2], int(parts[3]))
        if len(parts) == 3 and parts[1] == "view":
            return await show_admin_detail(update, int(parts[2]))
        if len(parts) == 4 and parts[1] == "set" and parts[3] in storage.STATUSES:
            lead_id = int(parts[2])
            record = storage.get_lead(lead_id)
            if record is None:
                return await show_admin_home(update)
            if record["status"] == parts[3]:
                return  # no redundant Telegram edit
            storage.update_status(lead_id, parts[3])
            return await show_admin_detail(update, lead_id)
    except (ValueError, IndexError):
        pass
    await query.message.reply_text("Невідома команда адмінпанелі. Натисніть /admin.")
