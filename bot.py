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
    person TEXT,
    date TEXT
)
""")
conn.commit()

pending = {}
delete_wait = {}
confirm_clear = {}

NOVOSIB = datetime.timezone(datetime.timedelta(hours=7))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")


def run_dummy_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


def now_nsk():
    return datetime.datetime.now(NOVOSIB)


def fmt_date(date_str):
    try:
        dt = datetime.datetime.fromisoformat(date_str).astimezone(NOVOSIB)
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return date_str.replace("T", " ")[:16]


def main_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Добавить трату"), KeyboardButton(text="📊 Посмотреть траты")],
            [KeyboardButton(text="За месяц"), KeyboardButton(text="Отмена")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def person_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Семья"), KeyboardButton(text="Арина")],
            [KeyboardButton(text="⬅ Назад")],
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
            [KeyboardButton(text="Другое"), KeyboardButton(text="⬅ Назад")],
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


def cancel_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Удалить по номеру"), KeyboardButton(text="Очистить всё")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def yes_no_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Да"), KeyboardButton(text="Нет")],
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
    if any(w in t for w in ["кружок", "кружки", "секция", "школа", "доп"]):
        return "Кружки"
    if any(w in t for w in ["аптек", "мед", "клиник", "врач", "больниц", "стоматолог"]):
        return "Медицина"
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
    uid = m.from_user.id

    if text == "⬅ Назад":
        delete_wait.pop(uid, None)
        confirm_clear.pop(uid, None)
        await m.answer("Главное меню:", reply_markup=main_kb())
        return

    # двойное подтверждение очистки
    if uid in confirm_clear:
        step = confirm_clear[uid]
        if step == 1:
            if text == "Да":
                confirm_clear[uid] = 2
                await m.answer("Вы уверены? Да / Нет", reply_markup=yes_no_kb())
            else:
                confirm_clear.pop(uid, None)
                await m.answer("Отменено.", reply_markup=main_kb())
        else:
            if text == "Да":
                cur.execute("DELETE FROM expenses")
                conn.commit()
                confirm_clear.pop(uid, None)
                await m.answer("🗑 Все траты удалены.", reply_markup=main_kb())
            else:
                confirm_clear.pop(uid, None)
                await m.answer("Отменено.", reply_markup=main_kb())
        return

    # удаление по номеру
    if uid in delete_wait:
        if not text.isdigit():
            await m.answer("Введи номер траты (число):")
            return
        num = int(text)
        cur.execute("SELECT id FROM expenses ORDER BY id DESC LIMIT 1 OFFSET ?", (num - 1,))
        row = cur.fetchone()
        if not row:
            await m.answer("Нет траты с таким номером.")
        else:
            cur.execute("DELETE FROM expenses WHERE id=?", (row[0],))
            conn.commit()
            await m.answer(f"🗑 Трата №{num} удалена.", reply_markup=main_kb())
        delete_wait.pop(uid, None)
        return

    if text == "Отмена":
        await m.answer("Что сделать?", reply_markup=cancel_kb())
        return

    if text == "Очистить всё":
        confirm_clear[uid] = 1
        await m.answer("Вы в трезвом уме? Да / Нет", reply_markup=yes_no_kb())
        return

    if text == "Удалить по номеру":
        cur.execute("SELECT amount, source, category, person, date FROM expenses ORDER BY id DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows:
            await m.answer("Пока нет записей.", reply_markup=main_kb())
            return
        lines = ["Введи номер траты, которую удалить:"]
        for i, (amount, source, category, person, date) in enumerate(rows, 1):
            name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
            lines.append(f"{i}. {fmt_date(date)} — {amount} ₽ ({name}, {category}, {person})")
        delete_wait[uid] = True
        await m.answer("\n".join(lines))
        return

    if text == "➕ Добавить трату":
        await m.answer("Кому относится трата?", reply_markup=person_kb())
        return

    if text in ["Семья", "Арина"]:
        pending[uid] = {"person": text}
        await m.answer(f"Профиль: {text}.\nВыбери категорию:", reply_markup=category_kb())
        return

    if text in ["Продукты", "Одежда", "Транспорт", "Развлечения", "Кружки", "Медицина", "Другое"]:
        if uid not in pending:
            pending[uid] = {"person": "Семья"}
        pending[uid]["category"] = text
        await m.answer(f"Категория: {text}.\nВведи сумму:", reply_markup=amount_kb())
        return

    if text == "📊 Посмотреть траты":
        cur.execute("SELECT amount, source, category, person, date FROM expenses ORDER BY id DESC LIMIT 10")
        rows = cur.fetchall()
        if not rows:
            await m.answer("Пока нет записей")
        else:
            lines = ["📋 Последние 10 трат:"]
            for i, (amount, source, category, person, date) in enumerate(rows, 1):
                name = {"card": "Карта", "cash": "Нал", "transfer": "Перевод"}.get(source, source)
                lines.append(f"{i}. {fmt_date(date)} — {amount} ₽ ({name}, {category}, {person})")
            await m.answer("\n".join(lines))
        return

    if text == "За месяц":
        now = now_nsk()
        cur.execute(
            """SELECT source, category, person, SUM(amount) FROM expenses
               WHERE strftime('%Y-%m', date)=? GROUP BY source, category, person
               ORDER BY person, source, category""",
            (now.strftime("%Y-%m"),),
        )
        rows = cur.fetchall()

        total = 0
        lines = [f"📊 За {now.strftime('%m.%Y')}:"]
        src_names = {"card": "безнал", "cash": "наличные", "transfer": "перевод"}

        for src, cat, person, s in rows:
            total += s
            src_name = src_names.get(src, src)
            lines.append(f"{person} — {cat} ({src_name}): {s:.2f} ₽")

        lines.append(f"💰 Итого: {total:.2f} ₽")
        await m.answer("\n".join(lines))
        return

    if text.startswith("+") and text[1:].isdigit():
        amount = float(text[1:])
        cat = pending.get(uid, {}).get("category", "Другое")
        person = pending.get(uid, {}).get("person", "Семья")
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,person,date) VALUES(?,?,?,?,?,?,?)",
            (uid, m.from_user.username, amount, "cash", cat, person, now_nsk().isoformat()),
        )
        conn.commit()
        pending.pop(uid, None)
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные, {cat}, {person})", reply_markup=main_kb())
        return

    if text == "Своя сумма":
        if uid not in pending:
            pending[uid] = {"category": "Другое", "person": "Семья"}
        await m.answer("Введи сумму (только число), например: 450")
        return

    if uid in pending:
        match = re.search(r"(\d+(?:[.,]\d+)?)", low)
        if not match:
            await m.answer("Введи просто число, например: 450")
            return
        amount = float(match.group(1).replace(",", "."))
        cat = pending[uid].get("category", "Другое")
        person = pending[uid].get("person", "Семья")
        pending.pop(uid, None)
        cur.execute(
            "INSERT INTO expenses(user_id,username,amount,source,category,person,date) VALUES(?,?,?,?,?,?,?)",
            (uid, m.from_user.username, amount, "cash", cat, person, now_nsk().isoformat()),
        )
        conn.commit()
        await m.answer(f"✅ Записано: {amount} ₽ (Наличные, {cat}, {person})", reply_markup=main_kb())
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
        "INSERT INTO expenses(user_id,username,amount,source,category,person,date) VALUES(?,?,?,?,?,?,?)",
        (uid, m.from_user.username, amount, source, category, "Семья", now_nsk().isoformat()),
    )
    conn.commit()

    label = {"card": "Карта", "cash": "Наличные", "transfer": "Перевод"}[source]
    await m.answer(f"✅ Записано: {amount} ₽ ({label}, {category}, Семья)")


async def main():
    threading.Thread(target=run_dummy_server, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
