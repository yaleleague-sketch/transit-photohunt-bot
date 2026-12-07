import os, re, random, asyncio
from datetime import datetime, date
from zoneinfo import ZoneInfo
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReactionTypeEmoji
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN = "@Mary_stk"
TZ = ZoneInfo("Europe/Moscow")

ROUTES = [3, 7, 12, 15, 16, 17, 18, 22, 23, 25, 27, 28, 29, 31,
          36, 39, 40, 45, 47, 52, 55, 56, 59, 63, 64, 65, 67, 68, 69]

TYPES = {
    "троллейбус": "trolleybus", "trolleybus": "trolleybus",
    "трамвай": "tram", "tram": "tram",
    "автобус": "bus", "bus": "bus",
    "маршрутка": "minibus", "minibus": "minibus",
}
EMOJI = {"trolleybus": "🚎", "tram": "🚋", "bus": "🚌", "minibus": "🚐"}
ALL_TYPES = list(EMOJI.keys())

DB = "fotoohota.db"
dp = Dispatcher()
bot = Bot(token=BOT_TOKEN)

def now(): return datetime.now(TZ)
def today(): return now().date().isoformat()
def cur_month(): return now().strftime("%Y-%m")

async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS scores(user_id INT, date TEXT, ttype TEXT, PRIMARY KEY(user_id,date,ttype))")
        await db.execute("CREATE TABLE IF NOT EXISTS seasons(month TEXT PRIMARY KEY, route INT)")
        await db.execute("CREATE TABLE IF NOT EXISTS users(user_id INT PRIMARY KEY, name TEXT)")
        await db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, val TEXT)")
        await db.commit()

async def get_route():
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT route FROM seasons WHERE month=?", (cur_month(),))
        row = await cur.fetchone()
        return row[0] if row else None

async def set_route(r):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR REPLACE INTO seasons(month,route) VALUES(?,?)", (cur_month(), r))
        await db.commit()

async def save_user(uid, name):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR REPLACE INTO users(user_id,name) VALUES(?,?)", (uid, name))
        await db.commit()

async def already_today(uid, ttype):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT 1 FROM scores WHERE user_id=? AND date=? AND ttype=?", (uid, today(), ttype))
        return await cur.fetchone() is not None

async def add_score(uid, ttype):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO scores(user_id,date,ttype) VALUES(?,?,?)", (uid, today(), ttype))
        await db.commit()

async def month_points(uid):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM scores WHERE user_id=? AND date LIKE ?", (uid, cur_month()+"-%"))
        return (await cur.fetchone())[0]

async def get_chat_id():
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT val FROM settings WHERE key='chat_id'")
        row = await cur.fetchone()
        return row[0] if row else None

async def set_chat_id(cid):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR REPLACE INTO settings(key,val) VALUES('chat_id',?)", (str(cid),))
        await db.commit()

async def react(msg, emoji):
    try:
        await bot.set_message_reaction(chat_id=msg.chat.id, message_id=msg.message_id,
                                       reaction=[ReactionTypeEmoji(emoji=emoji)])
    except Exception:
        pass

@dp.message(Command("start"))
async def cmd_start(msg: Message):
    await msg.answer("🚎 Я бот Фотоохоты. Добавь меня в чат и пиши фото с хэштегами #номер #вид. Команды: /мой /топ /правила")

@dp.message(Command("правила"))
async def cmd_rules(msg: Message):
    r = await get_route()
    await msg.answer(
        f"📸 ФОТООХОТА МЕСЯЦА\n\nМаршрут месяца: №{r}\n\n"
        "Кидай фото транспорта этого маршрута с двумя хэштегами:\n"
        "#17 #троллейбус\n\nВиды: троллейбус, трамвай, автобус, маршрутка.\n"
        "За каждый вид — 1 балл в день (максимум 4 в сутки).\n"
        "Повторы в тот же день не считаются.\n\n"
        "Итоги 27 числа, новый сезон 1 числа.\nКоманды: /мой /топ"
    )

@dp.message(Command("мой"))
async def cmd_my(msg: Message):
    await save_user(msg.from_user.id, msg.from_user.full_name)
    r = await get_route()
    pts = await month_points(msg.from_user.id)
    today_list = [t for t in ALL_TYPES if await already_today(msg.from_user.id, t)]
    done = " ".join(EMOJI[t] for t in today_list) or "пока ничего"
    await msg.answer(f"👤 Твой прогресс\nМаршрут месяца: №{r}\nБаллов за месяц: {pts}\nЗасчитано сегодня: {done}")

@dp.message(Command("топ"))
async def cmd_top(msg: Message):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute(
            "SELECT s.user_id, COUNT(*) c, u.name FROM scores s "
            "LEFT JOIN users u ON u.user_id=s.user_id "
            "WHERE s.date LIKE ? GROUP BY s.user_id ORDER BY c DESC LIMIT 10", (cur_month()+"-%"))
        rows = await cur.fetchall()
    if not rows:
        await msg.answer("Пока никто не набрал баллов. Вперёд! 🚎"); return
    medals = ["🥇","🥈","🥉"]
    lines = [f"{medals[i] if i<3 else (i+1)} {r[2] or 'Аноним'} — {r[1]}" for i, r in enumerate(rows)]
    await msg.answer("🏆 Рейтинг:\n" + "\n".join(lines))

@dp.message(Command("маршрут"))
async def cmd_route(msg: Message):
    if "@" + (msg.from_user.username or "") != ADMIN:
        return
    num = msg.text.split()[-1]
    if not num.isdigit():
        await msg.answer("Формат: /маршрут 17"); return
    await set_route(int(num))
    await msg.answer(f"✅ Маршрут месяца: №{num}")

@dp.message(F.photo)
async def on_photo(msg: Message):
    if msg.from_user.is_bot: return
    if msg.chat.type in ("group", "supergroup"):
        await set_chat_id(msg.chat.id)
    await save_user(msg.from_user.id, msg.from_user.full_name)
    r = await get_route()
    cap = msg.caption or ""
    tags = [t.lower() for t in re.findall(r"#(\w+)", cap)]
    num = next((t for t in tags if t.isdigit()), None)
    ttype = next((TYPES[t] for t in tags if t in TYPES), None)
    if not num or not ttype:
        await react(msg, "❌"); return
    if int(num) != r:
        await react(msg, "❌"); return
    if await already_today(msg.from_user.id, ttype):
        await react(msg, "🔁"); return
    await add_score(msg.from_user.id, ttype)
    await react(msg, "✅")

async def new_season():
    r = random.choice(ROUTES)
    await set_route(r)
    cid = await get_chat_id()
    if cid:
        await bot.send_message(int(cid),
            f"🚎 Фотоохота открыта!\nМаршрут месяца — №{r}.\nЗа каждый вид транспорта можно получить 1 балл в день. Удачной охоты!")

async def season_results():
    cid = await get_chat_id()
    if not cid: return
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute(
            "SELECT s.user_id, COUNT(*) c, u.name FROM scores s "
            "LEFT JOIN users u ON u.user_id=s.user_id "
            "WHERE s.date LIKE ? GROUP BY s.user_id ORDER BY c DESC LIMIT 5", (cur_month()+"-%"))
        rows = await cur.fetchall()
    if not rows:
        await bot.send_message(int(cid), "📸 Сезон завершён. Баллов нет — в следующем месяце точно получится!"); return
    medals = ["🥇","🥈","🥉"]
    lines = [f"{medals[i] if i<3 else (i+1)} {r[2] or 'Аноним'} — {r[1]}" for i, r in enumerate(rows)]
    await bot.send_message(int(cid), "🏆 ИТОГИ СЕЗОНА:\n" + "\n".join(lines))

async def main():
    await init_db()
    sched = AsyncIOScheduler(timezone="Europe/Moscow")
    sched.add_job(new_season, CronTrigger(day=1, hour=0, minute=0))
    sched.add_job(season_results, CronTrigger(day=27, hour=23, minute=59))
    sched.start()
    if not await get_route():
        await new_season()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
