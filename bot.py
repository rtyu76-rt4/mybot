import asyncio
import sqlite3
import datetime
import re
import threading
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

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

pending_amount = {}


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
            [KeyboardButton(text="➕ Добавить трату"), KeyboardButton(text="📊 Посмотреть траты")],
            [KeyboardButton(text="За месяц"), KeyboardButton(text="Отмена")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def add_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="+100"), KeyboardButton(text="+500")],
            [KeyboardButton(text="+1000"), KeyboardButton(text="Своя сумма")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


@dp.message(CommandStart())
async def start(m: types.Message):
    await m.answer("Бот-финансы запущен.\nЖми кнопки ниже.", reply_markup=main_kb())


@dp.message()
async def handle_sms(m: types.Message):
    text = (m.text or "").strip()
    if not text:
        return

    low = text.lower()

    # кнопки главного меню
    if text == "➕ Добавить трату":
        await m.answer("Выбери сумму:", reply_markup=add_kb())
        return

    if text == "⬅ Назад":
        await m.answer("Главное меню:", reply_markup=main_kb())
        return

    if text == "📊 Посмотреть траты":
        cur.execute("SELECT amount, source, date FROM expenses ORDER BY id DESC LIMIT 5")
        rows = cur.fetchall()
        if not rows:
            await m.answer("Пока нет записей")
        else:
            lines = ["📋 Последние 5 трат:"]
            for amount, source, date in rows:
                name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
                lines.append(f"{date[:16]} — {amount} ₽ ({name})")
            await m.answer("\n".join(lines))
        return

    if text == "За месяц":
        now = datetime.datetime.now()
        cur.execute(
            """SELECT source, SUM(amount) FROM expenses
               WHERE strftime('%Y-%m', date)=? GROUP BY source""",
            (now.strftime("%Y-%m"),),
        )
        rows = cur.fetchall()
        total = sum(r[1] for r in rows)
        lines = [f"📊 За {now.strftime('%m.%Y')}:"]
        for src, s in rows:
            name = {"card": "Карта", "cash": "Наличные", "transfer": "Переводы"}.get(src, src)
            lines.append(f"{name}: {s:.2f} ₽")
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
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (
                m.from_user.id,
                m.from_user.username,
                amount,
                "cash",
                "общее",
                datetime.datetime.now().isoformat(),
            ),
        )
        conn.commit()
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные)")
        return

    if text == "Своя сумма":
        pending_amount[m.from_user.id] = True
        await m.answer("Введи сумму (только число), например: 450")
        return

    # ждём сумму для "Своя сумма"
    if m.from_user.id in pending_amount:
        match = re.search(r"(\d+(?:[.,]\d+)?)", low)
        if not match:
            await m.answer("Введи просто число, например: 450")
            return
        amount = float(match.group(1).replace(",", "."))
        pending_amount.pop(m.from_user.id, None)
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (
                m.from_user.id,
                m.from_user.username,
                amount,
                "cash",
                "общее",
                datetime.datetime.now().isoformat(),
            ),
        )
        conn.commit()
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные)")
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

    cur.execute(
        "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
        (
            m.from_user.id,
            m.from_user.username,
            amount,
            source,
            "общее",
            datetime.datetime.now().isoformat(),
        ),
    )
    conn.commit()

    label = {"card": "Карта", "cash": "Наличные", "transfer": "Перевод"}[source]
    await m.answer(f"✅ Записано: {amount} ₽ ({label})")


async def main():
    threading.Thread(target=run_dummy_server, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
