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
cur.execute("CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY)")
cur.execute("CREATE TABLE IF NOT EXISTS persons (name TEXT PRIMARY KEY)")
conn.commit()

cur.execute("SELECT COUNT(*) FROM categories")
if cur.fetchone()[0] == 0:
    for c in ["Продукты", "Одежда", "Транспорт", "Развлечения", "Кружки", "Медицина", "Другое"]:
        cur.execute("INSERT INTO categories(name) VALUES(?)", (c,))
    conn.commit()

cur.execute("SELECT COUNT(*) FROM persons")
if cur.fetchone()[0] == 0:
    for p in ["Семья", "Арина"]:
        cur.execute("INSERT INTO persons(name) VALUES(?)", (p,))
    conn.commit()

pending = {}
delete_wait = {}
settings_state = {}
month_wait = {}

NOVOSIB = datetime.timezone(datetime.timedelta(hours=7))

MONTHS = {
    1: "Январь", 2: "Февраль", 3: "Март", 4: "Апрель",
    5: "Май", 6: "Июнь", 7: "Июль", 8: "Август",
    9: "Сентябрь", 10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
}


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
            [KeyboardButton(text="За месяц"), KeyboardButton(text="📅 Статистика по месяцам")],
            [KeyboardButton(text="⚙ Настройки"), KeyboardButton(text="🗑 Очистка")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def person_kb():
    cur.execute("SELECT name FROM persons")
    names = [r[0] for r in cur.fetchall()]
    rows = []
    for i in range(0, len(names), 2):
        row = [KeyboardButton(text=names[i])]
        if i + 1 < len(names):
            row.append(KeyboardButton(text=names[i + 1]))
        rows.append(row)
    rows.append([KeyboardButton(text="⬅ Назад")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


def category_kb():
    cur.execute("SELECT name FROM categories")
    names = [r[0] for r in cur.fetchall()]
    rows = []
    for i in range(0, len(names), 2):
        row = [KeyboardButton(text=names[i])]
        if i + 1 < len(names):
            row.append(KeyboardButton(text=names[i + 1]))
        rows.append(row)
    rows.append([KeyboardButton(text="⬅ Назад")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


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


def clear_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Удалить по номеру"), KeyboardButton(text="Очистить чат")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def settings_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Добавить категорию"), KeyboardButton(text="Удалить категорию")],
            [KeyboardButton(text="Добавить человека"), KeyboardButton(text="Удалить человека")],
            [KeyboardButton(text="⬅ Назад")],
        ],
        resize_keyboard=True,
        is_persistent=True
    )


def months_kb():
    rows = []
    nums = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    for i in range(0, 12, 3):
        rows.append([KeyboardButton(text=str(n)) for n in nums[i:i + 3]])
    rows.append([KeyboardButton(text="⬅ Назад")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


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

    # ---------- ВЫБОР МЕСЯЦА ----------
    if uid in month_wait:
        if text == "⬅ Назад":
            month_wait.pop(uid, None)
            await m.answer("Главное меню:", reply_markup=main_kb())
            return

        if text.isdigit() and 1 <= int(text) <= 12:
            month_num = int(text)
            now = now_nsk()
            year_month = f"{now.year}-{month_num:02d}"

            cur.execute(
                """SELECT source, category, person, SUM(amount) FROM expenses
                   WHERE strftime('%Y-%m', date)=?
                   GROUP BY source, category, person
                   ORDER BY person, source, category""",
                (year_month,),
            )
            rows = cur.fetchall()
            total = sum(r[3] for r in rows)

            lines = [f"📊 {MONTHS[month_num]} {now.year}:"]
            src_names = {"card": "безнал", "cash": "наличные", "transfer": "перевод"}
            for src, cat, person, s in rows:
                lines.append(f"{person} — {cat} ({src_names.get(src, src)}): {s:.2f} ₽")

            if not rows:
                lines.append("Нет записей.")

            lines.append(f"💰 Итого: {total:.2f} ₽")
            await m.answer("\n".join(lines), reply_markup=main_kb())
            month_wait.pop(uid, None)
        else:
            await m.answer("Введи номер месяца (1–12) или ⬅ Назад:")
        return

    # ---------- НАСТРОЙКИ ----------
    if text == "⚙ Настройки":
        settings_state[uid] = "menu"
        await m.answer("Настройки бота:", reply_markup=settings_kb())
        return

    if settings_state.get(uid):
        st = settings_state[uid]

        if text == "⬅ Назад":
            settings_state.pop(uid, None)
            await m.answer("Главное меню:", reply_markup=main_kb())
            return

        if st == "menu":
            if text == "Добавить категорию":
                settings_state[uid] = "add_category"
                await m.answer("Напиши название новой категории:")
            elif text == "Удалить категорию":
                settings_state[uid] = "del_category"
                cur.execute("SELECT name FROM categories")
                cats = [r[0] for r in cur.fetchall()]
                await m.answer("Напиши название категории, которую удалить:\n" + "\n".join(cats))
            elif text == "Добавить человека":
                settings_state[uid] = "add_person"
                await m.answer("Напиши имя нового человека (например, Лина):")
            elif text == "Удалить человека":
                settings_state[uid] = "del_person"
                cur.execute("SELECT name FROM persons")
                ps = [r[0] for r in cur.fetchall()]
                await m.answer("Напиши имя, которое удалить:\n" + "\n".join(ps))
            else:
                await m.answer("Выбери пункт из меню настроек:", reply_markup=settings_kb())
            return

        if st == "add_category":
            cur.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)", (text,))
            conn.commit()
            settings_state[uid] = "menu"
            await m.answer(f"✅ Категория «{text}» добавлена.", reply_markup=settings_kb())
            return

        if st == "del_category":
            cur.execute("DELETE FROM categories WHERE name=?", (text,))
            conn.commit()
            settings_state[uid] = "menu"
            await m.answer(f"🗑 Категория «{text}» удалена (если была).", reply_markup=settings_kb())
            return

        if st == "add_person":
            cur.execute("INSERT OR IGNORE INTO persons(name) VALUES(?)", (text,))
            conn.commit()
            settings_state[uid] = "menu"
            await m.answer(f"✅ Человек «{text}» добавлен.", reply_markup=settings_kb())
            return

        if st == "del_person":
            cur.execute("DELETE FROM persons WHERE name=?", (text,))
            conn.commit()
            settings_state[uid] = "menu"
            await m.answer(f"🗑 Человек «{text}» удалён (если был).", reply_markup=settings_kb())
            return

    # ---------- ОБЫЧНАЯ ЛОГИКА ----------
    if text == "⬅ Назад":
        delete_wait.pop(uid, None)
        await m.answer("Главное меню:", reply_markup=main_kb())
        return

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

    if text == "🗑 Очистка":
        await m.answer("Что сделать?", reply_markup=clear_kb())
        return

    if text == "Очистить чат":
        pinned_ids = set()
        try:
            chat = await bot.get_chat(m.chat.id)
            if chat.pinned_message:
                pinned_ids.add(chat.pinned_message.message_id)
        except Exception:
            pass

        for msg_id in range(m.message_id, max(m.message_id - 100, 0), -1):
            if msg_id in pinned_ids:
                continue
            try:
                await bot.delete_message(chat_id=m.chat.id, message_id=msg_id)
            except Exception:
                pass

        await m.answer("🧹 Чат очищен (закреплённое оставлено).", reply_markup=main_kb())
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

    cur.execute("SELECT name FROM persons")
    persons = [r[0] for r in cur.fetchall()]
    if text in persons:
        pending[uid] = {"person": text}
        await m.answer(f"Профиль: {text}.\nВыбери категорию:", reply_markup=category_kb())
        return

    cur.execute("SELECT name FROM categories")
    cats = [r[0] for r in cur.fetchall()]
    if text in cats:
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
        total = sum(r[3] for r in rows)
        lines = [f"📊 За {now.strftime('%m.%Y')}:"]
        src_names = {"card": "безнал", "cash": "наличные", "transfer": "перевод"}
        for src, cat, person, s in rows:
            lines.append(f"{person} — {cat} ({src_names.get(src, src)}): {s:.2f} ₽")
        lines.append(f"💰 Итого: {total:.2f} ₽")
        await m.answer("\n".join(lines))
        return

    if text == "📅 Статистика по месяцам":
        cur.execute(
            """SELECT strftime('%m', date) as m, SUM(amount) FROM expenses
               GROUP BY m ORDER BY m""",
        )
        rows = cur.fetchall()
        if not rows:
            await m.answer("Пока нет записей.")
            return
        lines = ["📅 Выбери месяц (цифрой):"]
        for m_num, s in rows:
            try:
                mn = int(m_num)
                lines.append(f"{mn} — {MONTHS[mn]}: {s:.2f} ₽")
            except Exception:
                pass
        lines.append("Напиши номер месяца (1–12) или ⬅ Назад")
        month_wait[uid] = True
        await m.answer("\n".join(lines), reply_markup=months_kb())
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

    match = re.search(r"(?:на|покупка|списание|перевод)\s*(\d+(?:[.,]\d+)?)", main_part, re.I)
    if not match:
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:р|руб|rub|₽)", main_part)
    if not match:
        match = re.search(r"(\d+(?:[.,]\d+)?)", main_part)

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

    
