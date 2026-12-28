import asyncio
import sqlite3
import datetime
import re
import threading
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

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
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕ Добавить трату", callback_data="menu_add"),
            InlineKeyboardButton(text="📊 Посмотреть траты", callback_data="menu_view"),
        ],
        [
            InlineKeyboardButton(text="За месяц", callback_data="month"),
            InlineKeyboardButton(text="Отмена", callback_data="undo"),
        ],
    ])


def add_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="+100", callback_data="add_100"),
            InlineKeyboardButton(text="+500", callback_data="add_500"),
        ],
        [
            InlineKeyboardButton(text="+1000", callback_data="add_1000"),
            InlineKeyboardButton(text="Своя сумма", callback_data="add_custom"),
        ],
        [
            InlineKeyboardButton(text="⬅ Назад", callback_data="back"),
        ],
    ])


@dp.message(CommandStart())
async def start(m: types.Message):
    await m.answer("Бот-финансы запущен.\nЖми кнопки ниже.", reply_markup=main_kb())


@dp.message()
async def handle_sms(m: types.Message):
    text = (m.text or "").strip()
    if not text:
        return

    low = text.lower()

    # если ждём сумму для "Своя сумма"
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

    # иначе SMS от банка
    main_part = re.split(r"баланс", low)[0]
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:р|руб|rub|₽)", main_part)
    if not match:
        await m.answer("Не понял сумму. Напиши, например: «450» или пришли SMS от банка")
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


@dp.callback_query()
async def cb(c: types.CallbackQuery):
    d = c.data

    if d == "menu_add":
        await c.message.answer("Выбери сумму:", reply_markup=add_kb())

    elif d == "menu_view":
        cur.execute("SELECT amount, source, date FROM expenses ORDER BY id DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows:
            await c.message.answer("Пока нет записей")
        else:
            lines = ["📋 Последние траты:"]
            for amount, source, date in rows:
                name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
                lines.append(f"{date[:16]} — {amount} ₽ ({name})")
            await c.message.answer("\n".join(lines))

    elif d == "back":
        await c.message.answer("Главное меню:", reply_markup=main_kb())

    elif d == "add_custom":
        pending_amount[c.from_user.id] = True
        await c.message.answer("Введи сумму (только число), например: 450")

    elif d.startswith("add_"):
        amount = float(d.split("_")[1])
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (
                c.from_user.id,
                c.from_user.username,
                amount,
                "cash",
                "общее",
                datetime.datetime.now().isoformat(),
            ),
        )
        conn.commit()
        await c.message.answer(f"✅ Записано: {amount} ₽ (Наличные)")

    elif d == "month":
        now = datetime.datetime.now()
        cur.execute(
            """SELECT source, SUM(amount), COUNT(*) FROM expenses
               WHERE strftime('%Y-%m', date)=? GROUP BY source""",
            (now.strftime("%Y-%m"),),
        )
        rows = cur.fetchall()

        cur.execute(
            "SELECT amount, source, date FROM expenses WHERE strftime('%Y-%m', date)=? ORDER BY id DESC",
            (now.strftime("%Y-%m"),),
        )
        all_rows = cur.fetchall()

        total = sum(r[1] for r in rows)
        count = sum(r[2] for r in rows)

        lines = [f"📊 За {now.strftime('%m.%Y')}:"]
        for src, s, cnt in rows:
            name = {"card": "Карта", "cash": "Наличные", "transfer": "Переводы"}.get(src, src)
            lines.append(f"{name}: {s:.2f} ₽ ({cnt} шт.)")

        if all_rows:
            lines.append("")
            lines.append("Последние записи:")
            for amount, source, date in all_rows[:10]:
                name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
                lines.append(f"{date[:16]} — {amount} ₽ ({name})")

        lines.append("")
        lines.append(f"💰 Итого: {total:.2f} ₽ ({count} шт.)")
        await c.message.answer("\n".join(lines))

    elif d == "undo":
        cur.execute("DELETE FROM expenses WHERE id=(SELECT MAX(id) FROM expenses)")
        conn.commit()
        await c.message.answer("🗑 Последняя запись удалена")

    await c.answer()


async def main():
    threading.Thread(target=run_dummy_server, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
