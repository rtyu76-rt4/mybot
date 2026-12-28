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
            InlineKeyboardButton(text="+ Add expense", callback_data="menu_add"),
            InlineKeyboardButton(text="View expenses", callback_data="menu_view"),
        ],
        [
            InlineKeyboardButton(text="Month", callback_data="month"),
            InlineKeyboardButton(text="Undo", callback_data="undo"),
        ],
        [
            InlineKeyboardButton(text="Export", callback_data="export"),
        ],
    ])


def add_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="+100 cash", callback_data="add_100"),
            InlineKeyboardButton(text="+500 cash", callback_data="add_500"),
        ],
        [
            InlineKeyboardButton(text="+1000 cash", callback_data="add_1000"),
            InlineKeyboardButton(text="Custom amount", callback_data="add_custom"),
        ],
        [
            InlineKeyboardButton(text="Back", callback_data="back"),
        ],
    ])


@dp.message(CommandStart())
async def start(m: types.Message):
    await m.answer("Finance bot started.\nUse buttons below.", reply_markup=main_kb())


@dp.message()
async def handle_sms(m: types.Message):
    text = (m.text or "").strip().lower()
    if not text:
        return

    match = re.search(r"(\d+[.,]?\d*)", text)
    if not match:
        await m.answer("Amount not recognized. Example: 500 cash or 300 transfer")
        return

    amount = float(match.group(1).replace(",", "."))

    if "cash" in text:
        source = "cash"
    elif "transfer" in text or "p2p" in text or "sbp" in text:
        source = "transfer"
    elif "rub" in text or "₽" in text or "rur" in text:
        source = "card"
    else:
        source = "cash"

    cur.execute(
        "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
        (
            m.from_user.id,
            m.from_user.username,
            amount,
            source,
            "general",
            datetime.datetime.now().isoformat(),
        ),
    )
    conn.commit()

    label = {"card": "Card", "cash": "Cash", "transfer": "Transfer"}[source]
    await m.answer(f"Saved: {amount} RUB ({label})")


@dp.callback_query()
async def cb(c: types.CallbackQuery):
    d = c.data

    if d == "menu_add":
        await c.message.answer("Choose amount:", reply_markup=add_kb())

    elif d == "menu_view":
        cur.execute("SELECT amount, source, date FROM expenses ORDER BY id DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows:
            await c.message.answer("No records yet")
        else:
            lines = ["Last expenses:"]
            for amount, source, date in rows:
                name = {"card": "Card", "cash": "Cash", "transfer": "Transfer"}.get(source, source)
                lines.append(f"{date[:16]} - {amount} RUB ({name})")
            await c.message.answer("\n".join(lines))

    elif d == "back":
        await c.message.answer("Main menu:", reply_markup=main_kb())

    elif d.startswith("add_"):
        if d == "add_custom":
            await c.message.answer("Type amount, e.g. 450")
            return
        amount = float(d.split("_")[1])
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,date) VALUES(?,?,?,?,?,?)",
            (
                c.from_user.id,
                c.from_user.username,
                amount,
                "cash",
                "general",
                datetime.datetime.now().isoformat(),
            ),
        )
        conn.commit()
        await c.message.answer(f"Cash: {amount} RUB")

    elif d == "month":
        now = datetime.datetime.now()
        cur.execute(
            """SELECT source, SUM(amount) FROM expenses
               WHERE strftime('%Y-%m', date)=? GROUP BY source""",
            (now.strftime("%Y-%m"),),
        )
        rows = cur.fetchall()
        total = sum(r[1] for r in rows)
        lines = [f"Month {now.strftime('%m.%Y')}:"]
        for src, s in rows:
            name = {"card": "Card", "cash": "Cash", "transfer": "Transfers"}.get(src, src)
            lines.append(f"{name}: {s:.2f} RUB")
        lines.append(f"Total: {total:.2f} RUB")
        await c.message.answer("\n".join(lines))

    elif d == "undo":
        cur.execute("DELETE FROM expenses WHERE id=(SELECT MAX(id) FROM expenses)")
        conn.commit()
        await c.message.answer("Last record deleted")

    elif d == "export":
        cur.execute("SELECT * FROM expenses ORDER BY date")
        rows = cur.fetchall()
        with open("export.csv", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(";".join(map(str, r)) + "\n")
        await c.message.answer_document(open("export.csv", "rb"))

    await c.answer()


async def main():
    threading.Thread(target=run_dummy_server, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
