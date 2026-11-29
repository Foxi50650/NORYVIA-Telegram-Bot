
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    print("❌ Токен не знайдено!")
else:
    print("🔄 Перевіряємо Telegram Bot API...")

    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{TOKEN}/getMe",
            timeout=30
        )

        data = response.json()

        print("HTTP статус:", response.status_code)

        if data.get("ok"):
            print("✅ Бот успішно підключений!")
            print("🤖 Назва:", data["result"]["first_name"])
            print("🔗 Username:", data["result"]["username"])
        else:
            print("❌ Telegram API:", data.get("description"))

    except httpx.RequestError as error:
        print("❌ Помилка мережі:", type(error).__name__)
    except ValueError:
        print("❌ Сервер повернув неочікувану відповідь")
