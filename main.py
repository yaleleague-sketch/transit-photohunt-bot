import os, re, random, asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
import aiosqlite
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN = "@Mary_stk"
TZ = ZoneInfo("Europe/Moscow")
ROUTES = [3,7,12,15,16,17,18,22,23,25,27,28,29,31,36,39,40,45,47,52,55,56,59,63,64,65,67,68,69]
TYPES = {"троллейбус":"trolleybus","trolleybus":"trolleybus","трамвай":"tram","tram":"tram","автобус":"bus","bus":"bus","маршрутка":"minibus","minibus":"minibus"}
EMOJI = {"trolleybus":"🚎","tram":"🚋","bus":"🚌","minibus":"🚐"}
ALL_TYPES = list(EMOJI.keys())
DB = "fotoohota.db"
dp = Dispatcher()
bot = Bot(token=BOT_TOKEN)

def now():
    return datetime.now(TZ)

def today():
    return now().date().isoformat()

def cur_month():
    return now().strftime("%Y-%m")

async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS scores(user_id INT, date TEXT, ttype TEXT, PRIMARY KEY(user_id,date,ttype))")
        await db.execute("CREATE TABLE IF NOT EXISTS seasons(month TEXT PRIMARY KEY, route INT)")
        await db.execute("CREATE TABLE IF NOT EXISTS users(user_id INT PRIMARY KEY, name TEXT)")
        await db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, val TEXT)")
        await db.execute("CREATE TABLE IF NOT EXISTS early_bird(user_id INT, date TEXT PRIMARY KEY)")
        await db.commit()

async def get_route():
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT route FROM seasons WHERE month=?", (cur_month(),))
        row = await cur.fetchone()
        if row:
            return row[0]
    r = random.choice(ROUTES)
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR REPLACE INTO seasons(month,route) VALUES(?,?)", (cur_month(), r))
        await db.commit()
    return r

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

async def count_today(uid):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM scores WHERE user_id=? AND date=?", (uid, today()))
        return (await cur.fetchone())[0]

async def month_points(uid):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM scores WHERE user_id=? AND date LIKE ?", (uid, cur_month()+"-%"))
        return (await cur.fetchone())[0]

async def set_chat_id(cid):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR REPLACE INTO settings(key,val) VALUES('chat_id',?)", (str(cid),))
        await db.commit()

async def check_early_bird(uid):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT 1 FROM early_bird WHERE date=?", (today(),))
        if await cur.fetchone():
            return False
        await db.execute("INSERT INTO early_bird(user_id,date) VALUES(?,?)", (uid, today()))
        await db.commit()
        return True

async def early_bird_count(uid):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM early_bird WHERE user_id=? AND date LIKE ?", (uid, cur_month()+"-%"))
        return (await cur.fetchone())[0]

@dp.message(Command("start"))
async def cmd_start(msg: Message):
    r = await get_route()
    text = "🚎 Я бот Фотоохоты!\nМаршрут месяца: №" + str(r) + "\n\nКидай фото в чат с хэштегами #номер #вид.\nКоманды: /мой /топ /правила"
    await msg.answer(text)

@dp.message(Command("правила"))
async def cmd_rules(msg: Message):
    r = await get_route()
    text = "📸 ФОТООХОТА МЕСЯЦА\n\nМаршрут месяца: №" + str(r) + "\n\nКидай фото транспорта этого маршрута с двумя хэштегами:\n#" + str(r) + " #троллейбус\n\nВиды: троллейбус, трамвай, автобус, маршрутка.\nЗа каждый вид — 1 балл в день (максимум 4 в сутки).\nПовторы в тот же день не считаются.\n\n🏅 Ранняя пташка — первый, кто собрал все 4 вида в день.\n\nКоманды: /мой /топ"
    await msg.answer(text)

@dp.message(Command("мой"))
async def cmd_my(msg: Message):
    await save_user(msg.from_user.id, msg.from_user.full_name)
    r = await get_route()
    pts = await month_points(msg.from_user.id)
    today_list = [t for t in ALL_TYPES if await already_today(msg.from_user.id, t)]
    done = " ".join(EMOJI[t] for t in today_list) or "пока ничего"
    eb_month = await early_bird_count(msg.from_user.id)
    text = "👤 Твой прогресс\nМаршрут месяца: №" + str(r) + "\nБаллов за месяц: " + str(pts) + "\nЗасчитано сегодня: " + done
    if eb_month > 0:
        text = text + "\n🏅 Ранних пташек в этом месяце: " + str(eb_month)
    await msg.answer(text)

@dp.message(Command("топ"))
async def cmd_top(msg: Message):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT s.user_id, COUNT(*) c, u.name FROM scores s LEFT JOIN users u ON u.user_id=s.user_id WHERE s.date LIKE ? GROUP BY s.user_id ORDER BY c DESC LIMIT 10", (cur_month()+"-%",))
        rows = await cur.fetchall()
    if not rows:
        await msg.answer("Пока никто не набрал баллов. Вперёд! 🚎")
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i in range(len(rows)):
        name = rows[i][2] or "Аноним"
        score = rows[i][1]
        if i < 3:
            lines.append(medals[i] + " " + name + " — " + str(score))
        else:
            lines.append(str(i+1) + " " + name + " — " + str(score))
    await msg.answer("🏆 Рейтинг:\n" + "\n".join(lines))

@dp.message(Command("маршрут"))
async def cmd_route(msg: Message):
    username = msg.from_user.username or ""
    if "@" + username != ADMIN:
        await msg.answer("Только админ может менять маршрут")
        return
    parts = msg.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await msg.answer("Формат: /маршрут 17")
        return
    await set_route(int(parts[1]))
    await msg.answer("✅ Маршрут месяца: №" + parts[1])

@dp.message(F.photo)
async def on_photo(msg: Message):
    print("Получено фото от:", msg.from_user.full_name, "в чате:", msg.chat.title)
    if msg.from_user.is_bot:
        return
    if msg.chat.type in ("group", "supergroup"):
        await set_chat_id(msg.chat.id)
    await save_user(msg.from_user.id, msg.from_user.full_name)
    r = await get_route()
    cap = msg.caption or ""
    tags = [t.lower() for t in re.findall(r"#(\w+)", cap)]
    num = next((t for t in tags if t.isdigit()), None)
    ttype = next((TYPES[t] for t in tags if t in TYPES), None)
    if not num or not ttype:
        await msg.answer("👎 Неверные хэштеги. Формат: #" + str(r) + " #троллейбус")
        return
    if int(num) != r:
        await msg.answer("👎 Неверный маршрут. Нужен #" + str(r))
        return
    if await already_today(msg.from_user.id, ttype):
        await msg.answer("🤔 " + EMOJI[ttype] + " уже был засчитан сегодня")
        return
    await add_score(msg.from_user.id, ttype)
    cnt = await count_today(msg.from_user.id)
    if cnt == 4:
        is_first = await check_early_bird(msg.from_user.id)
        if is_first:
            await msg.answer("🏅 Поздравляем! Ты первая сегодня собрала все 4 вида транспорта! Ранняя пташка дня!")
        else:
            await msg.answer("✅ " + EMOJI[ttype] + " засчитан! Все 4 вида собраны!")
    else:
        await msg.answer("✅ " + EMOJI[ttype] + " засчитан! Баллов сегодня: " + str(cnt) + "/4")

async def health(request):
    return web.Response(text="OK")

async def start_health_server():
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print("Health server listening on port", port)

async def main():
    await init_db()
    await get_route()
    await start_health_server()
    print("Bot starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
