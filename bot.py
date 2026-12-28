import asyncio
import sqlite3
import datetime
import re
import threading
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

TOKEN = "9032724555:AAFnPOlmdbQoIYVEu5EDw4kRBXUdBrd-aAo"

bot = Bot(TOKEN)
dp = Dispatcher()

conn = sqlite3.connect("finance.db")
cur = conn.cursor()
cur.execute("""
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    amount REAL,
    source TEXT,
    category TEXT,
    date TEXT
)
""")
conn.commit()

pending = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")


def run_dummy_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


def main_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Старт")],
            [KeyboardButton(text="➕ Добавить трату"), KeyboardButton(text="📊 Посмотреть траты")],
            [KeyboardButton(text="За месяц"), KeyboardButton(text="Отмена")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def category_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Продукты"), KeyboardButton(text="Одежда")],
            [KeyboardButton(text="Транспорт"), KeyboardButton(text="Развлечения")],
            [KeyboardButton(text="Кружки"), KeyboardButton(text="Медицина")],
            [KeyboardButton(text="Арина"), KeyboardButton(text="Другое")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def amount_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="+100"), KeyboardButton(text="+500")],
            [KeyboardButton(text="+1000"), KeyboardButton(text="Своя сумма")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def detect_category(text):
    t = text.lower()
    if any(w in t for w in ["prod", "маг", "пятёроч", "пятероч", "лента", "ашан", "вкус", "перекрёсток", "перекресток", "сбермаркет", "самокат", "продукт"]):
        return "Продукты"
    if any(w in t for w in ["одежд", "обув", "zara", "h&m", "wildberries", "ozon", "lamoda", "спортмастер"]):
        return "Одежда"
    if any(w in t for w in ["такси", "яндекс", "uber", "метро", "автобус", "транспорт", "бензин", "азс"]):
        return "Транспорт"
    if any(w in t for w in ["кино", "театр", "кафе", "ресторан", "бар", "игр", "музык", "концерт"]):
        return "Развлечения"
    if any(w in t for w in ["кружок", "кружки", "секция", "спорт", "школа", "доп"]):
        return "Кружки"
    if any(w in t for w in ["аптек", "мед", "клиник", "врач", "больниц", "стоматолог"]):
        return "Медицина"
    if "арина" in t:
        return "Арина"
    return "Другое"


@dp.message(CommandStart())
async def start(m: types.Message):
    await m.answer("Бот-финансы запущен.\nЖми кнопки ниже.", reply_markup=main_kb())


@dp.message()
async def handle_sms(m: types.Message):
    text = (m.text or "").strip()
    if not text:
        return

    low = text.lower()

    if text == "Старт":
        await m.answer("Бот-финансы запущен.\nЖми кнопки ниже.", reply_markup=main_kb())
        return

    if text == "➕ Добавить трату":
        await m.answer("Выбери категорию:", reply_markup=category_kb())
        return

    if text == "⬅ Назад":
        await m.answer("Главное меню:", reply_markup=main_kb())
        return

    if text in ["Продукты", "Одежда", "Транспорт", "Развлечения", "Кружки", "Медицина", "Арина", "Другое"]:
        pending[m.from_user.id] = {"category": text}
        await m.answer(f"Категория: {text}.\nВведи сумму:", reply_markup=amount_kb())
        return

    if text == "📊 Посмотреть траты":
        cur.execute("SELECT amount, source, category, date FROM expenses ORDER BY id DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows:
            await m.answer("Пока нет записей")
        else:
            lines = ["📋 Последние 10 трат:"]
            for amount, source, category, date in rows:
                name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
                lines.append(f"{date[:16]} — {amount} ₽ ({name}, {category})")
            await m.answer("\n".join(lines))
        return

    if text == "За месяц":
        now = datetime.datetime.now()
        cur.execute(
            """SELECT source, category, SUM(amount) FROM expenses
               WHERE strftime('%Y-%m', date)=? GROUP BY source, category
               ORDER BY source, category""",
            (now.strftime("%Y-%m"),),
        )
        rows = cur.fetchall()

        total = 0
        lines = [f"📊 За {now.strftime('%m.%Y')}:"]

        src_names = {
            "card": "безнал",
            "cash": "наличные",
            "transfer": "перевод",
        }

        for src, cat, s in rows:
            total += s
            src_name = src_names.get(src, src)
            lines.append(f"{cat} ({src_name}): {s:.2f} ₽")

        lines.append(f"💰 Итого: {total:.2f} ₽")
        await m.answer("\n".join(lines))
        return

    if text == "Отмена":
        cur.execute("DELETE FROM expenses WHERE id=(SELECT MAX(id) FROM expenses)")
        conn.commit()
        await m.answer("🗑 Последняя запись удалена")
        return

    if text.startswith("+") and text[1:].isdigit():
        amount = float(text[1:])
        cat = pending.get(m.from_user.id, {}).get("category", "Другое")
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (m.from_user.id, m.from_user.username, amount, "cash", cat, datetime.datetime.now().isoformat()),
        )
        conn.commit()
        pending.pop(m.from_user.id, None)
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные, {cat})", reply_markup=main_kb())
        return

    if text == "Своя сумма":
        if m.from_user.id not in pending:
            pending[m.from_user.id] = {"category": "Другое"}
        await m.answer("Введи сумму (только число), например: 450")
        return

    if m.from_user.id in pending:
        match = re.search(r"(\d+(?:[.,]\d+)?)", low)
        if not match:
            await m.answer("Введи просто число, например: 450")
            return
        amount = float(match.group(1).replace(",", "."))
        cat = pending[m.from_user.id].get("category", "Другое")
        pending.pop(m.from_user.id, None)
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (m.from_user.id, m.from_user.username, amount, "cash", cat, datetime.datetime.now().isoformat()),
        )
        conn.commit()
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные, {cat})", reply_markup=main_kb())
        return

    # SMS от банка
    main_part = re.split(r"баланс", low)[0]
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:р|руб|rub|₽)", main_part)
    if not match:
        await m.answer("Не понял сумму.")
        return

    amount = float(match.group(1).replace(",", "."))

    if "нал" in low:
        source = "cash"
    elif "перевод" in low or "сбп" in low or "p2p" in low:
        source = "transfer"
    else:
        source = "card"

    category = detect_category(text)

    cur.execute(
        "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
        (m.from_user.id, m.from_user.username, amount, source, category, datetime.datetime.now().isoformat()),
    )
    conn.commit()

    label = {"card": "Карта", "cash": "Наличные", "transfer": "Перевод"}[source]
    await m.answer(f"✅ Записано: {amount} ₽ ({label}, {category})")


async def main():
    threading.Thread(target=run_dummy_server, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
