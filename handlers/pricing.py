"""NORYVIA: клієнтський каталог та попередній калькулятор (UA / PL).

Ціни завантажуються з data/pricing.json, сформованого з прайсу 10.11.2026.
Без зовнішніх залежностей, окрім python-telegram-bot.
"""
import html
import json
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "pricing.json"
DATA = json.loads(DATA_FILE.read_text(encoding="utf-8"))
MARKETS = DATA["markets"]
CURRENCY = {"UA": "грн", "PL": "zł"}
SERVICES = {
    item["id"]: item
    for market in MARKETS.values()
    for item in market["services"]
}
NICHES = {niche["id"]: niche for niche in DATA["niches"]}
NICHES_LIST = list(NICHES.values())


def esc(value) -> str:
    return html.escape(str(value or ""))


def amount(value: int, market: str) -> str:
    return f"{int(value):,}".replace(",", " ") + " " + CURRENCY[market]


def categories(market: str):
    return list(dict.fromkeys(x["category"] for x in MARKETS[market]["services"]))


def kb(rows):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(title, callback_data=data)
         for title, data in row]
        for row in rows
    ])


async def show(update: Update, text: str, rows):
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode="HTML", reply_markup=kb(rows)
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode="HTML", reply_markup=kb(rows)
        )


async def catalog_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await catalog_home(update)


async def calculator_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await calc_home(update)


async def catalog_home(update: Update):
    await show(update,
               "🌐 <b>Каталог послуг NORYVIA</b>\n\n"
               "Оберіть країну, щоб побачити актуальний рекомендований прайс. "
               "Для України та Польщі тарифи незалежні.",
               [[("🇺🇦 Україна · UAH", "cat:market:UA")],
                [("🇵🇱 Польща · PLN", "cat:market:PL")],
                   [("🏠 Головне меню", "nav:home")]])


async def catalog_market(update: Update, market: str):
    if market not in MARKETS:
        return await catalog_home(update)
    rows = [
        [(f"📁 {name}", f"cat:category:{market}:{i}")]
        for i, name in enumerate(categories(market))
    ]
    rows += [[("🏢 Рішення за бізнес-нішами", f"cat:niches:{market}:0")],
             [("⬅️ Обрати країну", "cat:home")],
             [("🏠 Головне меню", "nav:home")]]
    await show(update,
               f"📋 <b>Послуги NORYVIA · {market}</b>\n\n"
               "Оберіть категорію. У картках зазначено рекомендовану "
               "початкову вартість, строки, обсяг робіт та виключення.", rows)


async def catalog_category(update: Update, market: str, category_index: int):
    cats = categories(market)
    if not (0 <= category_index < len(cats)):
        return await catalog_market(update, market)
    cat = cats[category_index]
    items = [x for x in MARKETS[market]["services"] if x["category"] == cat]
    rows = [[(f"{x['name']} · {amount(x['target_price'], market)}", f"cat:service:{x['id']}")]
            for x in items]
    rows += [[("⬅️ Категорії", f"cat:market:{market}")],
             [("🏠 Головне меню", "nav:home")]]
    await show(update,
               f"📁 <b>{esc(cat)}</b>\n\n"
               f"Ринок: {market}. Оберіть послугу, щоб прочитати деталі:", rows)


def service_text(service, market):
    billing = service["billing"]
    period = " / місяць" if billing == "щомісяця" else " / год" if billing == "за годину" else ""
    return (
        f"<b>{esc(service['name'])}</b>\n\n"
        f"💰 Орієнтовний бюджет: <b>{amount(service['target_price'], market)}{period}</b>\n"
        f"⏱ Строк: {esc(service['duration'])}\n"
        f"📌 Формат оплати: {esc(billing)}\n\n"
        f"✅ <b>Що входить:</b>\n{esc(service['included'])}\n\n"
        f"➕ <b>Окремо за потреби:</b>\n{esc(service['excluded'])}\n\n"
        "<i>Остаточна ціна визначається після погодження технічного завдання.</i>"
    )


async def catalog_service(update: Update, service_id: str):
    service = SERVICES.get(service_id)
    if service is None:
        return await catalog_home(update)
    market = service_id[:2].upper()
    cat_index = categories(market).index(service["category"])
    await show(update, service_text(service, market),
               [[("🧮 Розрахувати", f"calc:service:{service_id}")],
                [("⬅️ До списку", f"cat:category:{market}:{cat_index}")],
                [("🏠 Головне меню", "nav:home")]])


async def catalog_niches(update: Update, market: str, page: int):
    per_page = 7
    count = len(NICHES_LIST)
    max_page = (count - 1) // per_page
    page = max(0, min(page, max_page))
    items = NICHES_LIST[page * per_page: (page + 1) * per_page]
    rows = [
        [(f"🏢 {x['name']} · {amount(x['target_prices'][market], market)}",
          f"cat:niche:{market}:{x['id']}")]
        for x in items
    ]
    move = []
    if page > 0:
        move.append(("⬅️ Раніше", f"cat:niches:{market}:{page-1}"))
    if page < max_page:
        move.append(("Далі ➡️", f"cat:niches:{market}:{page+1}"))
    if move:
        rows.append(move)
    rows += [[("⬅️ Категорії", f"cat:market:{market}")]]
    await show(update,
               f"🏢 <b>Готові концепції за нішами · {market}</b>\n\n"
               f"Сторінка {page + 1} з {max_page + 1}. "
               "Це окремі пакети, їх не потрібно додавати до ціни сайту вдруге.", rows)


async def catalog_niche(update: Update, market: str, niche_id: str):
    niche = NICHES.get(niche_id)
    if niche is None:
        return await catalog_niches(update, market, 0)
    price = niche["target_prices"][market]
    text = (
        f"🏢 <b>{esc(niche['name'])}</b>\n\n"
        f"💰 Рекомендований бюджет: <b>{amount(price, market)}</b>\n"
        f"🎨 Демо: {esc(niche['demo'])}\n"
        f"🔎 Статус: {esc(niche['status'])}\n\n"
        f"📋 <b>Концепція:</b> {esc(niche['scope'])}\n\n"
        f"ℹ️ {esc(niche['notes'])}\n\n"
        "<i>Демоконцепція не означає наявність робочих платежів, "
        "CRM або бронювання. Фінальний обсяг уточнюється за брифом.</i>"
    )
    await show(update, text,
               [[("🧮 Розрахувати пакет", f"calc:niche:{market}:{niche_id}")],
                [("⬅️ Усі ніші", f"cat:niches:{market}:0")],
                   [("🏠 Головне меню", "nav:home")]])


async def calc_home(update: Update):
    await show(update,
               "💰 <b>Калькулятор NORYVIA</b>\n\n"
               "Виберіть ринок. Ми покажемо рекомендовані ціни з прайсу "
               "від 10.11.2026, без конвертації UAH ↔ PLN.\n\n"
               "Результат — попередня оцінка, не остаточна оферта.",
               [[("🇺🇦 Україна · UAH", "calc:market:UA")],
                [("🇵🇱 Польща · PLN", "calc:market:PL")],
                   [("🏠 Головне меню", "nav:home")]])


async def calc_market(update: Update, context: ContextTypes.DEFAULT_TYPE, market: str):
    if market not in MARKETS:
        return await calc_home(update)
    context.user_data["noryvia_quote"] = {
        "market": market, "kind": "service", "base": None, "addons": []}
    rows = [[(f"📁 {cat}", f"calc:category:{market}:{i}")]
            for i, cat in enumerate(categories(market))]
    rows += [[("🏢 Пакети за нішами", f"cat:niches:{market}:0")],
             [("⬅️ Вибір країни", "calc:home")]]
    await show(update,
               f"🧮 <b>Калькулятор · {market}</b>\n\n"
               "Оберіть категорію основної послуги:", rows)


async def calc_category(update: Update, market: str, index: int):
    cats = categories(market)
    if not 0 <= index < len(cats):
        return await calc_home(update)
    category = cats[index]
    services = [x for x in MARKETS[market]
                ["services"] if x["category"] == category]
    rows = [[(f"{item['name']} · {amount(item['target_price'], market)}", f"calc:service:{item['id']}")]
            for item in services]
    rows += [[("⬅️ Категорії", f"calc:market:{market}")]]
    await show(update, f"💰 <b>{esc(category)}</b>\n\nОберіть послугу:", rows)


def new_quote(context, market, base, kind="service"):
    context.user_data["noryvia_quote"] = {
        "market": market, "kind": kind, "base": base, "addons": []
    }


def current_quote(context):
    return context.user_data.get("noryvia_quote")


async def calc_service(update: Update, context: ContextTypes.DEFAULT_TYPE, service_id: str):
    service = SERVICES.get(service_id)
    if service is None:
        return await calc_home(update)
    market = service_id[:2].upper()
    new_quote(context, market, service_id)
    return await calc_review(update, context)


async def calc_review(update: Update, context: ContextTypes.DEFAULT_TYPE):
    quote = current_quote(context)
    if not quote or not quote.get("base"):
        return await calc_home(update)
    market = quote["market"]
    if quote["kind"] == "niche":
        niche = NICHES[quote["base"]]
        text = (
            f"🏢 <b>{esc(niche['name'])}</b>\n\n"
            f"Рекомендований бюджет пакета: "
            f"<b>{amount(niche['target_prices'][market], market)}</b>\n\n"
            "Це окрема пропозиція для бізнес-ніші."
        )
        rows = [[("📋 Показати підсумок", "calc:summary")],
                [("⬅️ Інші пакети", f"cat:niches:{market}:0")],
                [("🏠 Головне меню", "nav:home")]]
    else:
        service = SERVICES[quote["base"]]
        text = service_text(service, market)
        rows = []
        if service["category"] == "Вебсайти" and service["billing"] == "разово":
            rows.append([("➕ Обрати додаткові функції", "calc:addons")])
        rows += [[("📋 Показати підсумок", "calc:summary")],
                 [("⬅️ Змінити послугу", f"calc:market:{market}")],
                 [("🏠 Головне меню", "nav:home")]]
        if quote["addons"]:
            text += f"\n\n🧩 Обрано додатків: {len(quote['addons'])}"
    await show(update, text, rows)


def available_addons(market: str):
    return [x for x in MARKETS[market]["services"]
            if x["category"] == "Додатки до сайту"
            or x["name"] == "Інтеграція форми з CRM"]


async def calc_addons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    quote = current_quote(context)
    if not quote or quote.get("kind") != "service" or not quote.get("base"):
        return await calc_home(update)
    service = SERVICES[quote["base"]]
    if service["category"] != "Вебсайти":
        return await calc_review(update, context)
    market = quote["market"]
    rows = []
    for addon in available_addons(market):
        selected = addon["id"] in quote["addons"]
        mark = "✅" if selected else "⬜"
        rows.append([(f"{mark} {addon['name']} · {amount(addon['target_price'], market)}",
                      f"calc:toggle:{addon['id']}")])
    rows += [[("📋 Показати підсумок", "calc:summary")],
             [("⬅️ Назад до проєкту", "calc:review")]]
    await show(update,
               "➕ <b>Додаткові функції</b>\n\n"
               "Натисніть, щоб додати або прибрати опцію.\n\n"
               "<i>Якщо функція вже входить до базового обсягу, "
               "її не потрібно оплачувати вдруге. Це уточнюється під час брифу.</i>", rows)


def summary_text(quote):
    market = quote["market"]
    if quote["kind"] == "niche":
        niche = NICHES[quote["base"]]
        total = int(niche["target_prices"][market])
        lines = [f"🏢 Пакет: {esc(niche['name'])}",
                 f"💰 Бюджет: <b>{amount(total, market)}</b>",
                 f"🎨 Демо: {esc(niche['demo'])}",
                 "📌 Формат: разовий проєкт"]
        billing = "разово"
    else:
        base = SERVICES[quote["base"]]
        billing = base["billing"]
        price = base["target_price"]
        hours = 2 if billing == "за годину" else 1
        total = price * hours
        lines = [f"🔹 {esc(base['name'])}: {amount(price, market)}"
                 + (" / год" if billing == "за годину" else "")]
        if hours == 2:
            lines.append("⏱ Мінімальне замовлення: 2 години")
        for addon_id in quote["addons"] if billing == "разово" else []:
            addon = SERVICES.get(addon_id)
            if addon and addon_id in [x["id"] for x in available_addons(market)]:
                total += addon["target_price"]
                lines.append(
                    f"➕ {esc(addon['name'])}: {amount(addon['target_price'], market)}")
        lines.append(f"\n⏱ Строк основної послуги: {esc(base['duration'])}")
    period = " / місяць" if billing == "щомісяця" else ""
    lines.append(
        f"\n💰 <b>Попередній підсумок: {amount(total, market)}{period}</b>")
    if billing == "разово":
        lines.append(f"💳 Орієнтовний аванс 50%: {amount(total // 2, market)}")
    lines.extend([
        "\n<i>Оцінка з внутрішнього рекомендованого прайсу NORYVIA від 10.11.2026.",
        "Не є остаточним кошторисом. Обсяг, терміни, інтеграції, контент,",
        "зовнішні тарифи й оподаткування уточнюються після брифу.</i>",
    ])
    return "📋 <b>Ваш попередній розрахунок</b>\n\n" + "\n".join(lines)


async def calc_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    quote = current_quote(context)
    if not quote or not quote.get("base"):
        return await calc_home(update)
    rows = [[("📝 Оформити заявку за цим розрахунком", "calc:request")],
            [("📨 Надіслати підсумок у чат", "calc:send")]]
    if quote["kind"] == "service" and SERVICES[quote["base"]]["category"] == "Вебсайти":
        rows.append([("➕ Змінити додаткові функції", "calc:addons")])
    rows += [[("⬅️ Назад", "calc:review")],
             [("🏠 Головне меню", "nav:home")]]
    await show(update, summary_text(quote), rows)


async def pricing_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    parts = data.split(":")

    if data in ("nav:services", "cat:home"):
        return await catalog_home(update)
    if data in ("nav:pricing", "calc:home"):
        return await calc_home(update)
    if parts[0] == "cat":
        return await _catalog_callback(update, parts)
    if parts[0] == "calc":
        return await _calculator_callback(update, context, data, parts)
    await _unknown_pricing_callback(update)


async def _unknown_pricing_callback(update: Update):
    await update.callback_query.message.reply_text(
        "Не вдалося знайти розділ. Натисніть /menu."
    )


async def _catalog_callback(update: Update, parts):
    if len(parts) == 3 and parts[1] == "market":
        return await catalog_market(update, parts[2])
    if len(parts) == 4 and parts[1] == "category":
        return await catalog_category(update, parts[2], int(parts[3]))
    if len(parts) == 3 and parts[1] == "service":
        return await catalog_service(update, parts[2])
    if len(parts) == 4 and parts[1] == "niches":
        return await catalog_niches(update, parts[2], int(parts[3]))
    if len(parts) == 4 and parts[1] == "niche":
        return await catalog_niche(update, parts[2], parts[3])
    await _unknown_pricing_callback(update)


async def _calculator_callback(update: Update, context: ContextTypes.DEFAULT_TYPE, data, parts):
    if len(parts) == 3 and parts[1] == "market":
        return await calc_market(update, context, parts[2])
    if len(parts) == 4 and parts[1] == "category":
        return await calc_category(update, parts[2], int(parts[3]))
    if len(parts) == 3 and parts[1] == "service":
        return await calc_service(update, context, parts[2])
    if len(parts) == 4 and parts[1] == "niche":
        return await _calculator_niche(update, context, parts[2], parts[3])
    if data == "calc:review":
        return await calc_review(update, context)
    if data == "calc:addons":
        return await calc_addons(update, context)
    if len(parts) == 3 and parts[1] == "toggle":
        return await _calculator_toggle(update, context, parts[2])
    if data == "calc:summary":
        return await calc_summary(update, context)
    if data == "calc:send":
        return await _calculator_send(update, context)
    await _unknown_pricing_callback(update)


async def _calculator_niche(update: Update, context: ContextTypes.DEFAULT_TYPE, market, niche_id):
    if niche_id in NICHES and market in MARKETS:
        new_quote(context, market, niche_id, kind="niche")
        return await calc_review(update, context)
    await _unknown_pricing_callback(update)


async def _calculator_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE, addon_id):
    quote = current_quote(context)
    if quote and quote.get("kind") == "service" and quote.get("base") in SERVICES:
        base = SERVICES[quote["base"]]
        valid = {x["id"] for x in available_addons(quote["market"])}
        if base["category"] == "Вебсайти" and addon_id in valid:
            addons = quote["addons"]
            if addon_id in addons:
                addons.remove(addon_id)
            else:
                addons.append(addon_id)
    return await calc_addons(update, context)


async def _calculator_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    quote = current_quote(context)
    if quote and quote.get("base"):
        await update.callback_query.message.reply_text(summary_text(quote), parse_mode="HTML")
