"""
Go'zallik saloni Telegram bot — aiogram 3 + SQLite (Render uchun moslangan)

Muhit o'zgaruvchilari:
  BOT_TOKEN   — majburiy (BotFather bergan token)
  ADMIN_IDS   — ixtiyoriy, vergul bilan: 8098379405,123456
  DB_PATH     — ixtiyoriy, masalan /var/data/salon.db (Render Disk uchun)
  PROXY_URL   — ixtiyoriy
  PORT        — Render o'zi beradi (health-server ishga tushadi)
"""

import asyncio
import csv
import html
import io
import logging
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter, TelegramUnauthorizedError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ----------------------------- CONFIG -----------------------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()


def _parse_admin_ids():
    raw = os.getenv("ADMIN_IDS", "").strip()
    ids = {int(x) for x in re.split(r"[,\s]+", raw) if x.isdigit()}
    return ids or {8098379405}


ADMIN_IDS = _parse_admin_ids()
PROXY_URL = os.getenv("PROXY_URL", "").strip()
DB_PATH = os.getenv("DB_PATH", "salon.db")

try:
    TZ = ZoneInfo("Asia/Tashkent")
except Exception:
    TZ = timezone(timedelta(hours=5))

STEP = 30
DAYS_AHEAD_DEFAULT = 14
MIN_LEAD_MIN_DEFAULT = 30
REMINDER_MINUTES_DEFAULT = 120
SUMMARY_HOUR_DEFAULT = 8
SUMMARY_MINUTE_DEFAULT = 30
MAX_TEXT = 3900  # Telegram limiti 4096

DEFAULT_SERVICES = [
    ("stilist", "💇‍♀️ Stilist", "Ayollar soch turmagi", 120000, 60, "nodira"),
    ("stilist", "💇‍♀️ Stilist", "Soch yig'ish (ukladka)", 100000, 60, "nodira"),
    ("stilist", "💇‍♀️ Stilist", "Kechki soch turmagi", 250000, 90, "nodira"),
    ("vizajist", "💄 Vizajist", "Kundalik makiyaj", 200000, 60, "nodira"),
    ("vizajist", "💄 Vizajist", "Kechki makiyaj", 300000, 90, "nodira"),
    ("vizajist", "💄 Vizajist", "Kelin makiyaji", 600000, 120, "nodira"),
    ("kolorist", "🎨 Kolorist", "Bir rangga bo'yash", 350000, 120, "nodira"),
    ("kolorist", "🎨 Kolorist", "Balayaj / Meche", 700000, 180, "nodira"),
    ("kolorist", "🎨 Kolorist", "Tonirovka", 250000, 90, "nodira"),
    ("kolorist", "🎨 Kolorist", "Soch davolash (keratin)", 400000, 120, "nodira"),
    ("manikur", "💅 Manikur", "Klassik manikur", 80000, 60, "maxliyo"),
    ("manikur", "💅 Manikur", "Gel-lak bilan manikur", 120000, 90, "maxliyo"),
    ("manikur", "💅 Manikur", "Tirnoq uzaytirish", 250000, 150, "maxliyo"),
    ("manikur", "💅 Manikur", "Eski qoplamani olish", 30000, 30, "maxliyo"),
    ("pedikur", "🦶 Pedikur", "Klassik pedikur", 100000, 60, "maxliyo"),
    ("pedikur", "🦶 Pedikur", "Gel-lak bilan pedikur", 150000, 90, "maxliyo"),
    ("pedikur", "🦶 Pedikur", "Apparat pedikur", 180000, 90, "maxliyo"),
    ("brovist", "✨ Brovist", "Qosh shakli berish", 60000, 30, "mushtariy"),
    ("brovist", "✨ Brovist", "Qosh bo'yash (xna/bo'yoq)", 90000, 60, "mushtariy"),
    ("brovist", "✨ Brovist", "Qosh laminatsiyasi", 150000, 60, "mushtariy"),
    ("depilyatsiya", "🌿 Depilyatsiya", "Qo'ltiq osti", 50000, 30, "sitora"),
    ("depilyatsiya", "🌿 Depilyatsiya", "Qo'llar", 70000, 30, "sitora"),
    ("depilyatsiya", "🌿 Depilyatsiya", "Oyoqlar (to'liq)", 150000, 60, "sitora"),
    ("depilyatsiya", "🌿 Depilyatsiya", "Bikini", 120000, 30, "sitora"),
    ("lashmeykir", "👁 Lashmeykir", "Klassik kiprik", 200000, 120, "sitora"),
    ("lashmeykir", "👁 Lashmeykir", "2D-3D hajmli kiprik", 280000, 150, "sitora"),
    ("lashmeykir", "👁 Lashmeykir", "Kiprik laminatsiyasi", 180000, 60, "sitora"),
    ("lashmeykir", "👁 Lashmeykir", "Kiprikni olish", 50000, 30, "sitora"),
]

DEFAULT_MASTERS = [
    ("nodira", "Nodira", 1075984357, "stilist,vizajist,kolorist"),
    ("maxliyo", "Maxliyo", None, "manikur,pedikur"),
    ("mushtariy", "Mushtariy", None, "brovist"),
    ("sitora", "Sitora", None, "depilyatsiya,lashmeykir"),
]

WEEKDAY_NAMES = {0: "Du", 1: "Se", 2: "Ch", 3: "Pa", 4: "Ju", 5: "Sh", 6: "Ya"}

BTN_BOOK = "📅 Vaqt band qilish"
BTN_PRICES = "💰 Narxlar"
BTN_MY = "📋 Buyurtmalarim"
BTN_CONTACT = "📞 Aloqa"
BTN_MASTERS = "👩‍🎨 Ustalarimiz"
BACKUP_HOUR = 22  # kunlik avto-zaxira shu soatdan keyin yuboriladi
STATUS_LABEL = {"done": "✅ Bajarildi", "noshow": "🚫 Kelmadi", "cancelled": "❌ Bekor qilingan"}

router = Router()


# ----------------------------- DATABASE -----------------------------
def db():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.isolation_level = None
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db():
    with closing(db()) as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS masters(
            mkey TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            tg_id INTEGER UNIQUE,
            cats TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            open_min INTEGER NOT NULL DEFAULT 540,
            close_min INTEGER NOT NULL DEFAULT 1200,
            workdays TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6'
        );
        CREATE TABLE IF NOT EXISTS services(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cat TEXT NOT NULL,
            title TEXT NOT NULL,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            duration INTEGER NOT NULL,
            master TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_services_cat ON services(cat, active);
        CREATE TABLE IF NOT EXISTS breaks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            master TEXT NOT NULL,
            day TEXT NOT NULL,
            start_min INTEGER NOT NULL,
            end_min INTEGER NOT NULL,
            UNIQUE(master, day, start_min, end_min)
        );
        CREATE TABLE IF NOT EXISTS bookings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            category TEXT NOT NULL,
            master TEXT NOT NULL DEFAULT '',
            services TEXT NOT NULL,
            price INTEGER NOT NULL,
            duration INTEGER NOT NULL,
            day TEXT NOT NULL,
            start_min INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            reminded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS clients(
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            visits INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS blocked(
            user_id INTEGER PRIMARY KEY,
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """)
        cols = [r["name"] for r in c.execute("PRAGMA table_info(bookings)")]
        if "master" not in cols:
            c.execute("ALTER TABLE bookings ADD COLUMN master TEXT NOT NULL DEFAULT ''")
        c.execute("CREATE INDEX IF NOT EXISTS idx_booking_day ON bookings(day, status, master)")

        for key, name, tg, cats in DEFAULT_MASTERS:
            c.execute(
                "INSERT OR IGNORE INTO masters(mkey, name, tg_id, cats) VALUES(?, ?, ?, ?)",
                (key, name, tg, cats),
            )

        if c.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
            c.executemany(
                "INSERT INTO services(cat, title, name, price, duration, master) VALUES(?, ?, ?, ?, ?, ?)",
                DEFAULT_SERVICES,
            )

        for k, v in {
            "salon_name": "Go'zallik saloni",
            "salon_phone": "+998 90 123 45 67",
            "salon_address": "Buxoro shahri",
            "days_ahead": str(DAYS_AHEAD_DEFAULT),
            "min_lead": str(MIN_LEAD_MIN_DEFAULT),
            "step": str(STEP),
            "summary_hour": str(SUMMARY_HOUR_DEFAULT),
            "summary_minute": str(SUMMARY_MINUTE_DEFAULT),
            "reminder_minutes": str(REMINDER_MINUTES_DEFAULT),
            "last_summary_day": "",
            "cancel_limit": "0",
            "backup_on": "1",
            "last_backup_day": "",
        }.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))

        for row in c.execute("SELECT id, category FROM bookings WHERE master=''").fetchall():
            m = c.execute(
                "SELECT mkey FROM masters WHERE instr(','||cats||',', ','||?||',')>0 LIMIT 1",
                (row["category"],),
            ).fetchone()
            if m:
                c.execute("UPDATE bookings SET master=? WHERE id=?", (m["mkey"], row["id"]))


def setting(key, default=""):
    with closing(db()) as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key, value):
    with closing(db()) as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))


def masters(active_only=False):
    with closing(db()) as c:
        q = "SELECT * FROM masters" + (" WHERE active=1" if active_only else "") + " ORDER BY name"
        return c.execute(q).fetchall()


def master_by_key(key):
    with closing(db()) as c:
        return c.execute("SELECT * FROM masters WHERE mkey=?", (key,)).fetchone()


def services(cat=None, active_only=True):
    with closing(db()) as c:
        q, args = "SELECT * FROM services WHERE 1=1", []
        if active_only:
            q += " AND active=1"
        if cat:
            q += " AND cat=?"
            args.append(cat)
        return c.execute(q + " ORDER BY cat, name", args).fetchall()


def categories(active_only=True):
    with closing(db()) as c:
        where = "WHERE active=1" if active_only else ""
        return c.execute(
            f"SELECT cat, MAX(title) title FROM services {where} GROUP BY cat ORDER BY title"
        ).fetchall()


# ----------------------------- HELPERS -----------------------------
def is_admin(uid):
    return uid in ADMIN_IDS


def staff_key(uid):
    with closing(db()) as c:
        r = c.execute("SELECT mkey FROM masters WHERE tg_id=? AND active=1", (uid,)).fetchone()
    return r["mkey"] if r else None


def fmt_price(n):
    return f"{int(n):,}".replace(",", " ") + " so'm"


def hm(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def parse_hm(s):
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", s.strip())
    if not m:
        raise ValueError
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_range(s):
    parts = re.split(r"\s*[-–—]\s*", s.strip())
    if len(parts) != 2:
        raise ValueError
    return parse_hm(parts[0]), parse_hm(parts[1])


def parse_workdays(s):
    items = [x.strip() for x in s.split(",") if x.strip()]
    if not items or any(x not in list("0123456") for x in items):
        raise ValueError
    return ",".join(sorted(set(items)))


def esc(s):
    return html.escape(str(s or ""))


def now_tz():
    return datetime.now(TZ)


def salon_title():
    return setting("salon_name", "Go'zallik saloni")


def master_name(key):
    m = master_by_key(key)
    return m["name"] if m else "Usta"


def workday_set(workdays_str):
    return {int(x) for x in workdays_str.split(",") if x.strip().isdigit()}


def workdays_label(workdays_str):
    days = sorted(workday_set(workdays_str))
    return ", ".join(WEEKDAY_NAMES.get(d, str(d)) for d in days) or "Yo'q"


def pretty_day(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")


def booking_text(r, client=False):
    end = r["start_min"] + r["duration"]
    s = (
        f"🔖 <b>#{r['id']}</b>\n"
        f"👩‍🎨 Usta: {esc(master_name(r['master']))}\n"
        f"🗓 {pretty_day(r['day'])}, {hm(r['start_min'])}–{hm(end)}\n"
        f"✂️ {esc(r['services'])}\n"
        f"💰 {fmt_price(r['price'])}"
    )
    if client:
        s += f"\n👤 {esc(r['name'])} · {esc(r['phone'])}"
    label = STATUS_LABEL.get(r["status"])
    if label:
        s += f"\n{label}"
    return s


def join_limited(blocks, sep="\n\n", limit=MAX_TEXT):
    """Telegram 4096 belgi limitidan oshmaslik uchun."""
    out, size = [], 0
    for i, b in enumerate(blocks):
        if size + len(b) + len(sep) > limit:
            out.append(f"… yana {len(blocks) - i} ta")
            break
        out.append(b)
        size += len(b) + len(sep)
    return sep.join(out)


def slot_free(master, day, start, duration, conn=None):
    end = start + duration
    own = conn is None
    c = conn or db()
    try:
        r = c.execute(
            """SELECT 1 FROM bookings WHERE master=? AND day=? AND status IN ('active','done')
               AND start_min < ? AND start_min+duration > ? LIMIT 1""",
            (master, day, end, start),
        ).fetchone()
        if r:
            return False
        b = c.execute(
            """SELECT 1 FROM breaks WHERE master=? AND day=?
               AND start_min < ? AND end_min > ? LIMIT 1""",
            (master, day, end, start),
        ).fetchone()
        return b is None
    finally:
        if own:
            c.close()


def get_slots(m_key, day, duration):
    m = master_by_key(m_key)
    if not m or not m["active"]:
        return []
    d = datetime.strptime(day, "%Y-%m-%d").date()
    if d.weekday() not in workday_set(m["workdays"]):
        return []
    now = now_tz()
    lead = int(setting("min_lead", MIN_LEAD_MIN_DEFAULT))
    step = max(10, int(setting("step", STEP)))
    result = []
    for s in range(m["open_min"], m["close_min"] - duration + 1, step):
        if d == now.date() and s < now.hour * 60 + now.minute + lead:
            continue
        if slot_free(m_key, day, s, duration):
            result.append(s)
    return result


def day_rows(day, master=None):
    with closing(db()) as c:
        if master:
            return c.execute(
                "SELECT * FROM bookings WHERE day=? AND master=? AND status='active' ORDER BY start_min",
                (day, master),
            ).fetchall()
        return c.execute(
            "SELECT * FROM bookings WHERE day=? AND status='active' ORDER BY master, start_min",
            (day,),
        ).fetchall()


def day_rows_all(day, master=None):
    """Faol, bajarilgan va kelmagan buyurtmalar (bekor qilinganlarsiz)."""
    with closing(db()) as c:
        q = "SELECT * FROM bookings WHERE day=? AND status IN ('active','done','noshow')"
        args = [day]
        if master:
            q += " AND master=?"
            args.append(master)
        return c.execute(q + " ORDER BY start_min, master", args).fetchall()


def is_blocked(uid):
    with closing(db()) as c:
        return c.execute("SELECT 1 FROM blocked WHERE user_id=?", (uid,)).fetchone() is not None


def booking_start_dt(r):
    return datetime.strptime(r["day"], "%Y-%m-%d").replace(tzinfo=TZ) + timedelta(minutes=r["start_min"])


def booking_kb(r, who):
    """who: 'a' — admin, 's' — usta. Faqat faol buyurtmalarga tugma beradi."""
    if r["status"] != "active":
        return None
    rows = [
        [("✅ Keldi", f"{who}done:{r['id']}"), ("🚫 Kelmadi", f"{who}noshow:{r['id']}")],
        [("❌ Bekor qilish", f"{who}cancel:{r['id']}")],
    ]
    if who == "a":
        rows.append([("🚫 Mijozni bloklash", f"ablock:{r['user_id']}")])
    return inline(rows)


def make_backup_bytes():
    """Bazaning izchil nusxasini bayt ko'rinishida qaytaradi."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        src = db()
        dst = sqlite3.connect(tmp)
        with closing(src), closing(dst):
            src.backup(dst)
        with open(tmp, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def day_off(mkey, day):
    with closing(db()) as c:
        r = c.execute(
            "SELECT 1 FROM breaks WHERE master=? AND day=? AND start_min=0 AND end_min=1440",
            (mkey, day),
        ).fetchone()
    return r is not None


def bookings_overlapping(mkey, day, start, end):
    with closing(db()) as c:
        return c.execute(
            """SELECT * FROM bookings WHERE master=? AND day=? AND status='active'
               AND start_min < ? AND start_min+duration > ? ORDER BY start_min""",
            (mkey, day, end, start),
        ).fetchall()


def bookings_outside_hours(mkey, open_min, close_min):
    today = now_tz().strftime("%Y-%m-%d")
    with closing(db()) as c:
        return c.execute(
            """SELECT COUNT(*) FROM bookings WHERE master=? AND status='active' AND day>=?
               AND (start_min < ? OR start_min+duration > ?)""",
            (mkey, today, open_min, close_min),
        ).fetchone()[0]


async def edit(cb, text, markup=None):
    if len(text) > 4000:
        text = text[:3990] + "…"
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise


async def notify_admins(bot, text, markup=None):
    for uid in ADMIN_IDS:
        try:
            await bot.send_message(uid, text, reply_markup=markup)
        except Exception:
            logging.exception("Admin xabari yuborilmadi")


async def notify_master(bot, key, text):
    """Ustaga xabar. Usta ayni paytda admin bo'lsa, dublikat bo'lmasligi uchun yuborilmaydi."""
    m = master_by_key(key)
    if m and m["tg_id"] and m["tg_id"] not in ADMIN_IDS:
        try:
            await bot.send_message(m["tg_id"], text)
        except Exception:
            logging.exception("Usta xabari yuborilmadi")


# ----------------------------- KEYBOARDS -----------------------------
def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_BOOK)],
            [KeyboardButton(text=BTN_PRICES), KeyboardButton(text=BTN_MASTERS)],
            [KeyboardButton(text=BTN_MY), KeyboardButton(text=BTN_CONTACT)],
        ],
        resize_keyboard=True,
    )


def inline(rows):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows
        ]
    )


def admin_menu():
    return inline([
        [("👩‍🎨 Ustalar", "adm:masters"), ("✂️ Xizmatlar", "adm:services")],
        [("🕒 Ish jadvali", "adm:schedule"), ("⚙️ Salon sozlamalari", "adm:settings")],
        [("📊 Statistika", "adm:stats"), ("📋 Buyurtmalar", "adm:bookings")],
        [("👥 Mijozlar bazasi", "adm:clients"), ("🚫 Bloklanganlar", "adm:blocked")],
        [("📆 Sana bo'yicha", "adm:bydate"), ("📢 Xabar yuborish", "adm:bcast")],
        [("📤 Hisobot (CSV)", "adm:export"), ("💾 Zaxira nusxa", "adm:backup")],
    ])


def staff_menu():
    return inline([
        [("📅 Bugungi jadval", "st:today"), ("🗓 Ertangi jadval", "st:tomorrow")],
        [("🕒 Ish vaqtim", "st:hours"), ("📆 Dam olish kuni", "st:dayoff")],
        [("☕ Tanaffus qo'shish", "st:break"), ("🗂 Tanaffuslarim", "st:breaks")],
        [("📊 Statistika", "st:stats")],
    ])


# ----------------------------- FSM -----------------------------
class Flow(StatesGroup):
    name = State()
    phone = State()
    setting_value = State()
    staff_value = State()
    booking_date = State()
    booking_time = State()
    confirm = State()
    broadcast = State()
    broadcast_confirm = State()


# ----------------------------- PUBLIC COMMANDS -----------------------------
@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    msg = (
        f"Assalomu alaykum, <b>{esc(m.from_user.first_name)}</b>! 🌸\n"
        f"<b>{esc(salon_title())}</b> botiga xush kelibsiz."
    )
    await m.answer(msg, reply_markup=main_menu())
    if is_admin(m.from_user.id):
        await m.answer("👑 Siz admin sifatida kirdingiz. /admin — boshqaruv paneli")
    if staff_key(m.from_user.id):
        await m.answer("💇‍♀️ Usta panelini ochish: /usta")


@router.message(Command("admin"))
async def admin_cmd(m: Message, state: FSMContext):
    await state.clear()
    if not is_admin(m.from_user.id):
        return await m.answer("⛔ Bu bo'lim faqat admin uchun.")
    await m.answer("👑 <b>Admin boshqaruv paneli</b>", reply_markup=admin_menu())


@router.message(Command("usta"))
async def staff_cmd(m: Message, state: FSMContext):
    await state.clear()
    if not staff_key(m.from_user.id):
        return await m.answer(
            "⛔ Siz usta sifatida biriktirilmagansiz. Admin sizning Telegram ID raqamingizni "
            "(@userinfobot dan bilib oling) ustaga biriktirishi kerak."
        )
    await m.answer("💇‍♀️ <b>Usta paneli</b>", reply_markup=staff_menu())


@router.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Amal bekor qilindi.", reply_markup=main_menu())


@router.message(F.text == BTN_PRICES)
async def show_prices(m: Message, state: FSMContext):
    await state.clear()
    blocks = []
    for cat in categories():
        lines = [f"<b>{esc(cat['title'])}</b>"]
        for s in services(cat["cat"]):
            lines.append(f"• {esc(s['name'])} — {fmt_price(s['price'])} ({s['duration']} daq.)")
        blocks.append("\n".join(lines))
    await m.answer(
        "💰 <b>Xizmatlar va narxlar</b>\n\n" + (join_limited(blocks) or "Hozircha xizmat yo'q.")
    )


@router.message(F.text == BTN_CONTACT)
async def contact(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(
        f"📞 <b>{esc(salon_title())}</b>\n"
        f"Telefon: {esc(setting('salon_phone'))}\n"
        f"Manzil: {esc(setting('salon_address'))}\n"
        f"Ish vaqti ustalar jadvaliga bog'liq."
    )


@router.message(F.text == BTN_MASTERS)
async def show_masters(m: Message, state: FSMContext):
    await state.clear()
    all_services = services(active_only=True)
    blocks = []
    for ms in masters(active_only=True):
        svcs = [x for x in all_services if x["master"] == ms["mkey"]]
        if not svcs:
            continue
        lines = [
            f"👩‍🎨 <b>{esc(ms['name'])}</b>",
            f"🕒 {hm(ms['open_min'])}–{hm(ms['close_min'])} · {workdays_label(ms['workdays'])}",
        ]
        lines += [f"• {esc(x['name'])} — {fmt_price(x['price'])}" for x in svcs]
        blocks.append("\n".join(lines))
    await m.answer("👩‍🎨 <b>Bizning ustalar</b>\n\n" + (join_limited(blocks) or "Hozircha ma'lumot yo'q."))


@router.message(F.text == BTN_MY)
async def my_bookings(m: Message, state: FSMContext):
    await state.clear()
    now = now_tz()
    today_str = now.strftime("%Y-%m-%d")
    now_min = now.hour * 60 + now.minute
    with closing(db()) as c:
        rows = c.execute(
            """SELECT * FROM bookings WHERE user_id=? AND status='active'
               AND (day > ? OR (day = ? AND start_min >= ?))
               ORDER BY day, start_min LIMIT 10""",
            (m.from_user.id, today_str, today_str, now_min),
        ).fetchall()
    if not rows:
        return await m.answer("Sizda faol buyurtmalar yo'q.")
    for r in rows:
        await m.answer(
            booking_text(r),
            reply_markup=inline([[("❌ Bekor qilish", f"usercancel:{r['id']}")]]),
        )


@router.callback_query(F.data.startswith("usercancel:"))
async def user_cancel(cb: CallbackQuery, bot: Bot):
    bid = int(cb.data.split(":")[1])
    with closing(db()) as c:
        r = c.execute("SELECT * FROM bookings WHERE id=? AND user_id=?", (bid, cb.from_user.id)).fetchone()
        if not r or r["status"] != "active":
            return await cb.answer("Buyurtma topilmadi.", show_alert=True)
        limit = int(setting("cancel_limit", "0"))
        if limit > 0 and booking_start_dt(r) - now_tz() < timedelta(minutes=limit):
            return await cb.answer(
                f"Vizitga {limit} daqiqadan kam qolgan. Bekor qilish uchun salonga qo'ng'iroq qiling: "
                f"{setting('salon_phone')}",
                show_alert=True,
            )
        c.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,))
    await edit(cb, booking_text(r) + "\n\n❌ Bekor qilindi")
    text = "❌ <b>Mijoz buyurtmani bekor qildi</b>\n" + booking_text(r, True)
    await notify_admins(bot, text)
    await notify_master(bot, r["master"], text)
    await cb.answer("Bekor qilindi")


# ----------------------------- BOOKING FLOW -----------------------------
def booking_categories_kb():
    return inline([[(c["title"], f"bookcat:{c['cat']}")] for c in categories()])


@router.message(F.text == BTN_BOOK)
async def book_start(m: Message, state: FSMContext):
    await state.clear()
    if is_blocked(m.from_user.id):
        return await m.answer(
            "⛔ Kechirasiz, siz uchun onlayn yozilish yopilgan. "
            f"Salon bilan bog'laning: {esc(setting('salon_phone'))}"
        )
    if not categories():
        return await m.answer("Hozircha xizmatlar mavjud emas.")
    await m.answer("Qaysi xizmat yo'nalishini tanlaysiz?", reply_markup=booking_categories_kb())


@router.callback_query(F.data.startswith("bookcat:"))
async def book_cat(cb: CallbackQuery, state: FSMContext):
    cat = cb.data.split(":", 1)[1]
    rows = services(cat)
    if not rows:
        return await cb.answer("Bu yo'nalishda xizmat yo'q.", show_alert=True)
    kb = InlineKeyboardBuilder()
    for s in rows:
        kb.button(
            text=f"{s['name']} · {fmt_price(s['price'])} · {s['duration']} daq",
            callback_data=f"booksvc:{s['id']}",
        )
    kb.adjust(1)
    await state.update_data(cat=cat)
    await edit(cb, "Xizmatni tanlang:", kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("booksvc:"))
async def book_service(cb: CallbackQuery, state: FSMContext):
    sid = int(cb.data.split(":")[1])
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=? AND active=1", (sid,)).fetchone()
    if not s:
        return await cb.answer("Xizmat topilmadi.", show_alert=True)
    m = master_by_key(s["master"])
    if not m or not m["active"]:
        return await cb.answer("Bu xizmat hozir mavjud emas.", show_alert=True)

    today = now_tz().date()
    days = []
    for i in range(int(setting("days_ahead", DAYS_AHEAD_DEFAULT))):
        d = today + timedelta(days=i)
        if get_slots(s["master"], d.isoformat(), s["duration"]):
            days.append(d)
    if not days:
        return await cb.answer("Bo'sh vaqt topilmadi.", show_alert=True)

    kb = InlineKeyboardBuilder()
    for d in days:
        label = "Bugun" if d == today else "Ertaga" if d == today + timedelta(days=1) else WEEKDAY_NAMES[d.weekday()]
        kb.button(text=f"{label} · {d.strftime('%d.%m')}", callback_data=f"bookday:{d.isoformat()}")
    kb.adjust(2)
    await state.update_data(service_id=sid, cat=s["cat"], master=s["master"])
    await state.set_state(Flow.booking_date)
    await edit(cb, f"👩‍🎨 Usta: <b>{esc(m['name'])}</b>\nQaysi kun?", kb.as_markup())
    await cb.answer()


@router.callback_query(Flow.booking_date, F.data.startswith("bookday:"))
async def book_day(cb: CallbackQuery, state: FSMContext):
    day = cb.data.split(":", 1)[1]
    data = await state.get_data()
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=?", (data["service_id"],)).fetchone()
    slots = get_slots(data["master"], day, s["duration"])
    if not slots:
        return await cb.answer("Bu kunda bo'sh vaqt qolmadi.", show_alert=True)
    kb = InlineKeyboardBuilder()
    for start_m in slots:
        kb.button(text=hm(start_m), callback_data=f"booktime:{start_m}")
    kb.adjust(4)
    await state.update_data(day=day)
    await state.set_state(Flow.booking_time)
    await edit(cb, f"🗓 {pretty_day(day)}\nQulay vaqtni tanlang:", kb.as_markup())
    await cb.answer()


@router.callback_query(Flow.booking_time, F.data.startswith("booktime:"))
async def book_time(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    start_m = int(cb.data.split(":", 1)[1])
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=?", (data["service_id"],)).fetchone()
    if start_m not in get_slots(data["master"], data["day"], s["duration"]):
        return await cb.answer("Bu vaqt band bo'ldi. Qaytadan tanlang.", show_alert=True)
    await state.update_data(start_min=start_m)
    await state.set_state(Flow.name)
    await edit(cb, f"🕘 Tanlangan vaqt: <b>{hm(start_m)}</b>")
    await cb.message.answer("Ismingizni yozing:")
    await cb.answer()


@router.message(Flow.name, F.text)
async def booking_name(m: Message, state: FSMContext):
    name = m.text.strip()
    if not 2 <= len(name) <= 60:
        return await m.answer("Ism 2–60 belgidan iborat bo'lsin.")
    await state.update_data(client_name=name)
    await state.set_state(Flow.phone)
    await m.answer(
        "Telefon raqamingizni yuboring yoki yozing (90 123 45 67):",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
            resize_keyboard=True,
            one_time_keyboard=True,
        ),
    )


def normalize_phone(raw):
    """None yoki noto'g'ri qiymatda None qaytaradi."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 9:
        digits = "998" + digits
    return "+" + digits if len(digits) == 12 and digits.startswith("998") else None


@router.message(Flow.phone, F.contact | F.text)
async def booking_phone(m: Message, state: FSMContext):
    raw = m.contact.phone_number if m.contact else (m.text or "")
    phone = normalize_phone(raw)
    if not phone:
        return await m.answer("Telefon raqam noto'g'ri. Masalan: +998901234567")
    data = await state.get_data()
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=?", (data["service_id"],)).fetchone()
    end = data["start_min"] + s["duration"]
    await state.update_data(phone=phone)
    await state.set_state(Flow.confirm)
    await m.answer("Ma'lumotlarni tekshiring:", reply_markup=ReplyKeyboardRemove())
    await m.answer(
        f"📝 <b>Buyurtma</b>\n"
        f"Xizmat: {esc(s['name'])}\n"
        f"Usta: {esc(master_name(data['master']))}\n"
        f"Sana: {pretty_day(data['day'])}\n"
        f"Vaqt: {hm(data['start_min'])}–{hm(end)}\n"
        f"Narx: {fmt_price(s['price'])}\n"
        f"Ism: {esc(data['client_name'])}\n"
        f"Telefon: {esc(phone)}",
        reply_markup=inline([[("✅ Tasdiqlash", "bookconfirm"), ("❌ Bekor qilish", "bookabort")]]),
    )


@router.callback_query(Flow.confirm, F.data == "bookabort")
async def book_abort(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await edit(cb, "Buyurtma bekor qilindi.")
    await cb.message.answer("Bosh menyu 👇", reply_markup=main_menu())
    await cb.answer()


@router.callback_query(Flow.confirm, F.data == "bookconfirm")
async def book_confirm(cb: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    if not data or "service_id" not in data:
        return await cb.answer("Sessiya tugagan. Qaytadan boshlang.", show_alert=True)
    if is_blocked(cb.from_user.id):
        await state.clear()
        return await cb.answer("Siz uchun onlayn yozilish yopilgan.", show_alert=True)
    now = now_tz()
    busy = False
    r = None
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=? AND active=1", (data["service_id"],)).fetchone()
        if not s:
            busy = True
        else:
            start_dt = datetime.strptime(data["day"], "%Y-%m-%d").replace(tzinfo=TZ) + timedelta(
                minutes=data["start_min"]
            )
            rem = int(setting("reminder_minutes", REMINDER_MINUTES_DEFAULT))
            reminded = 1 if (rem == 0 or start_dt - now <= timedelta(minutes=rem)) else 0
            c.execute("BEGIN IMMEDIATE")
            try:
                if not slot_free(data["master"], data["day"], data["start_min"], s["duration"], conn=c):
                    c.execute("ROLLBACK")
                    busy = True
                else:
                    cur = c.execute(
                        """INSERT INTO bookings(
                            user_id, name, phone, category, master, services,
                            price, duration, day, start_min, reminded, created_at
                        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            cb.from_user.id, data["client_name"], data["phone"], s["cat"], data["master"],
                            s["name"], s["price"], s["duration"], data["day"], data["start_min"],
                            reminded, now.isoformat(),
                        ),
                    )
                    bid = cur.lastrowid
                    today_iso = now.date().isoformat()
                    c.execute(
                        """INSERT INTO clients(user_id, name, phone, first_seen, last_seen, visits)
                           VALUES(?, ?, ?, ?, ?, 1)
                           ON CONFLICT(user_id) DO UPDATE SET
                             name=excluded.name,
                             phone=excluded.phone,
                             last_seen=excluded.last_seen,
                             visits=visits+1""",
                        (cb.from_user.id, data["client_name"], data["phone"], today_iso, today_iso),
                    )
                    c.execute("COMMIT")
                    r = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
            except Exception:
                try:
                    c.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    if busy or r is None:
        await state.clear()
        return await cb.answer("Bu vaqt band bo'lib qoldi. Qaytadan yoziling.", show_alert=True)

    await state.clear()
    await edit(cb, "🎉 <b>Buyurtma qabul qilindi!</b>\n\n" + booking_text(r))
    await cb.message.answer("Bosh menyu 👇", reply_markup=main_menu())
    kb = booking_kb(r, "a")
    await notify_admins(bot, "🆕 <b>Yangi buyurtma!</b>\n" + booking_text(r, True), kb)
    await notify_master(bot, data["master"], "🆕 <b>Sizga yangi buyurtma!</b>\n" + booking_text(r, True))
    await cb.answer("Saqlandi")


# ----------------------------- ADMIN: SERVICES -----------------------------
@router.callback_query(F.data == "adm:back")
async def adm_back(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await state.clear()
    await edit(cb, "👑 <b>Admin boshqaruv paneli</b>", admin_menu())
    await cb.answer()


async def render_services_root(cb, notice=""):
    kb = InlineKeyboardBuilder()
    for cat in categories(active_only=False):
        kb.button(text=cat["title"], callback_data=f"asvc:cat:{cat['cat']}")
    kb.button(text="➕ Yangi xizmat qo'shish", callback_data="asvc:add")
    kb.button(text="⬅️ Orqaga", callback_data="adm:back")
    kb.adjust(1)
    await edit(cb, (notice + "\n\n" if notice else "") + "✂️ <b>Xizmatlarni boshqarish</b>", kb.as_markup())


@router.callback_query(F.data == "adm:services")
async def adm_services(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_services_root(cb)
    await cb.answer()


async def ask_admin_value(cb, state, prompt, action, sid=None, extra=None):
    await state.clear()
    payload = {"action": action}
    if sid is not None:
        payload["sid"] = sid
    if extra:
        payload.update(extra)
    await state.update_data(**payload)
    await state.set_state(Flow.setting_value)
    await cb.message.answer(prompt + "\n/cancel — bekor qilish")
    await cb.answer()


@router.callback_query(F.data == "asvc:add")
async def adm_add_service_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await ask_admin_value(
        cb,
        state,
        "Yangi xizmat ma'lumotlarini quyidagi formatda yuboring:\n"
        "<code>yo_nalish_kodi | Yo'nalish nomi | Xizmat nomi | Narx | Davomiylik | usta_kaliti</code>\n\n"
        "Masalan:\n"
        "<code>manikur | 💅 Manikur | Yapon manikuri | 140000 | 60 | maxliyo</code>",
        "add_service",
    )


async def render_service_cat(cb, cat, notice=""):
    rows = services(cat, active_only=False)
    if not rows:
        return await render_services_root(cb, notice)
    kb = InlineKeyboardBuilder()
    for sv in rows:
        status = "🟢" if sv["active"] else "⚪"
        kb.button(text=f"{status} {sv['name']} · {fmt_price(sv['price'])}", callback_data=f"asvc:item:{sv['id']}")
    kb.adjust(1)
    kb.row(InlineKeyboardButton(text="➕ Xizmat qo'shish", callback_data=f"asvc:addto:{cat}"))
    kb.row(
        InlineKeyboardButton(text="✏️ Yo'nalish nomi", callback_data=f"asvc:cattitle:{cat}"),
        InlineKeyboardButton(text="🗑 Yo'nalishni o'chirish", callback_data=f"asvc:catdel:{cat}"),
    )
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm:services"))
    await edit(
        cb,
        (notice + "\n\n" if notice else "") + f"<b>{esc(rows[0]['title'])}</b>\nXizmatni tanlang:",
        kb.as_markup(),
    )


@router.callback_query(F.data.startswith("asvc:cat:"))
async def adm_service_cat(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_service_cat(cb, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("asvc:addto:"))
async def adm_add_service_to(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    cat = cb.data.split(":")[2]
    await ask_admin_value(
        cb, state,
        "Yangi xizmatni yuboring:\n"
        "<code>Xizmat nomi | Narx | Davomiylik(daq) | usta_kaliti</code>\n"
        "Usta kaliti yozilmasa, shu yo'nalishdagi mavjud usta olinadi.\n\n"
        "Masalan: <code>Yapon manikuri | 140000 | 60</code>",
        "add_service_to", extra={"cat": cat},
    )


@router.callback_query(F.data.startswith("asvc:cattitle:"))
async def adm_cat_title(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    cat = cb.data.split(":")[2]
    await ask_admin_value(
        cb, state,
        "Yo'nalishning yangi nomini yuboring (emoji bilan bo'lishi mumkin, masalan: 💅 Manikur):",
        "cat_title", extra={"cat": cat},
    )


@router.callback_query(F.data.startswith("asvc:catdel:"))
async def adm_cat_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    cat = cb.data.split(":")[2]
    rows = services(cat, active_only=False)
    if not rows:
        return await cb.answer("Yo'nalish topilmadi", show_alert=True)
    await edit(
        cb,
        f"⚠️ <b>{esc(rows[0]['title'])}</b> yo'nalishi va undagi <b>{len(rows)} ta</b> xizmat o'chiriladi.\n"
        "Oldingi buyurtmalar tarixi saqlanib qoladi. Davom etasizmi?",
        inline([
            [("🗑 Ha, o'chirish", f"asvc:catdelok:{cat}")],
            [("⬅️ Yo'q, orqaga", f"asvc:cat:{cat}")],
        ]),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("asvc:catdelok:"))
async def adm_cat_del_ok(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    cat = cb.data.split(":")[2]
    with closing(db()) as c:
        n = c.execute("DELETE FROM services WHERE cat=?", (cat,)).rowcount
    await render_services_root(cb, f"🗑 Yo'nalish o'chirildi ({n} ta xizmat).")
    await cb.answer("O'chirildi")


@router.callback_query(F.data.startswith("asvc:del:"))
async def svc_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    sid = int(cb.data.split(":")[2])
    with closing(db()) as c:
        sv = c.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()
    if not sv:
        return await cb.answer("Topilmadi", show_alert=True)
    await edit(
        cb,
        f"⚠️ <b>{esc(sv['name'])}</b> xizmatini o'chirasizmi?\n"
        "Buyurtmalar tarixi saqlanadi. Vaqtincha yopmoqchi bo'lsangiz, o'chirmasdan «Faol / nofaol» tugmasidan foydalaning.",
        inline([
            [("🗑 Ha, o'chirish", f"asvc:delok:{sid}")],
            [("⬅️ Yo'q, orqaga", f"asvc:item:{sid}")],
        ]),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("asvc:delok:"))
async def svc_del_ok(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    sid = int(cb.data.split(":")[2])
    with closing(db()) as c:
        sv = c.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()
        if not sv:
            return await cb.answer("Topilmadi", show_alert=True)
        c.execute("DELETE FROM services WHERE id=?", (sid,))
    await render_service_cat(cb, sv["cat"], f"🗑 «{esc(sv['name'])}» o'chirildi.")
    await cb.answer("O'chirildi")


async def render_service_item(cb, sid):
    with closing(db()) as c:
        s = c.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()
    if not s:
        return await cb.answer("Topilmadi", show_alert=True)
    kb = inline([
        [("💰 Narxni o'zgartirish", f"asvc:price:{sid}"), ("⏱ Davomiylik", f"asvc:dur:{sid}")],
        [("✏️ Nomini o'zgartirish", f"asvc:name:{sid}"), ("👩‍🎨 Ustani o'zgartirish", f"asvc:master:{sid}")],
        [("🔁 Faol / nofaol", f"asvc:toggle:{sid}"), ("🗑 O'chirish", f"asvc:del:{sid}")],
        [("⬅️ Orqaga", f"asvc:cat:{s['cat']}")],
    ])
    await edit(
        cb,
        f"<b>{esc(s['name'])}</b>\n"
        f"Narx: {fmt_price(s['price'])}\n"
        f"Davomiylik: {s['duration']} daqiqa\n"
        f"Usta: {esc(master_name(s['master']))} (<code>{esc(s['master'])}</code>)\n"
        f"Holat: {'Faol' if s['active'] else 'Nofaol'}",
        kb,
    )


@router.callback_query(F.data.startswith("asvc:item:"))
async def adm_service_item(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_service_item(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("asvc:price:"))
async def svc_price(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await ask_admin_value(cb, state, "Yangi narxni so'mda yuboring (masalan: 150000):", "price", int(cb.data.split(":")[2]))


@router.callback_query(F.data.startswith("asvc:dur:"))
async def svc_duration(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await ask_admin_value(cb, state, "Davomiylikni daqiqada yuboring (30, 60, 90...):", "duration", int(cb.data.split(":")[2]))


@router.callback_query(F.data.startswith("asvc:name:"))
async def svc_name(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await ask_admin_value(cb, state, "Yangi xizmat nomini yuboring:", "name", int(cb.data.split(":")[2]))


@router.callback_query(F.data.startswith("asvc:master:"))
async def svc_master(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    keys = ", ".join(f"<code>{esc(m['mkey'])}</code>" for m in masters())
    await ask_admin_value(
        cb, state,
        f"Xizmat uchun yangi usta kalitini yuboring.\nMavjud kalitlar: {keys}",
        "svc_master", int(cb.data.split(":")[2]),
    )


@router.callback_query(F.data.startswith("asvc:toggle:"))
async def svc_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    sid = int(cb.data.split(":")[2])
    with closing(db()) as c:
        c.execute("UPDATE services SET active=1-active WHERE id=?", (sid,))
    await render_service_item(cb, sid)
    await cb.answer("Holat o'zgartirildi")


# ----------------------------- ADMIN: MASTERS -----------------------------
async def render_masters_list(cb, notice=""):
    kb = InlineKeyboardBuilder()
    for m in masters():
        st = "🟢" if m["active"] else "⚪"
        kb.button(text=f"{st} {m['name']} ({hm(m['open_min'])}–{hm(m['close_min'])})", callback_data=f"amast:item:{m['mkey']}")
    kb.button(text="➕ Yangi usta qo'shish", callback_data="amast:add")
    kb.button(text="⬅️ Orqaga", callback_data="adm:back")
    kb.adjust(1)
    await edit(cb, (notice + "\n\n" if notice else "") + "👩‍🎨 <b>Ustalar ro'yxati:</b>", kb.as_markup())


@router.callback_query(F.data == "adm:masters")
async def adm_masters(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_masters_list(cb)
    await cb.answer()


async def render_master_item(cb, mkey):
    m = master_by_key(mkey)
    if not m:
        return await cb.answer("Usta topilmadi", show_alert=True)
    kb = inline([
        [("🆔 Telegram ID biriktirish", f"amast:tg:{mkey}"), ("🕒 Ish vaqti", f"amast:hours:{mkey}")],
        [("✏️ Ismi", f"amast:name:{mkey}"), ("🏷 Yo'nalishlar", f"amast:cats:{mkey}")],
        [("🔁 Faol / nofaol", f"amast:toggle:{mkey}"), ("🗑 O'chirish", f"amast:del:{mkey}")],
        [("⬅️ Orqaga", "adm:masters")],
    ])
    await edit(
        cb,
        f"👩‍🎨 <b>{esc(m['name'])}</b> (<code>{esc(m['mkey'])}</code>)\n"
        f"TG ID: <code>{m['tg_id'] or 'Biriktirilmagan'}</code>\n"
        f"Yo'nalishlar: <code>{esc(m['cats'])}</code>\n"
        f"Xizmatlar soni: {len([x for x in services(active_only=False) if x['master'] == mkey])}\n"
        f"Ish vaqti: {hm(m['open_min'])}–{hm(m['close_min'])}\n"
        f"Ish kunlari: {workdays_label(m['workdays'])}\n"
        f"Holat: {'Faol' if m['active'] else 'Nofaol'}\n\n"
        "ℹ️ Usta ish soatlarini o'zi ham /usta panelidan o'zgartira oladi.",
        kb,
    )


@router.callback_query(F.data.startswith("amast:item:"))
async def adm_master_item(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_master_item(cb, cb.data.split(":", 2)[2])
    await cb.answer()


@router.callback_query(F.data == "amast:add")
async def adm_master_add(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await ask_admin_value(
        cb,
        state,
        "Yangi ustani kiriting:\n<code>kalit | Ism | tg_id(yoki 0) | yo_nalishlar</code>\n"
        "Masalan: <code>dilnoza | Dilnoza | 0 | manikur,pedikur</code>",
        "add_master",
    )


@router.callback_query(F.data.startswith("amast:tg:"))
async def adm_master_tg(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    await ask_admin_value(
        cb, state,
        f"<b>{esc(master_name(mkey))}</b> uchun Telegram ID yuboring (olib tashlash uchun 0):",
        "master_tg", extra={"mkey": mkey},
    )


@router.callback_query(F.data.startswith("amast:hours:"))
async def adm_master_hours(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    await ask_admin_value(
        cb, state,
        "Ish vaqti va kunlarini yuboring (masalan: <code>09:00-20:00 | 0,1,2,3,4,5</code>).\n"
        "Kunlar: 0=Du, 1=Se, 2=Ch, 3=Pa, 4=Ju, 5=Sh, 6=Ya",
        "master_hours", extra={"mkey": mkey},
    )


@router.callback_query(F.data.startswith("amast:toggle:"))
async def adm_master_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    with closing(db()) as c:
        c.execute("UPDATE masters SET active=1-active WHERE mkey=?", (mkey,))
    await render_master_item(cb, mkey)
    await cb.answer("Holat o'zgartirildi")


@router.callback_query(F.data.startswith("amast:name:"))
async def adm_master_name(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    await ask_admin_value(
        cb, state, f"<b>{esc(master_name(mkey))}</b> uchun yangi ismni yuboring:",
        "master_name", extra={"mkey": mkey},
    )


@router.callback_query(F.data.startswith("amast:cats:"))
async def adm_master_cats(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    m = master_by_key(mkey)
    await ask_admin_value(
        cb, state,
        f"Yo'nalish kodlarini vergul bilan yuboring.\nHozirgi: <code>{esc(m['cats'] if m else '')}</code>\n"
        "Masalan: <code>manikur,pedikur</code>",
        "master_cats", extra={"mkey": mkey},
    )


def _future_active_filter():
    now = now_tz()
    today = now.strftime("%Y-%m-%d")
    return today, now.hour * 60 + now.minute


@router.callback_query(F.data.startswith("amast:del:"))
async def adm_master_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    m = master_by_key(mkey)
    if not m:
        return await cb.answer("Usta topilmadi", show_alert=True)
    today, now_min = _future_active_filter()
    with closing(db()) as c:
        n_book = c.execute(
            """SELECT COUNT(*) FROM bookings WHERE master=? AND status='active'
               AND (day > ? OR (day = ? AND start_min >= ?))""",
            (mkey, today, today, now_min),
        ).fetchone()[0]
        n_svc = c.execute("SELECT COUNT(*) FROM services WHERE master=?", (mkey,)).fetchone()[0]
    await edit(
        cb,
        f"⚠️ <b>{esc(m['name'])}</b> ustasi o'chiriladi.\n\n"
        f"• Kelgusi faol buyurtmalar: <b>{n_book}</b> (bekor qilinadi, mijozlarga xabar boradi)\n"
        f"• Xizmatlari: <b>{n_svc}</b> (nofaol qilinadi, keyin boshqa ustaga biriktirishingiz mumkin)\n"
        "• Tanaffus va dam olish kunlari o'chiriladi\n"
        "• O'tgan buyurtmalar tarixi saqlanadi\n\n"
        "Vaqtincha yopmoqchi bo'lsangiz, o'chirmasdan «Faol / nofaol» dan foydalaning. Davom etasizmi?",
        inline([
            [("🗑 Ha, o'chirish", f"amast:delok:{mkey}")],
            [("⬅️ Yo'q, orqaga", f"amast:item:{mkey}")],
        ]),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("amast:delok:"))
async def adm_master_del_ok(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    mkey = cb.data.split(":", 2)[2]
    m = master_by_key(mkey)
    if not m:
        return await cb.answer("Usta topilmadi", show_alert=True)
    today, now_min = _future_active_filter()
    cond = "master=? AND status='active' AND (day > ? OR (day = ? AND start_min >= ?))"
    args = (mkey, today, today, now_min)
    with closing(db()) as c:
        rows = c.execute(f"SELECT * FROM bookings WHERE {cond} ORDER BY day, start_min", args).fetchall()
        c.execute(f"UPDATE bookings SET status='cancelled' WHERE {cond}", args)
    for r in rows:  # usta hali o'chirilmagan, matnda ismi to'g'ri chiqadi
        try:
            await bot.send_message(
                r["user_id"],
                f"❌ Afsuski, buyurtmangiz (#{r['id']}) bekor qilindi: usta ish faoliyatini to'xtatdi. "
                "Iltimos, boshqa vaqtga qayta yoziling.\n\n" + booking_text(r),
            )
        except Exception:
            logging.warning("Mijozga xabar yuborilmadi (#%s)", r["id"])
    with closing(db()) as c:
        c.execute("DELETE FROM breaks WHERE master=?", (mkey,))
        c.execute("UPDATE services SET active=0 WHERE master=?", (mkey,))
        c.execute("DELETE FROM masters WHERE mkey=?", (mkey,))
    if m["tg_id"] and m["tg_id"] not in ADMIN_IDS:
        try:
            await bot.send_message(m["tg_id"], "ℹ️ Sizning usta profilingiz o'chirildi.")
        except Exception:
            pass
    await render_masters_list(cb, f"🗑 «{esc(m['name'])}» o'chirildi. Bekor qilingan buyurtmalar: {len(rows)}.")
    await cb.answer("O'chirildi")


# ----------------------------- ADMIN: SCHEDULE, SETTINGS -----------------------------
@router.callback_query(F.data == "adm:schedule")
async def adm_schedule(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    today = now_tz().date().isoformat()
    lines = ["🕒 <b>Ustalar ish jadvali</b>\n"]
    for m in masters():
        n = len(day_rows(today, m["mkey"]))
        off = " · 🔴 bugun dam" if day_off(m["mkey"], today) else ""
        lines.append(
            f"{'🟢' if m['active'] else '⚪'} <b>{esc(m['name'])}</b>: "
            f"{hm(m['open_min'])}–{hm(m['close_min'])}, {workdays_label(m['workdays'])}{off} · bugun {n} ta"
        )
    await edit(cb, "\n".join(lines), inline([
        [("📅 Bugungi buyurtmalar", "adm:today")],
        [("⬅️ Orqaga", "adm:back")],
    ]))
    await cb.answer()


@router.callback_query(F.data == "adm:today")
async def adm_today(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    today = now_tz().date().isoformat()
    rows = day_rows(today)
    head = f"📅 <b>Bugungi buyurtmalar ({pretty_day(today)})</b>"
    txt = (
        head + "\n\n" + join_limited([booking_text(r, True) for r in rows])
        if rows
        else head + "\nFaol buyurtmalar yo'q."
    )
    await edit(cb, txt, inline([[("⬅️ Orqaga", "adm:schedule")]]))
    await cb.answer()


@router.callback_query(F.data == "adm:settings")
async def adm_settings(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    rem = setting("reminder_minutes")
    rem_txt = "o'chirilgan" if rem == "0" else f"{esc(rem)} daqiqa oldin"
    cl = int(setting("cancel_limit", "0"))
    cl_txt = "cheklov yo'q" if cl == 0 else f"vizitdan {cl} daqiqa oldingacha"
    bk_txt = "yoqilgan" if setting("backup_on", "1") == "1" else "o'chirilgan"
    txt = (
        f"⚙️ <b>Salon sozlamalari</b>\n"
        f"Nomi: {esc(salon_title())}\n"
        f"Telefon: {esc(setting('salon_phone'))}\n"
        f"Manzil: {esc(setting('salon_address'))}\n"
        f"Oldindan yozilish: {esc(setting('days_ahead'))} kun\n"
        f"Vaqt oralig'i (interval): {esc(setting('step'))} daqiqa\n"
        f"Minimal oldindan yozilish: {esc(setting('min_lead'))} daqiqa\n"
        f"Eslatma: {rem_txt}\n"
        f"Kunlik xulosa: {int(setting('summary_hour', 8)):02d}:{int(setting('summary_minute', 30)):02d}\n"
        f"Mijoz bekor qila oladi: {cl_txt}\n"
        f"Kunlik avto-zaxira ({BACKUP_HOUR}:00 dan keyin): {bk_txt}"
    )
    kb = inline([
        [("✏️ Salon nomi", "aset:salon_name"), ("📞 Telefon", "aset:salon_phone")],
        [("📍 Manzil", "aset:salon_address"), ("📅 Kunlar soni", "aset:days_ahead")],
        [("⏱ Interval", "aset:step"), ("🕘 Minimal oldindan", "aset:min_lead")],
        [("🔔 Eslatma vaqti", "aset:reminder_minutes"), ("⏰ Xulosa vaqti", "aset:summary_time")],
        [("⛔ Bekor qilish limiti", "aset:cancel_limit"), ("💾 Avto-zaxira", "aset:backup_toggle")],
        [("⬅️ Orqaga", "adm:back")],
    ])
    await edit(cb, txt, kb)
    await cb.answer()


@router.callback_query(F.data.startswith("aset:"))
async def adm_set_ask(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    key = cb.data.split(":", 1)[1]
    if key == "backup_toggle":
        set_setting("backup_on", "0" if setting("backup_on", "1") == "1" else "1")
        await adm_settings(cb)
        return
    prompts = {
        "salon_name": "Yangi salon nomini yuboring:",
        "salon_phone": "Yangi telefon raqamini yuboring:",
        "salon_address": "Yangi manzilni yuboring:",
        "days_ahead": "Necha kun oldinga yozilish mumkinligini kiriting (1–60):",
        "summary_time": "Kunlik xulosa vaqtini HH:MM formatda kiriting (masalan: 08:30):",
        "step": "Vaqt oralig'ini daqiqada kiriting (10–120). Masalan: 30 bo'lsa 09:00, 09:30, 10:00…",
        "min_lead": "Mijoz hozirdan kamida necha daqiqa keyingi vaqtga yozilishi mumkin (0–1440)? Masalan: 30",
        "reminder_minutes": "Vizitdan necha daqiqa oldin mijozga eslatma yuborilsin (10–1440)? O'chirish uchun 0 yozing.",
        "cancel_limit": "Mijoz vizitdan necha daqiqa oldingacha o'zi bekor qila oladi (0–10080)? 0 = cheklovsiz. Masalan: 120",
    }
    await ask_admin_value(cb, state, prompts.get(key, "Yangi qiymatni yuboring:"), "setting", extra={"key": key})


def admin_apply(action, data, sid, val):
    """Qiymatni saqlaydi. Xato bo'lsa xato matnini, bo'lmasa None qaytaradi."""
    with closing(db()) as c:
        if action == "price":
            if not val.isdigit() or int(val) <= 0:
                return "Musbat butun son kiriting."
            c.execute("UPDATE services SET price=? WHERE id=?", (int(val), sid))
        elif action == "duration":
            if not val.isdigit() or int(val) < 10:
                return "Kamida 10 daqiqa kiriting."
            c.execute("UPDATE services SET duration=? WHERE id=?", (int(val), sid))
        elif action == "name":
            if not 2 <= len(val) <= 80:
                return "Nom 2–80 belgidan iborat bo'lsin."
            c.execute("UPDATE services SET name=? WHERE id=?", (val, sid))
        elif action == "svc_master":
            key = val.lower()
            if not c.execute("SELECT 1 FROM masters WHERE mkey=?", (key,)).fetchone():
                return f"'{esc(val)}' kalitli usta topilmadi."
            c.execute("UPDATE services SET master=? WHERE id=?", (key, sid))
        elif action == "add_service":
            parts = [p.strip() for p in val.split("|")]
            if len(parts) != 6:
                return "Format noto'g'ri. 6 ta maydonni | belgisi bilan ajrating."
            cat_code, cat_title, s_name, s_price, s_dur, m_key = parts
            cat_code = cat_code.lower()
            if not re.fullmatch(r"[a-z0-9_]{2,20}", cat_code):
                return "Yo'nalish kodi faqat lotin harf, raqam va _ dan iborat bo'lsin (masalan: manikur)."
            if not 2 <= len(s_name) <= 80 or not cat_title:
                return "Xizmat va yo'nalish nomi bo'sh bo'lmasin."
            if not s_price.isdigit() or not s_dur.isdigit() or int(s_price) <= 0 or int(s_dur) < 10:
                return "Narx va davomiylik noto'g'ri."
            if not c.execute("SELECT 1 FROM masters WHERE mkey=?", (m_key.lower(),)).fetchone():
                return f"'{esc(m_key)}' kalitli usta topilmadi."
            c.execute(
                "INSERT INTO services(cat, title, name, price, duration, master, active) VALUES(?, ?, ?, ?, ?, ?, 1)",
                (cat_code, cat_title, s_name, int(s_price), int(s_dur), m_key.lower()),
            )
        elif action == "add_service_to":
            parts = [p.strip() for p in val.split("|")]
            if len(parts) not in (3, 4):
                return "Format: Xizmat nomi | Narx | Davomiylik | usta_kaliti (oxirgisi ixtiyoriy)"
            s_name, s_price, s_dur = parts[:3]
            cat_code = data["cat"]
            base = c.execute(
                "SELECT title, master FROM services WHERE cat=? ORDER BY id LIMIT 1", (cat_code,)
            ).fetchone()
            if not base:
                return "Yo'nalish topilmadi."
            m_key = parts[3].lower() if len(parts) == 4 and parts[3] else base["master"]
            if not 2 <= len(s_name) <= 80:
                return "Xizmat nomi 2–80 belgidan iborat bo'lsin."
            if not s_price.isdigit() or not s_dur.isdigit() or int(s_price) <= 0 or int(s_dur) < 10:
                return "Narx va davomiylik noto'g'ri."
            if not c.execute("SELECT 1 FROM masters WHERE mkey=?", (m_key,)).fetchone():
                return f"'{esc(m_key)}' kalitli usta topilmadi."
            c.execute(
                "INSERT INTO services(cat, title, name, price, duration, master, active) VALUES(?, ?, ?, ?, ?, ?, 1)",
                (cat_code, base["title"], s_name, int(s_price), int(s_dur), m_key),
            )
        elif action == "cat_title":
            if not 2 <= len(val) <= 40:
                return "Nom 2–40 belgidan iborat bo'lsin."
            c.execute("UPDATE services SET title=? WHERE cat=?", (val, data["cat"]))
        elif action == "master_name":
            if not 2 <= len(val) <= 40:
                return "Ism 2–40 belgidan iborat bo'lsin."
            c.execute("UPDATE masters SET name=? WHERE mkey=?", (val, data["mkey"]))
        elif action == "master_cats":
            codes = [x.strip().lower() for x in val.split(",") if x.strip()]
            if not codes or any(not re.fullmatch(r"[a-z0-9_]{2,20}", x) for x in codes):
                return "Yo'nalish kodlarini vergul bilan yozing (masalan: manikur,pedikur)."
            c.execute("UPDATE masters SET cats=? WHERE mkey=?", (",".join(codes), data["mkey"]))
        elif action == "add_master":
            parts = [p.strip() for p in val.split("|")]
            if len(parts) != 4:
                return "Format noto'g'ri: kalit | Ism | tg_id | yo_nalishlar"
            m_key, m_name, tg_raw, cats_raw = parts
            m_key = m_key.lower()
            if not re.fullmatch(r"[a-z0-9_]{2,20}", m_key):
                return "Usta kaliti faqat lotin harf, raqam va _ dan iborat bo'lsin (masalan: dilnoza)."
            if not m_name:
                return "Usta ismi bo'sh bo'lmasin."
            tg_val = int(tg_raw) if tg_raw.isdigit() and int(tg_raw) > 0 else None
            c.execute(
                """INSERT INTO masters(mkey, name, tg_id, cats) VALUES(?, ?, ?, ?)
                   ON CONFLICT(mkey) DO UPDATE SET
                     name=excluded.name, tg_id=excluded.tg_id, cats=excluded.cats, active=1""",
                (m_key, m_name, tg_val, cats_raw.lower().replace(" ", "")),
            )
        elif action == "master_tg":
            if not val.isdigit():
                return "Raqamli Telegram ID kiriting."
            tg_val = int(val)
            c.execute(
                "UPDATE masters SET tg_id=? WHERE mkey=?",
                (tg_val if tg_val > 0 else None, data["mkey"]),
            )
        elif action == "master_hours":
            parts = [p.strip() for p in val.split("|")]
            o_min, c_min = parse_range(parts[0])
            if c_min <= o_min:
                return "Yopilish vaqti ochilish vaqtidan keyin bo'lishi kerak."
            w_days = parse_workdays(parts[1]) if len(parts) > 1 else "0,1,2,3,4,5,6"
            c.execute(
                "UPDATE masters SET open_min=?, close_min=?, workdays=? WHERE mkey=?",
                (o_min, c_min, w_days, data["mkey"]),
            )
        elif action == "setting":
            s_key = data["key"]
            if s_key == "days_ahead":
                if not val.isdigit() or not 1 <= int(val) <= 60:
                    return "1 dan 60 gacha son kiriting."
                set_setting("days_ahead", int(val))
            elif s_key == "step":
                if not val.isdigit() or not 10 <= int(val) <= 120:
                    return "10 dan 120 gacha son kiriting."
                set_setting("step", int(val))
            elif s_key == "min_lead":
                if not val.isdigit() or not 0 <= int(val) <= 1440:
                    return "0 dan 1440 gacha son kiriting."
                set_setting("min_lead", int(val))
            elif s_key == "reminder_minutes":
                if not val.isdigit() or not (int(val) == 0 or 10 <= int(val) <= 1440):
                    return "0 (o'chirish) yoki 10 dan 1440 gacha son kiriting."
                set_setting("reminder_minutes", int(val))
            elif s_key == "cancel_limit":
                if not val.isdigit() or not 0 <= int(val) <= 10080:
                    return "0 dan 10080 gacha son kiriting."
                set_setting("cancel_limit", int(val))
            elif s_key == "summary_time":
                try:
                    t_min = parse_hm(val)
                except ValueError:
                    return "HH:MM formatda kiriting, masalan: 08:30"
                set_setting("summary_hour", t_min // 60)
                set_setting("summary_minute", t_min % 60)
                set_setting("last_summary_day", "")
            elif s_key in ("salon_name", "salon_phone", "salon_address"):
                if not 2 <= len(val) <= 100:
                    return "2–100 belgi kiriting."
                set_setting(s_key, val)
            else:
                return "Noma'lum sozlama."
    return None


@router.message(Flow.setting_value, F.text)
async def apply_admin_value(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    data = await state.get_data()
    try:
        err = admin_apply(data.get("action"), data, data.get("sid"), m.text.strip())
    except sqlite3.IntegrityError:
        err = "Bu ma'lumot allaqachon mavjud (masalan, bu Telegram ID boshqa ustaga biriktirilgan)."
    except ValueError:
        err = "Format noto'g'ri. Namunaga qarab qayta yuboring yoki /cancel bosing."
    if err:
        return await m.answer(err)
    await state.clear()
    await m.answer("✅ Saqlandi.", reply_markup=admin_menu())


# ----------------------------- ADMIN: STATS, BOOKINGS, CLIENTS -----------------------------
STATS_PERIODS = {"today": "Bugun", "week": "7 kun", "month": "30 kun", "future": "Kelgusi", "all": "Hammasi"}


def stats_range(period):
    today = now_tz().date()
    if period == "today":
        return today.isoformat(), today.isoformat()
    if period == "week":
        return (today - timedelta(days=6)).isoformat(), today.isoformat()
    if period == "month":
        return (today - timedelta(days=29)).isoformat(), today.isoformat()
    if period == "future":
        return today.isoformat(), "9999-99-99"
    return "0000-00-00", "9999-99-99"


@router.callback_query(F.data.startswith("adm:stats"))
async def adm_stats(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    parts = cb.data.split(":")
    period = parts[2] if len(parts) > 2 and parts[2] in STATS_PERIODS else "all"
    a, b = stats_range(period)
    today = now_tz().date().isoformat()
    with closing(db()) as c:
        by_status = {
            r["status"]: (r["n"], r["s"])
            for r in c.execute(
                """SELECT status, COUNT(*) n, COALESCE(SUM(price), 0) s FROM bookings
                   WHERE day BETWEEN ? AND ? GROUP BY status""",
                (a, b),
            )
        }
        unmarked = c.execute(
            "SELECT COUNT(*) FROM bookings WHERE status='active' AND day < ? AND day BETWEEN ? AND ?",
            (today, a, b),
        ).fetchone()[0]
        per_master = c.execute(
            """SELECT master, COUNT(*) n, COALESCE(SUM(price), 0) s FROM bookings
               WHERE status='done' AND day BETWEEN ? AND ? GROUP BY master ORDER BY s DESC""",
            (a, b),
        ).fetchall()
        top = c.execute(
            """SELECT services, COUNT(*) n FROM bookings
               WHERE status != 'cancelled' AND day BETWEEN ? AND ?
               GROUP BY services ORDER BY n DESC LIMIT 5""",
            (a, b),
        ).fetchall()

    def g(k):
        return by_status.get(k, (0, 0))

    done_n, done_s = g("done")
    act_n, act_s = g("active")
    lines = [
        f"📊 <b>Statistika — {STATS_PERIODS[period]}</b>",
        f"✅ Bajarilgan: {done_n} ta · {fmt_price(done_s)}",
        f"⏳ Faol / kutilayotgan: {act_n} ta · {fmt_price(act_s)}",
        f"🚫 Kelmagan: {g('noshow')[0]}",
        f"❌ Bekor qilingan: {g('cancelled')[0]}",
    ]
    if unmarked:
        lines.append(f"⚠️ Belgilanmagan o'tgan buyurtmalar: {unmarked} (Keldi/Kelmadi tanlanmagan)")
    if per_master:
        lines.append("\n👩‍🎨 <b>Ustalar bo'yicha (bajarilgan):</b>")
        lines += [f"• {esc(master_name(r['master']))}: {r['n']} ta · {fmt_price(r['s'])}" for r in per_master]
    if top:
        lines.append("\n🔥 <b>Eng ko'p so'ralgan xizmatlar:</b>")
        lines += [f"• {esc(r['services'])}: {r['n']} marta" for r in top]
    kb = inline([
        [(("• " if p == period else "") + lbl, f"adm:stats:{p}") for p, lbl in STATS_PERIODS.items()],
        [("⬅️ Orqaga", "adm:back")],
    ])
    await edit(cb, "\n".join(lines), kb)
    await cb.answer()


@router.callback_query(F.data == "adm:bookings")
async def adm_bookings(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    now = now_tz()
    today = now.strftime("%Y-%m-%d")
    with closing(db()) as c:
        rows = c.execute(
            """SELECT * FROM bookings WHERE status='active'
               AND (day > ? OR (day = ? AND start_min >= ?))
               ORDER BY day, start_min LIMIT 10""",
            (today, today, now.hour * 60 + now.minute),
        ).fetchall()
    if not rows:
        await edit(cb, "📋 Faol buyurtmalar yo'q.", inline([[("⬅️ Orqaga", "adm:back")]]))
        return await cb.answer()
    await edit(cb, "📋 <b>Yaqin buyurtmalar:</b>", inline([[("⬅️ Orqaga", "adm:back")]]))
    for r in rows:
        await cb.message.answer(
            booking_text(r, True),
            reply_markup=booking_kb(r, "a"),
        )
    await cb.answer()


async def cancel_booking_common(cb, bot, bid, by_staff_key=None):
    """Buyurtmani bekor qiladi. by_staff_key berilsa, faqat shu ustaning buyurtmasi."""
    with closing(db()) as c:
        r = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
        if not r or r["status"] != "active" or (by_staff_key and r["master"] != by_staff_key):
            await cb.answer("Buyurtma topilmadi yoki allaqachon bekor qilingan.", show_alert=True)
            return None
        c.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,))
    try:
        await bot.send_message(
            r["user_id"],
            f"❌ Afsuski, salon buyurtmangizni (#{bid}) bekor qildi.\n\n" + booking_text(r),
        )
    except Exception:
        logging.warning("Mijozga xabar yuborilmadi")
    return r


@router.callback_query(F.data.startswith("acancel:"))
async def adm_cancel_booking(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    r = await cancel_booking_common(cb, bot, int(cb.data.split(":")[1]))
    if not r:
        return
    await edit(cb, booking_text(r, True) + "\n\n❌ Admin tomonidan bekor qilindi")
    await notify_master(bot, r["master"], "❌ <b>Buyurtma bekor qilindi</b>\n" + booking_text(r, True))
    await cb.answer("Bekor qilindi")


@router.callback_query(F.data.startswith("scancel:"))
async def staff_cancel_booking(cb: CallbackQuery, bot: Bot):
    mkey = staff_key(cb.from_user.id)
    if not mkey:
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    r = await cancel_booking_common(cb, bot, int(cb.data.split(":")[1]), by_staff_key=mkey)
    if not r:
        return
    await edit(cb, booking_text(r, True) + "\n\n❌ Usta tomonidan bekor qilindi")
    await notify_admins(bot, f"❌ {esc(master_name(mkey))} buyurtmani bekor qildi:\n" + booking_text(r, True))
    await cb.answer("Bekor qilindi")


async def mark_booking(cb, bot, bid, status, staff_mkey=None):
    """Buyurtmani 'done' yoki 'noshow' deb belgilaydi."""
    with closing(db()) as c:
        r = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
        if not r or r["status"] != "active" or (staff_mkey and r["master"] != staff_mkey):
            await cb.answer("Buyurtma topilmadi yoki holati o'zgargan.", show_alert=True)
            return None
        if booking_start_dt(r) > now_tz():
            await cb.answer("Bu buyurtmaning vaqti hali kelmagan.", show_alert=True)
            return None
        c.execute("UPDATE bookings SET status=? WHERE id=?", (status, bid))
        r = c.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    await edit(cb, booking_text(r, True))
    if status == "done":
        try:
            await bot.send_message(r["user_id"], f"🌸 Tashrifingiz uchun rahmat, {esc(r['name'])}! Sizni yana kutamiz.")
        except Exception:
            pass
    await cb.answer("Belgilandi")
    return r


@router.callback_query(F.data.startswith("adone:"))
async def a_done(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await mark_booking(cb, bot, int(cb.data.split(":")[1]), "done")


@router.callback_query(F.data.startswith("anoshow:"))
async def a_noshow(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await mark_booking(cb, bot, int(cb.data.split(":")[1]), "noshow")


@router.callback_query(F.data.startswith("sdone:"))
async def s_done(cb: CallbackQuery, bot: Bot):
    mkey = staff_key(cb.from_user.id)
    if not mkey:
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await mark_booking(cb, bot, int(cb.data.split(":")[1]), "done", staff_mkey=mkey)


@router.callback_query(F.data.startswith("snoshow:"))
async def s_noshow(cb: CallbackQuery, bot: Bot):
    mkey = staff_key(cb.from_user.id)
    if not mkey:
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await mark_booking(cb, bot, int(cb.data.split(":")[1]), "noshow", staff_mkey=mkey)


# ---- sana bo'yicha ko'rish
@router.callback_query(F.data == "adm:bydate")
async def adm_bydate(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    today = now_tz().date()
    kb = InlineKeyboardBuilder()
    for i in range(-3, int(setting("days_ahead", DAYS_AHEAD_DEFAULT)) + 1):
        d = today + timedelta(days=i)
        n = len(day_rows_all(d.isoformat()))
        kb.button(
            text=f"{WEEKDAY_NAMES[d.weekday()]} {d.strftime('%d.%m')}" + (f" ({n})" if n else ""),
            callback_data=f"adm:day:{d.isoformat()}",
        )
    kb.adjust(3)
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm:back"))
    await edit(cb, "📆 <b>Sanani tanlang</b> (qavsda — buyurtmalar soni):", kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("adm:day:"))
async def adm_day(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    iso = cb.data.split(":", 2)[2]
    try:
        datetime.strptime(iso, "%Y-%m-%d")
    except ValueError:
        return await cb.answer("Sana noto'g'ri", show_alert=True)
    rows = day_rows_all(iso)
    await edit(
        cb,
        f"📆 <b>{pretty_day(iso)}</b> — {len(rows)} ta buyurtma",
        inline([[("⬅️ Sanalarga", "adm:bydate")]]),
    )
    for r in rows[:30]:
        await cb.message.answer(booking_text(r, True), reply_markup=booking_kb(r, "a"))
    if len(rows) > 30:
        await cb.message.answer(f"… yana {len(rows) - 30} ta buyurtma bor.")
    await cb.answer()


# ---- bloklash
@router.callback_query(F.data.startswith("ablock:"))
async def a_block(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    uid = int(cb.data.split(":")[1])
    if uid in ADMIN_IDS:
        return await cb.answer("Adminni bloklab bo'lmaydi", show_alert=True)
    with closing(db()) as c:
        c.execute(
            "INSERT OR REPLACE INTO blocked(user_id, reason, created_at) VALUES(?, '', ?)",
            (uid, now_tz().isoformat()),
        )
    await cb.answer("Mijoz bloklandi. Endi u onlayn yozila olmaydi.", show_alert=True)


async def render_blocked(cb):
    with closing(db()) as c:
        rows = c.execute(
            """SELECT b.user_id, c.name, c.phone FROM blocked b
               LEFT JOIN clients c ON c.user_id = b.user_id ORDER BY b.created_at DESC LIMIT 30"""
        ).fetchall()
    if not rows:
        return await edit(cb, "🚫 Bloklangan mijozlar yo'q.", inline([[("⬅️ Orqaga", "adm:back")]]))
    kb = InlineKeyboardBuilder()
    for r in rows:
        who = f"{r['name']} {r['phone']}" if r["name"] else str(r["user_id"])
        kb.button(text=f"✅ {who} — blokdan chiqarish", callback_data=f"aunblock:{r['user_id']}")
    kb.adjust(1)
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="adm:back"))
    await edit(cb, "🚫 <b>Bloklangan mijozlar</b> (blokdan chiqarish uchun bosing):", kb.as_markup())


@router.callback_query(F.data == "adm:blocked")
async def adm_blocked(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await render_blocked(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("aunblock:"))
async def a_unblock(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    with closing(db()) as c:
        c.execute("DELETE FROM blocked WHERE user_id=?", (int(cb.data.split(":")[1]),))
    await render_blocked(cb)
    await cb.answer("Blokdan chiqarildi")


@router.message(Command("block"))
async def block_cmd(m: Message, command: CommandObject):
    if not is_admin(m.from_user.id):
        return
    parts = (command.args or "").split(maxsplit=1)
    if not parts or not parts[0].isdigit():
        return await m.answer("Format: <code>/block 123456789 sabab</code>")
    uid = int(parts[0])
    if uid in ADMIN_IDS:
        return await m.answer("Adminni bloklab bo'lmaydi.")
    with closing(db()) as c:
        c.execute(
            "INSERT OR REPLACE INTO blocked(user_id, reason, created_at) VALUES(?, ?, ?)",
            (uid, parts[1] if len(parts) > 1 else "", now_tz().isoformat()),
        )
    await m.answer(f"🚫 {uid} bloklandi.")


@router.message(Command("unblock"))
async def unblock_cmd(m: Message, command: CommandObject):
    if not is_admin(m.from_user.id):
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await m.answer("Format: <code>/unblock 123456789</code>")
    with closing(db()) as c:
        c.execute("DELETE FROM blocked WHERE user_id=?", (int(arg),))
    await m.answer(f"✅ {arg} blokdan chiqarildi.")


# ---- telefon bo'yicha qidirish
@router.message(Command("find"))
async def find_cmd(m: Message, command: CommandObject):
    if not is_admin(m.from_user.id):
        return
    q = re.sub(r"\D", "", command.args or "")
    if len(q) < 4:
        return await m.answer("Format: <code>/find 901234567</code> (kamida 4 ta raqam)")
    with closing(db()) as c:
        cl = c.execute(
            "SELECT * FROM clients WHERE REPLACE(phone, '+', '') LIKE ? LIMIT 5", (f"%{q}%",)
        ).fetchall()
        rows = c.execute(
            """SELECT * FROM bookings WHERE REPLACE(phone, '+', '') LIKE ?
               ORDER BY day DESC, start_min DESC LIMIT 10""",
            (f"%{q}%",),
        ).fetchall()
    if not cl and not rows:
        return await m.answer("Hech narsa topilmadi.")
    blocks = []
    for r in cl:
        blocks.append(
            f"👤 <b>{esc(r['name'])}</b> · {esc(r['phone'])}\nID: <code>{r['user_id']}</code> · tashriflar: {r['visits']}"
        )
    blocks += [booking_text(r, True) for r in rows]
    await m.answer(join_limited(blocks))


# ---- CSV hisobot
@router.callback_query(F.data == "adm:export")
async def adm_export(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM bookings ORDER BY day, start_min").fetchall()
    names = {x["mkey"]: x["name"] for x in masters()}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Sana", "Boshlanish", "Tugash", "Usta", "Xizmat", "Narx", "Holat", "Mijoz", "Telefon", "Yaratilgan"])
    for r in rows:
        w.writerow([
            r["id"], r["day"], hm(r["start_min"]), hm(r["start_min"] + r["duration"]),
            names.get(r["master"], r["master"]), r["services"], r["price"], r["status"],
            r["name"], r["phone"], r["created_at"],
        ])
    data = buf.getvalue().encode("utf-8-sig")  # Excel kirill/lotin to'g'ri ochishi uchun
    await cb.message.answer_document(
        BufferedInputFile(data, filename=f"buyurtmalar_{now_tz():%Y%m%d}.csv"),
        caption=f"📤 Jami {len(rows)} ta buyurtma",
    )
    await cb.answer()


# ---- zaxira va tiklash
@router.callback_query(F.data == "adm:backup")
async def adm_backup(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    data = make_backup_bytes()
    await cb.message.answer_document(
        BufferedInputFile(data, filename=f"salon_{now_tz():%Y%m%d_%H%M}.db"),
        caption="💾 Zaxira nusxa.\nTiklash: shu faylni <code>/restore</code> sarlavhasi bilan botga yuboring.",
    )
    await cb.answer()


@router.message(F.document, F.caption.startswith("/restore"))
async def restore_cmd(m: Message, bot: Bot):
    if not is_admin(m.from_user.id):
        return await m.answer("⛔ Bu amal faqat admin uchun.")
    doc = m.document
    if doc.file_size and doc.file_size > 20 * 1024 * 1024:
        return await m.answer("❌ Fayl juda katta (20 MB gacha).")
    buf = io.BytesIO()
    await bot.download(doc, destination=buf)
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        with open(tmp, "wb") as f:
            f.write(buf.getvalue())
        try:
            chk = sqlite3.connect(tmp)
            with closing(chk):
                ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
                tables = {x[0] for x in chk.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.DatabaseError:
            return await m.answer("❌ Bu to'g'ri SQLite baza fayli emas.")
        need = {"settings", "masters", "services", "bookings", "clients"}
        if ok != "ok" or not need <= tables:
            return await m.answer("❌ Fayl shikastlangan yoki bu salon bazasi emas.")
        src = sqlite3.connect(tmp)
        dst = db()
        with closing(src), closing(dst):
            src.backup(dst)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    init_db()
    await m.answer("✅ Baza tiklandi. Barcha ma'lumotlar zaxiradagi holatga qaytdi.", reply_markup=admin_menu())


# ---- ommaviy xabar
@router.callback_query(F.data == "adm:bcast")
async def adm_bcast(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    await state.clear()
    await state.set_state(Flow.broadcast)
    with closing(db()) as c:
        n = c.execute("SELECT COUNT(*) FROM clients WHERE user_id NOT IN (SELECT user_id FROM blocked)").fetchone()[0]
    await cb.message.answer(
        f"📢 Mijozlarga ({n} ta) yuboriladigan xabar matnini yozing.\n"
        "Aksiya, ish vaqti o'zgarishi va hokazo. Oddiy matn sifatida yuboriladi.\n/cancel — bekor qilish"
    )
    await cb.answer()


@router.message(Flow.broadcast, F.text)
async def bcast_preview(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    text = m.text.strip()
    if not 2 <= len(text) <= 3500:
        return await m.answer("Xabar 2–3500 belgidan iborat bo'lsin.")
    await state.update_data(bcast_text=text)
    await state.set_state(Flow.broadcast_confirm)
    await m.answer("👀 <b>Mijozlarga shunday ko'rinadi:</b>")
    await m.answer(text, parse_mode=None)
    await m.answer(
        "Yuborilsinmi?",
        reply_markup=inline([[("✅ Yuborish", "bcast:go"), ("❌ Bekor qilish", "bcast:no")]]),
    )


@router.callback_query(Flow.broadcast_confirm, F.data == "bcast:no")
async def bcast_no(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await edit(cb, "Xabar yuborilmadi.")
    await cb.answer()


@router.callback_query(Flow.broadcast_confirm, F.data == "bcast:go")
async def bcast_go(cb: CallbackQuery, state: FSMContext, bot: Bot):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    data = await state.get_data()
    text = data.get("bcast_text")
    await state.clear()
    if not text:
        return await cb.answer("Matn topilmadi", show_alert=True)
    await cb.answer("Yuborilmoqda…")
    with closing(db()) as c:
        ids = [r[0] for r in c.execute("SELECT user_id FROM clients WHERE user_id NOT IN (SELECT user_id FROM blocked)")]
    await edit(cb, f"📢 Yuborilmoqda… ({len(ids)} ta)")
    ok = fail = 0
    for uid in ids:
        try:
            await bot.send_message(uid, text, parse_mode=None)
            ok += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
            try:
                await bot.send_message(uid, text, parse_mode=None)
                ok += 1
            except Exception:
                fail += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    await cb.message.answer(
        f"✅ Yuborildi: {ok}\n❌ Yetib bormadi (botni to'xtatgan bo'lishi mumkin): {fail}",
        reply_markup=admin_menu(),
    )


@router.callback_query(F.data == "adm:clients")
async def adm_clients(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM clients ORDER BY visits DESC, last_seen DESC LIMIT 15").fetchall()
    if not rows:
        txt = "👥 Mijozlar bazasi hozircha bo'sh."
    else:
        txt = "👥 <b>Mijozlar bazasi:</b>\n" + "\n".join(
            f"• {esc(r['name'])} ({esc(r['phone'])}) — {r['visits']} tashrif" for r in rows
        )
    await edit(cb, txt, inline([[("⬅️ Orqaga", "adm:back")]]))
    await cb.answer()


# ----------------------------- STAFF PANEL -----------------------------
async def ask_staff_value(cb, state, prompt, action, extra=None):
    await state.clear()
    await state.update_data(action=action, **(extra or {}))
    await state.set_state(Flow.staff_value)
    await cb.message.answer(prompt + "\n/cancel — bekor qilish")
    await cb.answer()


def next_days(n):
    today = now_tz().date()
    return [today + timedelta(days=i) for i in range(n)]


async def render_hours(cb, mkey):
    m = master_by_key(mkey)
    wd = workday_set(m["workdays"])
    kb = InlineKeyboardBuilder()
    for i in range(7):
        kb.button(text=("✅ " if i in wd else "⬜ ") + WEEKDAY_NAMES[i], callback_data=f"st:wd:{i}")
    kb.adjust(4)
    kb.row(InlineKeyboardButton(text="✏️ Soatlarni o'zgartirish", callback_data="st:hset"))
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="st:menu"))
    await edit(
        cb,
        f"🕒 <b>Ish vaqtingiz</b>\n"
        f"Soat: <b>{hm(m['open_min'])}–{hm(m['close_min'])}</b>\n"
        f"Ish kunlari: {workdays_label(m['workdays'])}\n\n"
        "Kunni yoqish/o'chirish uchun uning tugmasini bosing. Mijozlarga faqat ✅ kunlar va "
        "shu soatlar ko'rinadi.",
        kb.as_markup(),
    )


async def render_dayoff(cb, mkey, notice=""):
    kb = InlineKeyboardBuilder()
    for d in next_days(int(setting("days_ahead", DAYS_AHEAD_DEFAULT))):
        iso = d.isoformat()
        mark = "🔴 " if day_off(mkey, iso) else ""
        kb.button(text=f"{mark}{WEEKDAY_NAMES[d.weekday()]} {d.strftime('%d.%m')}", callback_data=f"st:dayoff:{iso}")
    kb.adjust(3)
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="st:menu"))
    await edit(
        cb,
        (notice + "\n\n" if notice else "")
        + "📆 <b>Dam olish kunini tanlang.</b>\n🔴 — dam olish kuni (qayta bossangiz bekor bo'ladi). "
        "O'sha kuni mijozlar sizga yozila olmaydi.",
        kb.as_markup(),
    )


async def render_breaks(cb, mkey, notice=""):
    today = now_tz().date().isoformat()
    with closing(db()) as c:
        rows = c.execute(
            """SELECT * FROM breaks WHERE master=? AND day>=? AND NOT (start_min=0 AND end_min=1440)
               ORDER BY day, start_min LIMIT 20""",
            (mkey, today),
        ).fetchall()
    kb = InlineKeyboardBuilder()
    for r in rows:
        kb.button(
            text=f"❌ {pretty_day(r['day'])[:5]} {hm(r['start_min'])}–{hm(r['end_min'])}",
            callback_data=f"st:delbreak:{r['id']}",
        )
    kb.adjust(1)
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="st:menu"))
    body = (
        "🗂 <b>Tanaffuslaringiz</b> (o'chirish uchun bosing):" if rows else "🗂 Kelgusi tanaffuslar yo'q."
    )
    await edit(cb, (notice + "\n\n" if notice else "") + body, kb.as_markup())


@router.callback_query(F.data.startswith("st:"))
async def staff_actions(cb: CallbackQuery, state: FSMContext, bot: Bot):
    mkey = staff_key(cb.from_user.id)
    if not mkey:
        return await cb.answer("Ruxsat yo'q", show_alert=True)
    parts = cb.data.split(":")
    action = parts[1]
    arg = parts[2] if len(parts) > 2 else None
    today = now_tz().date()
    toast = None
    admin_note = None

    if action == "menu":
        await state.clear()
        await edit(cb, "💇‍♀️ <b>Usta paneli</b>", staff_menu())

    elif action in ("today", "tomorrow"):
        d_str = (today if action == "today" else today + timedelta(days=1)).isoformat()
        rows = day_rows_all(d_str, master=mkey)
        off = "\n🔴 Bu kun dam olish kuni sifatida belgilangan." if day_off(mkey, d_str) else ""
        head = f"📅 <b>Jadval ({pretty_day(d_str)})</b>{off}"
        await edit(cb, head + ("" if rows else "\nBuyurtmalar yo'q."), staff_menu())
        for r in rows:
            await cb.message.answer(
                booking_text(r, True),
                reply_markup=booking_kb(r, "s"),
            )

    elif action == "hours":
        await render_hours(cb, mkey)

    elif action == "wd":
        n = int(arg)
        m = master_by_key(mkey)
        wd = workday_set(m["workdays"])
        if n in wd and len(wd) == 1:
            toast = "Kamida bitta ish kuni qolishi kerak"
        else:
            wd ^= {n}
            with closing(db()) as c:
                c.execute(
                    "UPDATE masters SET workdays=? WHERE mkey=?",
                    (",".join(str(x) for x in sorted(wd)), mkey),
                )
        await render_hours(cb, mkey)

    elif action == "hset":
        return await ask_staff_value(
            cb, state,
            "Ish soatlarini yozing, masalan: <code>09:00-18:00</code>",
            "hours",
        )

    elif action == "dayoff":
        if arg:
            try:
                d = datetime.strptime(arg, "%Y-%m-%d").date()
            except ValueError:
                return await cb.answer("Sana noto'g'ri", show_alert=True)
            if d < today:
                return await cb.answer("O'tgan kunni o'zgartirib bo'lmaydi", show_alert=True)
            iso = d.isoformat()
            if day_off(mkey, iso):
                with closing(db()) as c:
                    c.execute(
                        "DELETE FROM breaks WHERE master=? AND day=? AND start_min=0 AND end_min=1440",
                        (mkey, iso),
                    )
                notice = f"✅ {pretty_day(iso)} — dam olish kuni bekor qilindi."
            else:
                with closing(db()) as c:
                    c.execute(
                        "INSERT OR IGNORE INTO breaks(master, day, start_min, end_min) VALUES(?, ?, 0, 1440)",
                        (mkey, iso),
                    )
                n_book = len(day_rows(iso, mkey))
                notice = f"🔴 {pretty_day(iso)} — dam olish kuni qilindi."
                if n_book:
                    notice += (
                        f"\n⚠️ Shu kunda {n_book} ta buyurtma bor, ular saqlanib qoladi. "
                        "Yangi buyurtma olinmaydi. Kerak bo'lsa, admin bilan kelishing."
                    )
                admin_note = f"📆 {esc(master_name(mkey))} {pretty_day(iso)} kunini dam olish kuni qildi."
            await render_dayoff(cb, mkey, notice)
        else:
            await render_dayoff(cb, mkey)

    elif action == "break":
        kb = InlineKeyboardBuilder()
        for d in next_days(7):
            kb.button(text=f"{WEEKDAY_NAMES[d.weekday()]} {d.strftime('%d.%m')}", callback_data=f"st:breakday:{d.isoformat()}")
        kb.adjust(4)
        kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="st:menu"))
        await edit(cb, "☕ <b>Qaysi kuni tanaffus qo'shamiz?</b>", kb.as_markup())

    elif action == "breakday":
        try:
            iso = datetime.strptime(arg, "%Y-%m-%d").date().isoformat()
        except (ValueError, TypeError):
            return await cb.answer("Sana noto'g'ri", show_alert=True)
        return await ask_staff_value(
            cb, state,
            f"☕ <b>{pretty_day(iso)}</b> uchun tanaffus vaqtini yozing, masalan: <code>13:00-14:00</code>",
            "break", extra={"day": iso},
        )

    elif action == "breaks":
        await render_breaks(cb, mkey)

    elif action == "delbreak":
        with closing(db()) as c:
            c.execute("DELETE FROM breaks WHERE id=? AND master=?", (int(arg), mkey))
        await render_breaks(cb, mkey, "✅ Tanaffus o'chirildi.")

    elif action == "stats":
        today_iso = today.isoformat()
        d30 = (today - timedelta(days=29)).isoformat()
        q = "SELECT COUNT(*), COALESCE(SUM(price), 0) FROM bookings WHERE master=? AND "
        with closing(db()) as c:
            done_n, done_s = c.execute(q + "status='done'", (mkey,)).fetchone()
            m_n, m_s = c.execute(q + "status='done' AND day >= ?", (mkey, d30)).fetchone()
            up_n, up_s = c.execute(q + "status='active' AND day >= ?", (mkey, today_iso)).fetchone()
            no_n = c.execute(q + "status='noshow'", (mkey,)).fetchone()[0]
            unmarked = c.execute(q + "status='active' AND day < ?", (mkey, today_iso)).fetchone()[0]
        text = (
            "📊 <b>Sizning statistikangiz</b>\n"
            f"✅ Bajarilgan (jami): {done_n} ta · {fmt_price(done_s)}\n"
            f"📅 Oxirgi 30 kun: {m_n} ta · {fmt_price(m_s)}\n"
            f"⏳ Kelgusi buyurtmalar: {up_n} ta · {fmt_price(up_s)}\n"
            f"🚫 Kelmagan: {no_n}"
        )
        if unmarked:
            text += f"\n⚠️ Belgilanmagan o'tgan buyurtmalar: {unmarked} (jadvaldan Keldi/Kelmadi tanlang)"
        await edit(cb, text, staff_menu())

    if admin_note:
        await notify_admins(bot, admin_note)
    if toast:
        await cb.answer(toast)
    else:
        await cb.answer()


@router.message(Flow.staff_value, F.text)
async def apply_staff_value(m: Message, state: FSMContext, bot: Bot):
    mkey = staff_key(m.from_user.id)
    if not mkey:
        await state.clear()
        return
    data = await state.get_data()
    action = data.get("action")
    try:
        o_min, c_min = parse_range(m.text)
    except ValueError:
        return await m.answer("Format noto'g'ri. Masalan: <code>13:00-14:00</code> (soat:daqiqa-soat:daqiqa)")
    if c_min <= o_min:
        return await m.answer("Tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")

    if action == "hours":
        outside = bookings_outside_hours(mkey, o_min, c_min)
        with closing(db()) as c:
            c.execute("UPDATE masters SET open_min=?, close_min=? WHERE mkey=?", (o_min, c_min, mkey))
        text = f"✅ Ish soatingiz: <b>{hm(o_min)}–{hm(c_min)}</b>"
        if outside:
            text += (
                f"\n⚠️ Yangi soatdan tashqarida {outside} ta oldingi buyurtma bor. "
                "Ular saqlanib qoladi, admin bilan kelishing."
            )
        await notify_admins(bot, f"🕒 {esc(master_name(mkey))} ish soatini o'zgartirdi: {hm(o_min)}–{hm(c_min)}")
    elif action == "break":
        day = data["day"]
        clash = bookings_overlapping(mkey, day, o_min, c_min)
        if clash:
            times = ", ".join(f"{hm(r['start_min'])}–{hm(r['start_min'] + r['duration'])}" for r in clash)
            return await m.answer(
                f"Bu vaqtda buyurtma bor: {times}. Boshqa vaqt yozing yoki /cancel bosing."
            )
        with closing(db()) as c:
            c.execute(
                "INSERT OR IGNORE INTO breaks(master, day, start_min, end_min) VALUES(?, ?, ?, ?)",
                (mkey, day, o_min, c_min),
            )
        text = f"☕ {pretty_day(day)} kuni <b>{hm(o_min)}–{hm(c_min)}</b> tanaffus qo'shildi."
    else:
        await state.clear()
        return
    await state.clear()
    await m.answer(text, reply_markup=staff_menu())


# ----------------------------- ESKIRGAN TUGMALAR -----------------------------
@router.callback_query()
async def stale_callback(cb: CallbackQuery):
    await cb.answer("Bu tugma eskirgan yoki bu amal mavjud emas.", show_alert=True)


# ----------------------------- GLOBAL ERROR HANDLER -----------------------------
@router.errors()
async def global_error(event: ErrorEvent):
    logging.exception("Handler xatosi: %s", event.exception)
    update = event.update
    try:
        if update.callback_query:
            await update.callback_query.answer("Xatolik yuz berdi, qayta urinib ko'ring.", show_alert=True)
        elif update.message:
            await update.message.answer("Xatolik yuz berdi, qayta urinib ko'ring.")
    except Exception:
        pass
    return True


# ----------------------------- BACKGROUND REMINDERS & SUMMARY -----------------------------
async def reminder_and_summary_loop(bot: Bot):
    while True:
        try:
            now = now_tz()
            today_str = now.strftime("%Y-%m-%d")
            tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")
            rem_min = int(setting("reminder_minutes", REMINDER_MINUTES_DEFAULT))
            s_hour = int(setting("summary_hour", SUMMARY_HOUR_DEFAULT))
            s_min = int(setting("summary_minute", SUMMARY_MINUTE_DEFAULT))

            # --- Eslatmalar (bugun va ertangi kun — yarim tundan o'tadigan holatlar uchun) ---
            if rem_min > 0:
                with closing(db()) as c:
                    rows = c.execute(
                        "SELECT * FROM bookings WHERE status='active' AND reminded=0 AND day IN (?, ?)",
                        (today_str, tomorrow_str),
                    ).fetchall()
                for r in rows:
                    start_dt = datetime.strptime(r["day"], "%Y-%m-%d").replace(tzinfo=TZ) + timedelta(
                        minutes=r["start_min"]
                    )
                    diff = (start_dt - now).total_seconds() / 60
                    if 0 <= diff <= rem_min:
                        with closing(db()) as c:
                            c.execute("UPDATE bookings SET reminded=1 WHERE id=?", (r["id"],))
                        try:
                            await bot.send_message(r["user_id"], f"⏰ <b>Eslatma!</b>\n{booking_text(r)}")
                        except Exception:
                            logging.warning("Eslatma yuborilmadi (#%s)", r["id"])

            # --- Kunlik xulosa ---
            if (now.hour, now.minute) >= (s_hour, s_min) and setting("last_summary_day") != today_str:
                set_setting("last_summary_day", today_str)
                today_bookings = day_rows(today_str)
                head = (
                    f"☀️ <b>Kunlik xulosa ({pretty_day(today_str)})</b>\n"
                    f"Bugungi faol buyurtmalar soni: {len(today_bookings)}"
                )
                if today_bookings:
                    head += "\n\n" + join_limited([booking_text(b, True) for b in today_bookings])
                await notify_admins(bot, head)
                for master in masters(active_only=True):
                    if master["tg_id"] and master["tg_id"] not in ADMIN_IDS:
                        own = day_rows(today_str, master["mkey"])
                        own_txt = (
                            f"☀️ <b>Bugungi jadvalingiz ({pretty_day(today_str)}): {len(own)} ta</b>\n"
                            + (join_limited([booking_text(r, True) for r in own]) if own else "Buyurtma yo'q.")
                        )
                        try:
                            await bot.send_message(master["tg_id"], own_txt)
                        except Exception:
                            logging.warning("Ustaga kunlik xulosa yuborilmadi (%s)", master["mkey"])
            # --- Kunlik avto-zaxira (Render kabi muhitlarda ma'lumot yo'qolmasligi uchun) ---
            if (
                setting("backup_on", "1") == "1"
                and now.hour >= BACKUP_HOUR
                and setting("last_backup_day") != today_str
            ):
                set_setting("last_backup_day", today_str)
                try:
                    data = make_backup_bytes()
                    for uid in ADMIN_IDS:
                        try:
                            await bot.send_document(
                                uid,
                                BufferedInputFile(data, filename=f"salon_{now:%Y%m%d}.db"),
                                caption="💾 Kunlik zaxira nusxa.\nTiklash: shu faylni <code>/restore</code> sarlavhasi bilan yuboring.",
                            )
                        except Exception:
                            logging.warning("Zaxira yuborilmadi (%s)", uid)
                except Exception:
                    logging.exception("Zaxira yaratilmadi")
        except Exception:
            logging.exception("Background loop xatosi")
        await asyncio.sleep(30)


# ----------------------------- HEALTH SERVER (Render uchun) -----------------------------
async def start_health_server():
    """Render Web Service port ochilishini kutadi. PORT bo'lmasa (lokal) ishga tushmaydi."""
    port = os.getenv("PORT")
    if not port:
        return None

    async def ok(_request):
        return web.Response(text="OK")

    app = web.Application()
    app.router.add_get("/", ok)
    app.router.add_get("/health", ok)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(port)).start()
    logging.info("Health-server %s portda ishga tushdi", port)
    return runner


# ----------------------------- STARTUP -----------------------------
async def wait_for_telegram(bot, delay=15):
    """Telegramga ulanguncha kutadi. Token noto'g'ri bo'lsa to'xtaydi."""
    while True:
        try:
            me = await bot.get_me()
            logging.info("Telegramga ulandi: @%s", me.username)
            return me
        except TelegramUnauthorizedError:
            raise SystemExit(
                "❌ BOT_TOKEN noto'g'ri yoki bekor qilingan. "
                "@BotFather → /mybots → bot → API Token → Revoke → yangi token oling."
            )
        except Exception as e:
            logging.warning(
                "Telegramga ulanib bo'lmayapti. %s soniyadan keyin qayta uriniladi. Sabab: %s", delay, e,
            )
            await asyncio.sleep(delay)


def build_session():
    if PROXY_URL:
        return AiohttpSession(proxy=PROXY_URL, timeout=60)
    return AiohttpSession(timeout=60)


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not BOT_TOKEN:
        raise SystemExit("❌ BOT_TOKEN yo'q. Muhit o'zgaruvchisini (Render → Environment) o'rnating.")
    if not ADMIN_IDS:
        raise SystemExit("❌ ADMIN_IDS bo'sh.")

    fresh_db = not os.path.exists(DB_PATH)
    init_db()
    runner = await start_health_server()
    session = build_session()
    bot = Bot(
        token=BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)
    task = None
    try:
        await wait_for_telegram(bot)
        if fresh_db:
            await notify_admins(
                bot,
                "⚠️ <b>Baza yangi yaratildi.</b>\nOldingi zaxira nusxangiz bo'lsa, o'sha .db faylni "
                "<code>/restore</code> sarlavhasi bilan shu yerga yuboring.",
            )
        try:
            await bot.delete_webhook(drop_pending_updates=False)
        except Exception as e:
            logging.warning("Webhook o'chirilmadi: %s", e)
        try:
            await bot.set_my_commands([
                BotCommand(command="start", description="Botni ishga tushirish"),
                BotCommand(command="admin", description="Admin paneli"),
                BotCommand(command="usta", description="Usta paneli"),
                BotCommand(command="cancel", description="Amalni bekor qilish"),
            ])
        except Exception as e:
            logging.warning("Buyruqlar menyusi o'rnatilmadi: %s", e)
        task = asyncio.create_task(reminder_and_summary_loop(bot))
        await dp.start_polling(bot)
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await bot.session.close()
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot to'xtatildi.")
