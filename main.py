import asyncio
import datetime as dt
import os
import re
import sqlite3
from contextlib import asynccontextmanager

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
MASTER_CHAT_ID = os.getenv("MASTER_CHAT_ID", "").strip()
TG = f"https://api.telegram.org/bot{BOT_TOKEN}"
DB_PATH = os.getenv("DB_PATH", "bookings.db")

# ---- Настройки салона: меняй под каждого клиента ----
SALON_NAME = "BLADE & CO"
SERVICES = [
    {"id": "cut", "name": "Мужская стрижка", "price": 25, "minutes": 60},
    {"id": "beard", "name": "Оформление бороды", "price": 15, "minutes": 60},
    {"id": "combo", "name": "Стрижка + борода", "price": 35, "minutes": 60},
    {"id": "shave", "name": "Королевское бритьё", "price": 30, "minutes": 60},
]
MASTERS = ["Алекс", "Марк"]
OPEN_HOUR, CLOSE_HOUR = 10, 20  # слоты каждый час: 10:00 ... 19:00
# -----------------------------------------------------

SERVICE_BY_ID = {s["id"]: s for s in SERVICES}


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                master TEXT NOT NULL,
                service TEXT NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )"""
        )
        # Один мастер не может иметь две активные записи на одно время
        c.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS uniq_slot
               ON bookings(master, date, time) WHERE status != 'cancelled'"""
        )


def all_slots():
    return [f"{h:02d}:00" for h in range(OPEN_HOUR, CLOSE_HOUR)]


# ---------------- Telegram ----------------
async def tg(method: str, **payload):
    if not BOT_TOKEN:
        return None
    async with httpx.AsyncClient(timeout=40) as client:
        r = await client.post(f"{TG}/{method}", json=payload)
        return r.json()


def booking_text(b, status_line=""):
    svc = SERVICE_BY_ID.get(b["service"], {}).get("name", b["service"])
    d = dt.date.fromisoformat(b["date"]).strftime("%d.%m.%Y")
    text = (
        f"📅 Новая запись #{b['id']}\n\n"
        f"👤 {b['name']}\n"
        f"📞 {b['phone']}\n"
        f"✂️ {svc}\n"
        f"💈 Мастер: {b['master']}\n"
        f"🕒 {d} в {b['time']}"
    )
    return text + (f"\n\n{status_line}" if status_line else "")


async def notify_master(b):
    if not (BOT_TOKEN and MASTER_CHAT_ID):
        print("[bot отключён] Новая запись:", dict(b))
        return
    await tg(
        "sendMessage",
        chat_id=MASTER_CHAT_ID,
        text=booking_text(b),
        reply_markup={
            "inline_keyboard": [
                [
                    {"text": "✅ Подтвердить", "callback_data": f"ok:{b['id']}"},
                    {"text": "❌ Отменить", "callback_data": f"no:{b['id']}"},
                ]
            ]
        },
    )


async def handle_update(u):
    # Нажатие на кнопку
    cq = u.get("callback_query")
    if cq:
        if str(cq["message"]["chat"]["id"]) != MASTER_CHAT_ID:
            return
        action, _, bid = cq["data"].partition(":")
        with db() as c:
            row = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
            if not row:
                return
            new_status = "confirmed" if action == "ok" else "cancelled"
            c.execute("UPDATE bookings SET status=? WHERE id=?", (new_status, bid))
        line = "✅ Подтверждено" if action == "ok" else "❌ Отменено, время снова свободно"
        await tg("answerCallbackQuery", callback_query_id=cq["id"], text=line)
        await tg(
            "editMessageText",
            chat_id=cq["message"]["chat"]["id"],
            message_id=cq["message"]["message_id"],
            text=booking_text(row, line),
        )
        return

    msg = u.get("message")
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()

    if text.startswith("/start"):
        # Удобно, чтобы узнать свой chat_id для .env
        await tg(
            "sendMessage",
            chat_id=chat_id,
            text=f"Привет! Твой chat_id: {chat_id}\nВставь его в .env как MASTER_CHAT_ID.",
        )
    elif text.startswith("/today") and str(chat_id) == MASTER_CHAT_ID:
        today = dt.date.today().isoformat()
        with db() as c:
            rows = c.execute(
                "SELECT * FROM bookings WHERE date=? AND status!='cancelled' ORDER BY time",
                (today,),
            ).fetchall()
        if not rows:
            await tg("sendMessage", chat_id=chat_id, text="На сегодня записей нет.")
            return
        lines = [
            f"{r['time']} — {r['name']} ({r['master']}), {r['phone']}"
            + (" ✅" if r["status"] == "confirmed" else "")
            for r in rows
        ]
        await tg("sendMessage", chat_id=chat_id, text="Записи на сегодня:\n" + "\n".join(lines))


async def poll_updates():
    offset = 0
    while True:
        try:
            res = await tg("getUpdates", offset=offset, timeout=30)
            for u in (res or {}).get("result", []):
                offset = u["update_id"] + 1
                await handle_update(u)
        except Exception as e:  # не роняем сервер из-за сети
            print("polling error:", e)
            await asyncio.sleep(5)
        if not BOT_TOKEN:
            return


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(poll_updates()) if BOT_TOKEN else None
    yield
    if task:
        task.cancel()


app = FastAPI(lifespan=lifespan)


# ---------------- API ----------------
@app.get("/api/config")
def config():
    return {"salon": SALON_NAME, "services": SERVICES, "masters": MASTERS}


@app.get("/api/slots")
def slots(date: str, master: str):
    try:
        d = dt.date.fromisoformat(date)
    except ValueError:
        raise HTTPException(400, "Неверная дата")
    if master not in MASTERS:
        raise HTTPException(400, "Неизвестный мастер")
    with db() as c:
        busy = {
            r["time"]
            for r in c.execute(
                "SELECT time FROM bookings WHERE master=? AND date=? AND status!='cancelled'",
                (master, date),
            )
        }
    now = dt.datetime.now()
    free = []
    for t in all_slots():
        if t in busy:
            continue
        if d == now.date() and int(t[:2]) <= now.hour:
            continue
        if d < now.date():
            continue
        free.append(t)
    return {"free": free}


class BookingIn(BaseModel):
    service: str
    master: str
    date: str
    time: str
    name: str = Field(min_length=2, max_length=60)
    phone: str = Field(min_length=6, max_length=25)


@app.post("/api/book")
async def book(b: BookingIn):
    if b.service not in SERVICE_BY_ID or b.master not in MASTERS or b.time not in all_slots():
        raise HTTPException(400, "Некорректные данные")
    if not re.fullmatch(r"[0-9+\-\s()]{6,25}", b.phone):
        raise HTTPException(400, "Некорректный телефон")
    try:
        d = dt.date.fromisoformat(b.date)
    except ValueError:
        raise HTTPException(400, "Неверная дата")
    if d < dt.date.today():
        raise HTTPException(400, "Дата в прошлом")

    try:
        with db() as c:
            cur = c.execute(
                "INSERT INTO bookings(master,service,date,time,name,phone,created_at) VALUES(?,?,?,?,?,?,?)",
                (b.master, b.service, b.date, b.time, b.name.strip(), b.phone.strip(),
                 dt.datetime.now().isoformat()),
            )
            row = c.execute("SELECT * FROM bookings WHERE id=?", (cur.lastrowid,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Это время уже занято, выберите другое")

    await notify_master(row)
    return {"ok": True, "id": row["id"]}


@app.get("/")
def index():
    return FileResponse("index.html")
