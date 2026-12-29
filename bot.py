"""Period tracker Telegram bot (MVP) - Persian UI, SQLite storage.
Run:  BOT_TOKEN=xxx python bot.py
"""
import os
import sqlite3
from datetime import date, timedelta, time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

DB = os.path.join(os.path.dirname(__file__), "bot.db")

MONTHS_FA = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
             "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 + gd + g_d_m[gm - 1])
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_to_gregorian(jy, jm, jd):
    jy += 1595
    days = (-355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd
            + (jm - 1) * 31 if jm < 7 else
            -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd
            + (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 1
    while gd > month_days[gm - 1]:
        gd -= month_days[gm - 1]
        gm += 1
    return date(gy, gm, gd)


def fa_date(d):
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return f"{jd} {MONTHS_FA[jm - 1]} {jy}"


def db():
    conn = sqlite3.connect(DB)
    conn.execute("""CREATE TABLE IF NOT EXISTS users(
        user_id INTEGER PRIMARY KEY, cycle_len INTEGER DEFAULT 28,
        period_len INTEGER DEFAULT 5, last_start TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS logs(
        user_id INTEGER, day TEXT, kind TEXT, value TEXT)""")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(users)")]
    for col, ddl in [("premium_until", "TEXT"), ("trial_used", "INTEGER DEFAULT 0"),
                     ("pill_reminder", "INTEGER DEFAULT 0")]:
        if col not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    return conn


def get_user(uid):
    conn = db()
    row = conn.execute("SELECT cycle_len, period_len, last_start FROM users WHERE user_id=?",
                       (uid,)).fetchone()
    if not row:
        conn.execute("INSERT INTO users(user_id) VALUES(?)", (uid,))
        conn.commit()
        row = (28, 5, None)
    conn.close()
    return row


def premium_info(uid):
    get_user(uid)
    conn = db()
    until, trial_used, pill = conn.execute(
        "SELECT premium_until, trial_used, pill_reminder FROM users WHERE user_id=?",
        (uid,)).fetchone()
    conn.close()
    active = bool(until and date.fromisoformat(until) >= date.today())
    days = (date.fromisoformat(until) - date.today()).days if active else 0
    return active, days, bool(trial_used), bool(pill)


def set_field(uid, field, value):
    get_user(uid)
    conn = db()
    conn.execute(f"UPDATE users SET {field}=? WHERE user_id=?", (value, uid))
    conn.commit(); conn.close()


def predict(uid):
    cycle, plen, last = get_user(uid)
    if not last:
        return None
    start = date.fromisoformat(last)
    today = date.today()
    while start + timedelta(days=cycle) <= today:
        start += timedelta(days=cycle)
    nxt = start + timedelta(days=cycle)
    ovulation = nxt - timedelta(days=14)
    return {"cycle": cycle, "plen": plen, "next": nxt, "ovulation": ovulation,
            "fertile": (ovulation - timedelta(days=5), ovulation + timedelta(days=1)),
            "day_of_cycle": (today - start).days + 1}


def phase(day, cycle, plen):
    if day <= plen:
        return "پریود 🌸", "استراحت، آب کافی و غذای آهن‌دار (عدس، اسفناج، گوشت). ورزش سبک مثل پیاده‌روی به درد کمک می‌کند."
    if day <= cycle - 16:
        return "فولیکولار 🌱", "انرژی در حال بالا رفتن است؛ برای ورزش سنگین‌تر و کارهای مهم وقت خوبی است."
    if day <= cycle - 12:
        return "تخمک‌گذاری ✨", "پوست شفاف‌تر و انرژی بالا؛ روزهای باروری نزدیک‌اند."
    return "لوتئال 🌙", "ممکن است PMS داشته باشی؛ خواب منظم، منیزیم و کم کردن کافئین کمک می‌کند."


MENU = InlineKeyboardMarkup([
    [InlineKeyboardButton("🩸 پریودم شروع شد", callback_data="start_today")],
    [InlineKeyboardButton("📅 وضعیت چرخه‌ام", callback_data="status")],
    [InlineKeyboardButton("😊 ثبت حال امروز", callback_data="mood")],
    [InlineKeyboardButton("🤕 ثبت علائم", callback_data="symptoms")],
    [InlineKeyboardButton("💡 نکته امروز", callback_data="tip")],
    [InlineKeyboardButton("⭐ نسخه پریمیوم", callback_data="premium")],
])

MOODS = ["😄 عالی", "🙂 خوب", "😐 معمولی", "😔 غمگین", "😤 عصبی", "😴 خسته"]
SYMPTOMS = ["دل‌درد", "کمردرد", "سردرد", "نفخ", "جوش", "حساسیت سینه", "هوس شیرینی", "بی‌خوابی"]


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    get_user(update.effective_user.id)
    await update.message.reply_text(
        "سلام! 🌸 من همراه چرخه‌ات هستم.\n"
        "تاریخ شروع آخرین پریودت را شمسی بفرست (مثلاً 1405/10/08) یا از دکمه‌ها استفاده کن.\n"
        "طول چرخه: /cycle 28   طول پریود: /plen 5",
        reply_markup=MENU)


async def status_text(uid):
    p = predict(uid)
    if not p:
        return "هنوز تاریخ شروع پریودت را ثبت نکرده‌ای."
    name, tip = phase(p["day_of_cycle"], p["cycle"], p["plen"])
    days_left = (p["next"] - date.today()).days
    return (f"📅 روز {p['day_of_cycle']} از چرخه {p['cycle']} روزه\n"
            f"فاز فعلی: {name}\n"
            f"پریود بعدی: {fa_date(p['next'])} ({days_left} روز دیگر)\n"
            f"تخمک‌گذاری تقریبی: {fa_date(p['ovulation'])}\n"
            f"پنجره باروری: {fa_date(p['fertile'][0])} تا {fa_date(p['fertile'][1])}\n\n"
            f"💡 {tip}\n\n"
            "⚠️ این پیش‌بینی تقریبی است و روش پیشگیری از بارداری محسوب نمی‌شود.")


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data
    if data == "start_today":
        set_field(uid, "last_start", date.today().isoformat())
        await q.edit_message_text("ثبت شد 🌸 مراقب خودت باش.\n\n" + await status_text(uid),
                                  reply_markup=MENU)
    elif data == "status":
        await q.edit_message_text(await status_text(uid), reply_markup=MENU)
    elif data == "mood":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(m, callback_data=f"mood:{m}")]
                                   for m in MOODS])
        await q.edit_message_text("امروز حالت چطوره؟", reply_markup=kb)
    elif data == "symptoms":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(s, callback_data=f"sym:{s}")]
                                   for s in SYMPTOMS])
        await q.edit_message_text("کدام علامت را داری؟", reply_markup=kb)
    elif data.startswith(("mood:", "sym:")):
        kind, value = data.split(":", 1)
        conn = db()
        conn.execute("INSERT INTO logs VALUES(?,?,?,?)",
                     (uid, date.today().isoformat(), kind, value))
        conn.commit(); conn.close()
        await q.edit_message_text(f"ثبت شد: {value} ✅", reply_markup=MENU)
    elif data == "tip":
        p = predict(uid)
        if p:
            name, tip = phase(p["day_of_cycle"], p["cycle"], p["plen"])
            await q.edit_message_text(f"فاز {name}\n💡 {tip}", reply_markup=MENU)
        else:
            await q.edit_message_text("اول تاریخ پریودت را ثبت کن.", reply_markup=MENU)
    elif data == "premium":
        active, days, trial_used, pill = premium_info(uid)
        rows = []
        if active:
            head = f"⭐ پریمیوم تو فعال است؛ {days} روز دیگر باقی مانده."
            rows += [[InlineKeyboardButton("📊 گزارش چرخه و علائم", callback_data="report")],
                     [InlineKeyboardButton("💄 پوست و موی این فاز", callback_data="beauty")],
                     [InlineKeyboardButton("🏃‍♀️ ورزش و تغذیه این فاز", callback_data="workout")],
                     [InlineKeyboardButton(
                         "💊 یادآوری قرص: " + ("روشن ✅" if pill else "خاموش"),
                         callback_data="pill")]]
        elif not trial_used:
            head = ("⭐ پریمیوم را یک ماه رایگان امتحان کن!\n"
                    "📊 گزارش کامل چرخه و علائم برای پزشک\n"
                    "💄 نکته پوست و موی هر فاز\n"
                    "🏃‍♀️ برنامه ورزش و تغذیه هر فاز\n"
                    "💊 یادآوری روزانه قرص و ویتامین\n\n"
                    "بعد از یک ماه، ادامه‌اش ماهانه پولی است؛ هر وقت خواستی لغو کن.")
            rows.append([InlineKeyboardButton("🎁 شروع یک ماه رایگان",
                                              callback_data="trial_start")])
        else:
            head = ("⭐ ماه رایگانت تمام شده.\n"
                    "برای ادامه پریمیوم (گزارش پزشک، پوست و مو، ورزش و تغذیه، "
                    "یادآوری قرص) اشتراک ماهانه بگیر؛ برای پرداخت به ادمین پیام بده.")
        rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back")])
        await q.edit_message_text(head, reply_markup=InlineKeyboardMarkup(rows))
    elif data == "trial_start":
        active, days, trial_used, pill = premium_info(uid)
        if trial_used:
            await q.edit_message_text("ماه رایگانت قبلاً استفاده شده 🌸", reply_markup=MENU)
        else:
            until = date.today() + timedelta(days=30)
            set_field(uid, "premium_until", until.isoformat())
            set_field(uid, "trial_used", 1)
            await q.edit_message_text(
                f"🎉 یک ماه پریمیوم رایگان فعال شد؛ تا {fa_date(until)}\n"
                "از دکمه پریمیوم به همه امکانات دسترسی داری.",
                reply_markup=MENU)
    elif data in ("report", "beauty", "workout", "pill"):
        active, days, trial_used, pill = premium_info(uid)
        if not active:
            await q.edit_message_text("این بخش پریمیوم است ⭐", reply_markup=MENU)
            return
        p = predict(uid)
        if data == "pill":
            set_field(uid, "pill_reminder", 0 if pill else 1)
            await q.edit_message_text(
                "💊 یادآوری قرص " + ("خاموش شد." if pill else "روشن شد؛ هر روز ساعت ۹ یادآوری می‌کنم."),
                reply_markup=MENU)
        elif not p:
            await q.edit_message_text("اول تاریخ پریودت را ثبت کن.", reply_markup=MENU)
        elif data == "report":
            conn = db()
            rows = conn.execute(
                "SELECT kind, value, COUNT(*) FROM logs WHERE user_id=? "
                "GROUP BY kind, value ORDER BY COUNT(*) DESC", (uid,)).fetchall()
            conn.close()
            lines = [f"• {v}: {c} بار" for k, v, c in rows] or ["هنوز چیزی ثبت نکرده‌ای."]
            await q.edit_message_text(
                "📊 گزارش تو\n" + await status_text(uid) +
                "\n\nثبت‌های تو:\n" + "\n".join(lines) +
                "\n\nاین گزارش را می‌توانی برای پزشکت بفرستی.",
                reply_markup=MENU)
        elif data == "beauty":
            name, _ = phase(p["day_of_cycle"], p["cycle"], p["plen"])
            tips = {
                "پریود 🌸": "پوست حساس‌تر است؛ لایه‌برداری و محصولات قوی را عقب بینداز، آبرسان بزن.",
                "فولیکولار 🌱": "بهترین وقت برای رنگ مو و کارهای پوستی؛ پوست سریع‌تر ترمیم می‌شود.",
                "تخمک‌گذاری ✨": "پوست در شفاف‌ترین حالت است؛ برای عکس و مهمانی عالی است.",
                "لوتئال 🌙": "احتمال جوش بیشتر است؛ شوینده ملایم و ضدجوش موضعی استفاده کن.",
            }
            await q.edit_message_text(f"💄 فاز {name}\n{tips[name]}", reply_markup=MENU)
        else:
            name, _ = phase(p["day_of_cycle"], p["cycle"], p["plen"])
            tips = {
                "پریود 🌸": "پیاده‌روی و یوگای سبک؛ غذای آهن‌دار و آب کافی.",
                "فولیکولار 🌱": "تمرین قدرتی و هوازی سنگین‌تر؛ پروتئین کافی بخور.",
                "تخمک‌گذاری ✨": "اوج انرژی؛ تمرین‌های گروهی و رکورد زدن.",
                "لوتئال 🌙": "تمرین متوسط و کششی؛ منیزیم و خواب منظم برای PMS.",
            }
            await q.edit_message_text(f"🏃‍♀️ فاز {name}\n{tips[name]}", reply_markup=MENU)
    elif data == "back":
        await q.edit_message_text("منوی اصلی 🌸", reply_markup=MENU)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        if "/" in text:
            jy, jm, jd = (int(x) for x in text.split("/"))
            d = jalali_to_gregorian(jy, jm, jd)
        else:
            d = date.fromisoformat(text)
    except Exception:
        await update.message.reply_text("تاریخ را شمسی این‌طور بفرست: 1405/10/08", reply_markup=MENU)
        return
    set_field(update.effective_user.id, "last_start", d.isoformat())
    await update.message.reply_text("ثبت شد ✅\n\n" + await status_text(update.effective_user.id),
                                    reply_markup=MENU)


async def set_cycle(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        n = int(ctx.args[0]); assert 20 <= n <= 45
    except Exception:
        await update.message.reply_text("مثال: /cycle 28")
        return
    set_field(update.effective_user.id, "cycle_len", n)
    await update.message.reply_text(f"طول چرخه {n} روز ثبت شد ✅")


async def set_plen(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        n = int(ctx.args[0]); assert 2 <= n <= 10
    except Exception:
        await update.message.reply_text("مثال: /plen 5")
        return
    set_field(update.effective_user.id, "period_len", n)
    await update.message.reply_text(f"طول پریود {n} روز ثبت شد ✅")


async def daily_reminders(ctx: ContextTypes.DEFAULT_TYPE):
    conn = db()
    users = [r[0] for r in conn.execute("SELECT user_id FROM users WHERE last_start IS NOT NULL")]
    conn.close()
    for uid in users:
        p = predict(uid)
        if not p:
            continue
        days_left = (p["next"] - date.today()).days
        msg = None
        if days_left == 3:
            msg = "🌸 سه روز دیگر پریودت شروع می‌شود؛ وسایلت را آماده کن."
        elif days_left == 0:
            msg = "🩸 امروز روز شروع پریودت است. مراقب خودت باش."
        elif date.today() == p["ovulation"]:
            msg = "✨ امروز روز تقریبی تخمک‌گذاری است."
        active, days, trial_used, pill = premium_info(uid)
        if active and pill:
            msg = (msg + "\n" if msg else "") + "💊 قرص/ویتامینت را یادت نره."
        if active and days == 3:
            msg = (msg + "\n" if msg else "") + "⭐ سه روز دیگر پریمیومت تمام می‌شود؛ برای تمدید به ادمین پیام بده."
        if msg:
            try:
                await ctx.bot.send_message(uid, msg)
            except Exception:
                pass


def main():
    token = os.environ["BOT_TOKEN"]
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cycle", set_cycle))
    app.add_handler(CommandHandler("plen", set_plen))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_daily(daily_reminders, time=time(hour=9, minute=0))
    webhook_url = os.environ.get("WEBHOOK_URL")
    if webhook_url:
        app.run_webhook(listen="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                        url_path=token, webhook_url=f"{webhook_url.rstrip('/')}/{token}")
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
