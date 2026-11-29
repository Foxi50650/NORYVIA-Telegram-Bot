
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import ContextTypes

SCREENS = {
    "home": (
        "✦ <b>NORYVIA — AI & Web Agency</b>\n\n"
        "Створюємо цифрові рішення, які "
        "допомагають бізнесу зростати.\n\n"
        "🌐 Вебсайти та e-commerce\n"
        "🤖 AI-асистенти та чатботи\n"
        "⚙️ Автоматизація та CRM\n\n"
        "Оберіть, що вас цікавить:"
    ),

    "services": (
        "🌐 <b>Послуги NORYVIA</b>\n\n"
        "Ми розробляємо цифрові продукти "
        "під потреби вашого бізнесу.\n\n"
        "Оберіть категорію:"
    ),

    "websites": (
        "🌐 <b>Розробка вебсайтів</b>\n\n"
        "• Landing pages\n"
        "• Корпоративні сайти\n"
        "• Індивідуальний UX/UI дизайн\n"
        "• Адаптивна верстка\n"
        "• SEO-основа та оптимізація\n\n"
        "Рішення для презентації бізнесу "
        "та залучення клієнтів."
    ),

    "shops": (
        "🛍 <b>Інтернет-магазини</b>\n\n"
        "• Каталог товарів\n"
        "• Пошук та фільтри\n"
        "• Кошик і оформлення замовлень\n"
        "• Інтеграції оплати\n"
        "• Управління замовленнями\n\n"
        "Функціональність визначається "
        "потребами вашого бізнесу."
    ),

    "ai_tools": (
        "🤖 <b>AI-рішення</b>\n\n"
        "• AI-чатботи\n"
        "• Інтелектуальні асистенти\n"
        "• Автоматичні відповіді клієнтам\n"
        "• Обробка звернень\n"
        "• Інтеграція AI у бізнес-процеси\n\n"
        "Допомагаємо автоматизувати "
        "повторювані завдання."
    ),

    "automation": (
        "⚙️ <b>Автоматизація та CRM</b>\n\n"
        "• CRM-системи\n"
        "• Автоматизація заявок\n"
        "• Інтеграція бізнес-сервісів\n"
        "• Управління клієнтськими даними\n"
        "• Автоматизація робочих процесів\n\n"
        "Менше ручної роботи — "
        "більше часу на розвиток."
    ),

    "portfolio": (
        "🖼 <b>Наші проєкти</b>\n\n"
        "✨ <b>VELORA — Beauty Atelier</b>\n"
        "Демонстраційний сайт преміального "
        "салону краси.\n\n"
        "Незабаром тут з'являться "
        "картки проєктів, зображення "
        "та посилання на демоверсії."
    ),

    "pricing": (
        "💰 <b>Розрахунок вартості</b>\n\n"
        "Ми готуємо інтерактивний "
        "калькулятор проєктів.\n\n"
        "Ви зможете обрати послугу, "
        "функціональність і отримати "
        "попередню оцінку вартості.\n\n"
        "🔧 Функція в розробці."
    ),

    "request": (
        "📝 <b>Залишити заявку</b>\n\n"
        "Незабаром тут можна буде "
        "описати свій проєкт, залишити "
        "контакти та надіслати запит "
        "команді NORYVIA.\n\n"
        "🔧 Функція в розробці."
    ),

    "ai": (
        "🤖 <b>NORYVIA AI Consultant</b>\n\n"
        "Майбутній AI-консультант "
        "допомагатиме обирати цифрові "
        "рішення для вашого бізнесу.\n\n"
        "🔧 AI-модуль поки не підключений."
    ),

    "contacts": (
        "📞 <b>Контакти NORYVIA</b>\n\n"
        "Тут з'являться перевірені "
        "контакти агентства, посилання "
        "на сайт та соціальні мережі.\n\n"
        "🔧 Розділ наповнюється."
    ),
}

BUTTONS = {
    "home": [
        [
            ("🌐 Послуги", "services"),
            ("🖼 Портфоліо", "portfolio"),
        ],
        [
            ("💰 Розрахунок", "pricing"),
            ("📝 Заявка", "request"),
        ],
        [
            ("🤖 AI-консультант", "ai"),
            ("📞 Контакти", "contacts"),
        ],
    ],

    "services": [
        [
            ("🌐 Вебсайти", "websites"),
            ("🛍 Магазини", "shops"),
        ],
        [
            ("🤖 AI-рішення", "ai_tools"),
            ("⚙️ CRM", "automation"),
        ],
        [
            ("⬅️ Головне меню", "home"),
        ],
    ],
}

for page in SCREENS:
    if page in BUTTONS:
        continue

    parent = "services" if page in (
        "websites",
        "shops",
        "ai_tools",
        "automation",
    ) else "home"

    BUTTONS[page] = [
        [("⬅️ Назад", parent)],
        [("🏠 Головне меню", "home")],
    ]


def get_keyboard(page: str):
    rows = []

    for row in BUTTONS[page]:
        buttons = []

        for title, target in row:
            buttons.append(
                InlineKeyboardButton(
                    text=title,
                    callback_data=f"nav:{target}",
                )
            )

        rows.append(buttons)

    return InlineKeyboardMarkup(rows)


async def show_page(
    update: Update,
    page: str,
):
    await update.effective_message.reply_text(
        SCREENS[page],
        parse_mode="HTML",
        reply_markup=get_keyboard(page),
    )


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await show_page(update, "home")


async def menu(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await show_page(update, "home")


async def services(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await show_page(update, "services")


async def portfolio(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await show_page(update, "portfolio")


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = (
        "📖 <b>Команди NORYVIA</b>\n\n"
        "/start — Запустити бота\n"
        "/menu — Головне меню\n"
        "/services — Наші послуги\n"
        "/portfolio — Портфоліо\n"
        "/help — Допомога"
    )

    await update.message.reply_text(
        text,
        parse_mode="HTML",
        reply_markup=get_keyboard("home"),
    )


async def button_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    page = query.data.removeprefix("nav:")

    if page not in SCREENS:
        return

    await query.edit_message_text(
        text=SCREENS[page],
        parse_mode="HTML",
        reply_markup=get_keyboard(page),
    )
