"""NORYVIA Assistant · Stage 4: UA/PL pricing + leads + SQLite admin panel."""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import BotCommand, Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
)

from handlers.menu import start, menu, portfolio, button_handler, get_keyboard
from handlers.pricing import catalog_command, calculator_command, pricing_callback
from handlers.leads import (
    RETENTION_DAYS, admin_callback, admin_command, delete_my_data,
    register_lead_handlers, my_id, privacy_callback,
    backup_command,
    privacy_command,
)
from handlers.storage import DB_FILE, initialize_db, prune_old_leads, backup_leads

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)
TOKEN = os.getenv("BOT_TOKEN", "").strip()

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "📖 Команди NORYVIA:\n\n"
        "/start — Головна\n"
        "/menu — Головне меню\n"
        "/services — Послуги UA/PL\n"
        "/pricing — Калькулятор\n"
        "/request — Залишити заявку\n"
        "/portfolio — Портфоліо\n"
        "/id — Мій Telegram ID\n"
        "/privacy — Обробка даних\n"
        "/delete_my_data — Видалити свої заявки\n"
        "/cancel — Скасувати заповнення заявки\n"
        "/help — Допомога\n\n"
        "Адміністраторам: /admin, /backup\n\n"
        "Ціни попередні, остаточна пропозиція після брифу.",
        reply_markup=get_keyboard("home"),
    )


async def on_ready(application: Application):
    await application.bot.set_my_commands([
        BotCommand("start", "Запустити NORYVIA"),
        BotCommand("menu", "Головне меню"),
        BotCommand("services", "Каталог послуг"),
        BotCommand("pricing", "Розрахунок вартості"),
        BotCommand("request", "Залишити заявку"),
        BotCommand("portfolio", "Наші проєкти"),
        BotCommand("privacy", "Обробка даних"),
        BotCommand("help", "Допомога"),
    ])
    print("✅ NORYVIA Assistant: API, калькулятор і заявки готові!")
    print("🛡 Для адмінпанелі: /id → ADMIN_IDS у .env → /admin")


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN не знайдено у файлі .env")

    # Take an online snapshot BEFORE migrating/cleaning an existing database.
    if DB_FILE.exists():
        snapshot = backup_leads()
        if snapshot:
            print(f"💾 Резервну копію SQLite створено: {snapshot.name}")
    initialize_db()
    deleted = prune_old_leads(RETENTION_DAYS)
    if deleted:
        print(f"🗑 Очищено старих заявок: {deleted}")

    app = (
        Application.builder().token(TOKEN)
        .connect_timeout(20).read_timeout(30)
        .get_updates_connect_timeout(20).get_updates_read_timeout(35)
        .concurrent_updates(False)
        .post_init(on_ready).build()
    )

    # Stage 4.1: explicit per-user form state; no PTBUserWarning.
    # Register lead callbacks before generic pricing/nav callbacks.
    register_lead_handlers(app)

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("services", catalog_command))
    app.add_handler(CommandHandler("pricing", calculator_command))
    app.add_handler(CommandHandler("portfolio", portfolio))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("privacy", privacy_command))
    app.add_handler(CommandHandler("delete_my_data", delete_my_data))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("backup", backup_command))

    app.add_handler(CallbackQueryHandler(
        admin_callback, pattern=r"^adm:",
    ))
    app.add_handler(CallbackQueryHandler(
        privacy_callback, pattern=r"^priv:delete_(?:yes|no)$",
    ))
    app.add_handler(CallbackQueryHandler(
        pricing_callback,
        pattern=r"^(?:cat:|calc:|nav:(?:services|pricing)$)",
    ))
    app.add_handler(CallbackQueryHandler(
        button_handler, pattern=r"^nav:",
    ))

    print("🚀 Запускаємо NORYVIA Assistant (етап 4.1)...")
    # Do not drop pending client messages when the bot restarts.
    app.run_polling(timeout=10, bootstrap_retries=3,
                    drop_pending_updates=False)


if __name__ == "__main__":
    main()
