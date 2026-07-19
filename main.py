import logging
import json
import os
import re
import sys
import time
import ipaddress
import tempfile
import asyncio
from datetime import datetime

import aiohttp
import telebot
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

# ══════════════════════════════════════════════
#  CONFIGURATION — edit these before running
# ══════════════════════════════════════════════
BOT_TOKEN     = "8651341218:AAG4NC9Qz50o2oGwN39rQEBp4YmHSwOvXKE"
OWNER_ID      = 8786573058
CHANNEL2_ID   = -1003741568328
CHANNEL1_LINK = "https://t.me/darkownerX4"
CHANNEL2_LINK = "https://t.me/HARSHA_CODES"
WELCOME_IMG   = "https://t.me/HARSHA_CODES/615"

BOT_NAME    = "HARSHA ID FINDER BOT"
VERSION     = "1.1.0"
DEVELOPER   = "@invalidharsha"
CHANNEL_TAG = "@HARSHA_CODES"
SUPPORT     = "@invalidharsha"

APIS = {
    "vehicle": "https://vahan-x-rto.hcjffjggjf.workers.dev/?vehicle={vehicle_number}",
    "aadhar":  "https://aadharsapidata.vercel.app/?apikey=toxicadminn&aadhaar={aadhar}",
    "ifsc":    "https://sbsakib.eu.cc/apis/ifsc_info?key=Demo&ifsc={ifsc}",
    "ip":      "https://sbsakib.eu.cc/apis/ip_info?key=Demo&ip={ip}",
    "number":  "https://codex-numinfo.kesug.com/api.php?key=DRIFT-&num={number}",
    "pincode": "https://sbsakib.eu.cc/apis/pincode_info?key=Demo&pincode={pincode}",
}

ALLOWED_GROUPS_FILE = "allowed_groups.json"
USERS_DB_FILE       = "users_db.json"

# ══════════════════════════════════════════════
#  LOGGING
# ══════════════════════════════════════════════
logging.basicConfig(
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    level=logging.INFO,
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════
#  BOT + GLOBALS
# ══════════════════════════════════════════════
bot            = telebot.TeleBot(BOT_TOKEN, parse_mode=None)
action_sessions: dict = {}
bot_start_time = time.time()
_api_cache: dict = {}
CACHE_TTL = 45

DIV          = "━━━━━━━━━━━━━━━━━━━━━━"
DIV2         = "─────────────────────"
VALID_STATUS = {"member", "administrator", "creator"}

# ══════════════════════════════════════════════
#  DATABASE
# ══════════════════════════════════════════════
def load_json(filename: str, default):
    try:
        if os.path.exists(filename):
            with open(filename, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.error(f"load_json({filename}): {e}")
    return default

def save_json(filename: str, data):
    try:
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"save_json({filename}): {e}")

def load_groups() -> set:
    return set(load_json(ALLOWED_GROUPS_FILE, []))

def save_groups(g: set):
    save_json(ALLOWED_GROUPS_FILE, list(g))

def load_users() -> dict:
    return load_json(USERS_DB_FILE, {})

def save_users(db: dict):
    save_json(USERS_DB_FILE, db)

def upsert_user(user) -> bool:
    db  = load_users()
    uid = str(user.id)
    now = datetime.now().isoformat()
    is_new = uid not in db
    if is_new:
        db[uid] = {
            "username":      user.username,
            "first_name":    user.first_name,
            "last_name":     user.last_name,
            "joined_date":   now,
            "last_active":   now,
            "command_count": 0,
        }
        logger.info(f"NEW USER | {user.id} | @{user.username or 'N/A'} | {user.first_name}")
    else:
        db[uid]["last_active"] = now
        db[uid]["username"]    = user.username   or db[uid].get("username")
        db[uid]["first_name"]  = user.first_name or db[uid].get("first_name")
        db[uid]["last_name"]   = user.last_name  or db[uid].get("last_name")
    save_users(db)
    return is_new

# ══════════════════════════════════════════════
#  CHANNEL MEMBERSHIP
# ══════════════════════════════════════════════
def is_member(uid: int) -> bool:
    try:
        return bot.get_chat_member(CHANNEL2_ID, uid).status in VALID_STATUS
    except Exception as e:
        logger.warning(f"is_member({uid}): {e}")
        return False

def check_access(message) -> bool:
    ct = message.chat.type
    if ct == "private":
        if not is_member(message.from_user.id):
            send_join_prompt(message.chat.id)
            return False
    elif ct in ("group", "supergroup"):
        if message.chat.id not in load_groups():
            bot.reply_to(
                message,
                "❌ Bot not enabled in this group.\nAsk the owner to run `/allow`.",
                parse_mode="Markdown",
            )
            return False
    return True

def send_join_prompt(chat_id: int):
    text = (
        f"🔐 *Access Restricted*\n\n"
        f"You must join our official channel to use *{BOT_NAME}*.\n\n"
        f"📌 *Steps:*\n"
        f"1️⃣ Join the channel below\n"
        f"2️⃣ Tap ✅ *Verify Membership*\n\n"
        f"_{DIV2}_"
    )
    kb = InlineKeyboardMarkup()
    kb.row(InlineKeyboardButton("📢 Join Channel 1", url=CHANNEL1_LINK))
    kb.row(InlineKeyboardButton("📢 Join Channel 2", url=CHANNEL2_LINK))
    kb.row(InlineKeyboardButton("✅ Verify Membership", callback_data="verify_membership"))
    try:
        bot.send_photo(chat_id, WELCOME_IMG, caption=text,
                       reply_markup=kb, parse_mode="Markdown")
    except Exception:
        bot.send_message(chat_id, text, reply_markup=kb, parse_mode="Markdown")

# ══════════════════════════════════════════════
#  OWNER NOTIFICATION
# ══════════════════════════════════════════════
def notify_owner(user):
    now  = datetime.now()
    name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Unknown"
    try:
        bot.send_message(
            OWNER_ID,
            f"🔔 *New User Alert!*\n\n"
            f"👤 Name: `{name}`\n"
            f"🆔 ID: `{user.id}`\n"
            f"📛 Username: @{user.username or 'N/A'}\n"
            f"📅 Date: `{now.strftime('%d %b %Y')}`\n"
            f"🕐 Time: `{now.strftime('%I:%M %p')}`\n\n"
            f"_{BOT_NAME} v{VERSION}_",
            parse_mode="Markdown",
        )
    except Exception as e:
        logger.error(f"notify_owner: {e}")

# ══════════════════════════════════════════════
#  KEYBOARDS
# ══════════════════════════════════════════════
def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("🆔 Aadhaar",    callback_data="tool_aadhar"),
        InlineKeyboardButton("🚗 Vehicle",     callback_data="tool_vehicle"),
        InlineKeyboardButton("📱 Number Info", callback_data="tool_number"),
        InlineKeyboardButton("🏦 IFSC",        callback_data="tool_ifsc"),
        InlineKeyboardButton("🌍 IP Lookup",   callback_data="tool_ip"),
        InlineKeyboardButton("📮 Pincode",     callback_data="tool_pincode"),
        InlineKeyboardButton("🪪 PAN",         callback_data="tool_pan"),
        InlineKeyboardButton("💳 UPI",         callback_data="tool_upi"),
        InlineKeyboardButton("💸 Fampay",      callback_data="tool_fampay"),
        InlineKeyboardButton("💣 OTP Bomber",  callback_data="tool_bomber"),
        InlineKeyboardButton("☕ Coffee",       callback_data="tool_coffee"),
        InlineKeyboardButton("🆘 Help",        callback_data="cb_help"),
        InlineKeyboardButton("ℹ️ About",       callback_data="cb_about"),
        InlineKeyboardButton("📊 Bot Stats",   callback_data="cb_stats"),
    )
    return kb

def tool_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("❌ Cancel",    callback_data="cb_cancel"),
        InlineKeyboardButton("🏠 Main Menu", callback_data="cb_menu"),
    )
    return kb

def back_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🔙 Back to Menu", callback_data="cb_menu"))
    return kb

# ══════════════════════════════════════════════
#  FORMATTING HELPERS
# ══════════════════════════════════════════════
def footer() -> str:
    return f"\n{DIV2}\n👨‍💻 Dev: {DEVELOPER}  |  📢 {CHANNEL_TAG}"

def fmt_val(v) -> str:
    return "`N/A`" if (v is None or v == "") else f"`{v}`"

def fmt_dict(d, level: int = 0) -> str:
    lines = []
    pad   = "  " * level
    if isinstance(d, dict):
        for k, v in d.items():
            label = str(k).replace("_", " ").title()
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}📌 *{label}:*")
                lines.append(fmt_dict(v, level + 1))
            else:
                lines.append(f"{pad}• *{label}:* {fmt_val(v)}")
    elif isinstance(d, list):
        for i, item in enumerate(d, 1):
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}*[{i}]*")
                lines.append(fmt_dict(item, level + 1))
            else:
                lines.append(f"{pad}• {fmt_val(item)}")
    else:
        lines.append(f"{pad}{fmt_val(d)}")
    return "\n".join(lines)

def build_card(title: str, icon: str, query: str, data) -> str:
    body = fmt_dict(data) if isinstance(data, (dict, list)) else fmt_val(data)
    return (
        f"{DIV}\n"
        f"{icon} *{title}*\n"
        f"{DIV}\n\n"
        f"🔎 Query: `{query}`\n\n"
        f"{body}"
        f"{footer()}"
    )

def send_card(chat_id: int, reply_msg, title: str, icon: str, query: str, data):
    text = build_card(title, icon, query, data)
    if len(text) > 4000:
        plain = (
            f"{title}\nQuery: {query}\n\n"
            + (fmt_dict(data) if isinstance(data, (dict, list)) else str(data))
            + f"\n\nDev: {DEVELOPER} | Channel: {CHANNEL_TAG}"
        )
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt",
                                         delete=False, encoding="utf-8") as f:
            f.write(plain)
            tmp = f.name
        with open(tmp, "rb") as f:
            bot.send_document(
                chat_id, f,
                caption=(
                    f"{icon} *{title}*\n🔎 `{query}`\n\n"
                    f"_Result too large — sent as file._\n{footer()}"
                ),
                parse_mode="Markdown",
                reply_to_message_id=reply_msg.message_id if reply_msg else None,
            )
        os.unlink(tmp)
        return
    if reply_msg:
        bot.reply_to(reply_msg, text, parse_mode="Markdown")
    else:
        bot.send_message(chat_id, text, parse_mode="Markdown")

def under_construction(chat_id: int):
    bot.send_message(
        chat_id,
        f"🏗️ *Under Construction*\n\n"
        f"This tool is not yet available.\n"
        f"It will be ready in the next update.\n\n"
        f"Stay tuned → {CHANNEL_TAG}",
        reply_markup=back_kb(),
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  ASYNC API — session reuse + retry + cache
# ══════════════════════════════════════════════
_session = None

async def get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            connector=aiohttp.TCPConnector(limit=20),
        )
    return _session

async def _fetch(url: str, retries: int = 3):
    cached = _api_cache.get(url)
    if cached:
        ts, data = cached
        if time.time() - ts < CACHE_TTL:
            logger.info(f"CACHE HIT | {url[:60]}")
            return data

    timeout  = aiohttp.ClientTimeout(total=15, connect=5)
    session  = await get_session()
    last_err = {"error": "All retries failed. Please try again later."}

    for attempt in range(1, retries + 1):
        try:
            async with session.get(url, timeout=timeout) as resp:
                if resp.status != 200:
                    last_err = {"error": f"Server returned HTTP {resp.status}"}
                    logger.warning(f"API HTTP {resp.status} | attempt {attempt} | {url[:60]}")
                    await asyncio.sleep(1)
                    continue
                ct = resp.headers.get("Content-Type", "")
                if "application/json" in ct:
                    data = await resp.json(content_type=None)
                else:
                    text = await resp.text()
                    try:
                        data = json.loads(text)
                    except Exception:
                        data = {"response": text[:1000]}
                _api_cache[url] = (time.time(), data)
                logger.info(f"API OK | attempt {attempt} | {url[:60]}")
                return data
        except asyncio.TimeoutError:
            last_err = {"error": "Request timed out. Please try again."}
            logger.warning(f"API TIMEOUT | attempt {attempt} | {url[:60]}")
        except Exception as e:
            last_err = {"error": str(e)[:200]}
            logger.error(f"API ERROR | attempt {attempt} | {url[:60]} | {e}")
        if attempt < retries:
            await asyncio.sleep(1.5 * attempt)

    return last_err

def run_async(coro):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(asyncio.run, coro).result()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)

def call_api(message, title: str, icon: str, url: str, query: str):
    loading = bot.reply_to(
        message,
        f"⏳ *Fetching {title}...*\n_Please wait a moment._",
        parse_mode="Markdown",
    )
    try:
        data = run_async(_fetch(url))
        try:
            bot.delete_message(message.chat.id, loading.message_id)
        except Exception:
            pass
        if isinstance(data, dict) and "error" in data and len(data) == 1:
            logger.warning(f"API FAIL | {title} | {query} | {data['error']}")
            bot.reply_to(
                message,
                f"❌ *{title} Failed*\n\n"
                f"⚠️ _{data['error']}_\n\n"
                f"_Please try again later._\n{footer()}",
                parse_mode="Markdown",
            )
            return
        logger.info(f"API SUCCESS | {title} | {query}")
        send_card(message.chat.id, message, title, icon, query, data)
    except Exception as e:
        logger.error(f"call_api exception | {title} | {e}")
        try:
            bot.delete_message(message.chat.id, loading.message_id)
        except Exception:
            pass
        bot.reply_to(
            message,
            f"❌ Unexpected error: `{str(e)[:200]}`\n_Please try again._",
            parse_mode="Markdown",
        )

# ══════════════════════════════════════════════
#  VALIDATORS
# ══════════════════════════════════════════════
def valid_aadhar(a: str) -> bool:
    d = ''.join(filter(str.isdigit, a))
    return len(d) == 12 and not d.startswith("0")

def valid_vehicle(rc: str) -> bool:
    rc = re.sub(r"\s+", "", rc).upper()
    return bool(re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$", rc)) or len(rc) >= 8

def valid_ifsc(code: str) -> bool:
    return bool(re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", code.upper()))

def valid_mobile(num: str) -> bool:
    d = ''.join(filter(str.isdigit, num))
    return 10 <= len(d) <= 13

def valid_ip(ip: str) -> bool:
    for cls in (ipaddress.IPv4Address, ipaddress.IPv6Address):
        try:
            cls(ip)
            return True
        except Exception:
            pass
    return False

def valid_pincode(p: str) -> bool:
    return bool(re.match(r"^[1-9][0-9]{5}$", p))

# ══════════════════════════════════════════════
#  WELCOME TEXT
# ══════════════════════════════════════════════
def welcome_text(first: str) -> str:
    return (
        f"{DIV}\n"
        f"👋 *Hello, {first}!*\n"
        f"{DIV}\n\n"
        f"✨ Welcome to *{BOT_NAME}*\n\n"
        f"I provide powerful information lookup tools.\n"
        f"Tap any button below to get started.\n\n"
        f"{DIV2}\n"
        f"👨‍💻 Developer: {DEVELOPER}\n"
        f"📢 Channel: {CHANNEL_TAG}\n"
        f"🔖 Version: `v{VERSION}`"
    )

# ══════════════════════════════════════════════
#  /start
# ══════════════════════════════════════════════
@bot.message_handler(commands=["start"])
def cmd_start(message):
    user = message.from_user
    logger.info(f"START | {user.id} | @{user.username or 'N/A'} | {message.chat.type}")

    if message.chat.type in ("group", "supergroup"):
        if message.chat.id not in load_groups():
            bot.reply_to(
                message,
                "❌ Bot not enabled here. Ask the owner to run `/allow`.",
                parse_mode="Markdown",
            )
            return
        bot.reply_to(
            message,
            f"👋 *{BOT_NAME}*\n\nUse /help to see commands.",
            parse_mode="Markdown",
        )
        return

    if not is_member(user.id):
        send_join_prompt(message.chat.id)
        return

    is_new = upsert_user(user)
    if is_new:
        notify_owner(user)

    bot.send_message(
        message.chat.id,
        welcome_text(user.first_name or "there"),
        reply_markup=main_menu(),
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  /help
# ══════════════════════════════════════════════
@bot.message_handler(commands=["help"])
def cmd_help(message):
    send_help(message.chat.id)

def send_help(chat_id: int):
    bot.send_message(
        chat_id,
        f"{DIV}\n🆘 *{BOT_NAME} — Help*\n{DIV}\n\n"
        f"🔍 *Available Tools:*\n"
        f"  🆔 Aadhaar Lookup\n"
        f"  🚗 Vehicle / RC Lookup\n"
        f"  📱 Mobile Number Info\n"
        f"  🏦 IFSC / Bank Lookup\n"
        f"  🌍 IP Address Lookup\n"
        f"  📮 Pincode Lookup\n"
        f"  🪪 PAN _(coming soon)_\n"
        f"  💳 UPI _(coming soon)_\n"
        f"  💸 Fampay _(coming soon)_\n"
        f"  💣 OTP Bomber _(coming soon)_\n\n"
        f"📲 *How to Use:*\n"
        f"Tap a button → Send the input → Get instant results.\n\n"
        f"⌨️ *Commands:*\n"
        f"  `/start` — Main menu\n"
        f"  `/help` — This page\n"
        f"  `/ping` — Bot status\n"
        f"  `/cancel` — Cancel current action\n"
        f"  `/aadhar` `/vehicle` `/num`\n"
        f"  `/ifsc` `/ip` `/pincode`\n\n"
        f"👑 *Owner Commands:*\n"
        f"  `/allow` `/broadcast` `/users`\n"
        f"  `/stats` `/backup` `/load`\n\n"
        f"{DIV2}\n"
        f"👨‍💻 Developer: {DEVELOPER}\n"
        f"📢 Channel: {CHANNEL_TAG}\n"
        f"💬 Support: {SUPPORT}\n"
        f"🔖 Version: `v{VERSION}`",
        reply_markup=back_kb(),
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  /ping
# ══════════════════════════════════════════════
@bot.message_handler(commands=["ping"])
def cmd_ping(message):
    t0  = time.time()
    msg = bot.reply_to(message, "🏓 _Pinging..._", parse_mode="Markdown")
    lat = round((time.time() - t0) * 1000, 2)
    up  = int(time.time() - bot_start_time)
    h, r = divmod(up, 3600)
    m, s = divmod(r, 60)
    bot.edit_message_text(
        f"🏓 *PONG!*\n\n"
        f"✅ Status: `Online`\n"
        f"⚡ Latency: `{lat} ms`\n"
        f"⏱️ Uptime: `{h}h {m}m {s}s`\n"
        f"🔖 Version: `v{VERSION}`",
        chat_id=message.chat.id,
        message_id=msg.message_id,
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  /cancel
# ══════════════════════════════════════════════
@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    uid = message.from_user.id
    if uid in action_sessions:
        action_sessions.pop(uid)
        bot.reply_to(
            message,
            "❌ *Action cancelled.*\n\nUse /start to open the menu.",
            parse_mode="Markdown",
        )
    else:
        bot.reply_to(message, "ℹ️ No active action to cancel.")

# ══════════════════════════════════════════════
#  TOOL CONFIG
# ══════════════════════════════════════════════
TOOL_MAP = {
    "tool_aadhar":  ("🆔 Aadhaar Lookup",  "aadhar",
                     "📋 Send your *12-digit Aadhaar number*:"),
    "tool_vehicle": ("🚗 Vehicle Lookup",   "vehicle",
                     "📋 Send the *vehicle RC number*\n_(e.g. `MH12AB1234`)_:"),
    "tool_number":  ("📱 Number Info",      "number",
                     "📋 Send the *mobile number*\n_(10–13 digits, e.g. `9876543210`)_:"),
    "tool_ifsc":    ("🏦 IFSC Lookup",      "ifsc",
                     "📋 Send the *IFSC code*\n_(11 chars, e.g. `SBIN0001234`)_:"),
    "tool_ip":      ("🌍 IP Lookup",        "ip",
                     "📋 Send the *IP address* _(IPv4 or IPv6)_:"),
    "tool_pincode": ("📮 Pincode Lookup",   "pincode",
                     "📋 Send the *6-digit pincode*:"),
}
UNDER_CONST = {"tool_pan", "tool_upi", "tool_fampay", "tool_bomber", "tool_coffee"}

# ══════════════════════════════════════════════
#  CALLBACK ROUTER
# ══════════════════════════════════════════════
@bot.callback_query_handler(func=lambda c: True)
def cb_router(call):
    cid  = call.message.chat.id
    uid  = call.from_user.id
    data = call.data

    # Main menu
    if data == "cb_menu":
        bot.answer_callback_query(call.id)
        action_sessions.pop(uid, None)
        text = welcome_text(call.from_user.first_name or "there")
        try:
            bot.edit_message_text(
                text, chat_id=cid,
                message_id=call.message.message_id,
                reply_markup=main_menu(), parse_mode="Markdown",
            )
        except Exception:
            bot.send_message(cid, text, reply_markup=main_menu(), parse_mode="Markdown")
        return

    # Cancel
    if data == "cb_cancel":
        bot.answer_callback_query(call.id, "❌ Cancelled")
        action_sessions.pop(uid, None)
        bot.send_message(
            cid,
            "❌ *Action cancelled.*\n\nUse /start to open the menu.",
            parse_mode="Markdown",
        )
        return

    # Help
    if data == "cb_help":
        bot.answer_callback_query(call.id)
        send_help(cid)
        return

    # About
    if data == "cb_about":
        bot.answer_callback_query(call.id)
        send_about(cid)
        return

    # Stats
    if data == "cb_stats":
        bot.answer_callback_query(call.id)
        send_bot_stats(cid)
        return

    # Verify membership
    if data == "verify_membership":
        handle_verify(call)
        return

    # Under construction tools
    if data in UNDER_CONST:
        bot.answer_callback_query(call.id)
        under_construction(cid)
        return

    # Working tool buttons
    if data in TOOL_MAP:
        if not is_member(uid):
            bot.answer_callback_query(call.id, "❌ Join the channel first!", show_alert=True)
            send_join_prompt(cid)
            return
        bot.answer_callback_query(call.id)
        title, _, prompt = TOOL_MAP[data]
        msg = bot.send_message(
            cid,
            f"*{title}*\n\n{prompt}\n\n_Tap ❌ Cancel to abort._",
            reply_markup=tool_kb(),
            parse_mode="Markdown",
        )
        action_sessions[uid] = {"action": data, "prompt_id": msg.message_id}
        return

    # Unknown callback — silently acknowledge
    bot.answer_callback_query(call.id)

# ══════════════════════════════════════════════
#  VERIFY MEMBERSHIP
# ══════════════════════════════════════════════
def handle_verify(call):
    uid = call.from_user.id
    cid = call.message.chat.id
    if not is_member(uid):
        bot.answer_callback_query(call.id, "❌ You haven't joined yet!", show_alert=True)
        return
    is_new = upsert_user(call.from_user)
    if is_new:
        notify_owner(call.from_user)
    bot.answer_callback_query(call.id, "✅ Verified! Welcome.")
    text = welcome_text(call.from_user.first_name or "there")
    for fn in (
        lambda: bot.edit_message_caption(
            caption=text, chat_id=cid,
            message_id=call.message.message_id,
            reply_markup=main_menu(), parse_mode="Markdown",
        ),
        lambda: bot.edit_message_text(
            text, chat_id=cid,
            message_id=call.message.message_id,
            reply_markup=main_menu(), parse_mode="Markdown",
        ),
        lambda: bot.send_message(cid, text, reply_markup=main_menu(), parse_mode="Markdown"),
    ):
        try:
            fn()
            break
        except Exception:
            continue

# ══════════════════════════════════════════════
#  TOOL INPUT HANDLER
# ══════════════════════════════════════════════
@bot.message_handler(
    func=lambda m: (
        m.from_user.id in action_sessions
        and isinstance(action_sessions.get(m.from_user.id), dict)
        and action_sessions[m.from_user.id].get("action", "").startswith("tool_")
    )
)
def process_tool_input(message):
    uid    = message.from_user.id
    sess   = action_sessions.pop(uid, {})
    action = sess.get("action", "")
    raw    = (message.text or "").strip()

    if action == "tool_aadhar":
        digits = ''.join(filter(str.isdigit, raw))
        if not valid_aadhar(digits):
            bot.reply_to(
                message,
                "❌ *Invalid Aadhaar*\n\n"
                "Must be exactly 12 digits and cannot start with 0.\n"
                "_Example: `987612345678`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "Aadhaar Lookup", "🆔",
                 APIS["aadhar"].format(aadhar=digits), digits)

    elif action == "tool_vehicle":
        rc = re.sub(r"\s+", "", raw).upper()
        if not valid_vehicle(rc):
            bot.reply_to(
                message,
                "❌ *Invalid RC Number*\n\n"
                "Format: State Code + RTO + Series + Number\n"
                "_Example: `DL01AB1234`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "Vehicle Lookup", "🚗",
                 APIS["vehicle"].format(vehicle_number=rc), rc)

    elif action == "tool_number":
        digits = ''.join(filter(str.isdigit, raw))
        if not valid_mobile(digits):
            bot.reply_to(
                message,
                "❌ *Invalid Mobile Number*\n\n"
                "Must be 10–13 digits.\n"
                "_Example: `9876543210`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "Number Info", "📱",
                 APIS["number"].format(number=digits), digits)

    elif action == "tool_ifsc":
        ifsc = raw.upper()
        if not valid_ifsc(ifsc):
            bot.reply_to(
                message,
                "❌ *Invalid IFSC Code*\n\n"
                "Format: 4 letters + `0` + 6 alphanumeric chars.\n"
                "_Example: `SBIN0001234`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "IFSC Lookup", "🏦",
                 APIS["ifsc"].format(ifsc=ifsc), ifsc)

    elif action == "tool_ip":
        if not valid_ip(raw):
            bot.reply_to(
                message,
                "❌ *Invalid IP Address*\n\n"
                "Enter a valid IPv4 or IPv6 address.\n"
                "_Example: `8.8.8.8`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "IP Lookup", "🌍",
                 APIS["ip"].format(ip=raw), raw)

    elif action == "tool_pincode":
        if not valid_pincode(raw):
            bot.reply_to(
                message,
                "❌ *Invalid Pincode*\n\n"
                "Must be exactly 6 digits and cannot start with 0.\n"
                "_Example: `560001`_",
                parse_mode="Markdown",
            )
            return
        call_api(message, "Pincode Lookup", "📮",
                 APIS["pincode"].format(pincode=raw), raw)

# ══════════════════════════════════════════════
#  ABOUT PAGE
# ══════════════════════════════════════════════
def send_about(chat_id: int):
    py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    tb = telebot.__version__
    bot.send_message(
        chat_id,
        f"{DIV}\nℹ️ *About {BOT_NAME}*\n{DIV}\n\n"
        f"🤖 *Bot Name:* `{BOT_NAME}`\n"
        f"🔖 *Version:* `v{VERSION}`\n"
        f"👨‍💻 *Developer:* {DEVELOPER}\n"
        f"📢 *Channel:* {CHANNEL_TAG}\n\n"
        f"{DIV2}\n"
        f"🐍 *Python:* `v{py}`\n"
        f"📦 *pyTelegramBotAPI:* `v{tb}`\n\n"
        f"{DIV2}\n"
        f"✨ *Features:*\n"
        f"  • 🆔 Aadhaar Lookup\n"
        f"  • 🚗 Vehicle Lookup\n"
        f"  • 📱 Number Info\n"
        f"  • 🏦 IFSC Lookup\n"
        f"  • 🌍 IP Lookup\n"
        f"  • 📮 Pincode Lookup\n"
        f"  • 💾 Auto DB & Backup\n"
        f"  • 📢 Broadcast\n"
        f"  • 🔐 Channel Verification\n"
        f"  • 👑 Owner Controls\n"
        f"  • ⚡ API Cache & Retry\n"
        f"  _(+ more coming soon)_",
        reply_markup=back_kb(),
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  BOT STATS PAGE
# ══════════════════════════════════════════════
def send_bot_stats(chat_id: int):
    db     = load_users()
    groups = load_groups()
    up     = int(time.time() - bot_start_time)
    h, r   = divmod(up, 3600)
    m, s   = divmod(r, 60)
    py     = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    bot.send_message(
        chat_id,
        f"{DIV}\n📊 *Bot Statistics*\n{DIV}\n\n"
        f"⏱️ *Uptime:* `{h}h {m}m {s}s`\n"
        f"🕐 *Started:* `{datetime.fromtimestamp(bot_start_time).strftime('%d %b %Y %I:%M %p')}`\n\n"
        f"{DIV2}\n"
        f"👥 *Total Users:* `{len(db)}`\n"
        f"🏘️ *Active Groups:* `{len(groups)}`\n"
        f"💾 *DB Size:* `{len(json.dumps(db))} bytes`\n"
        f"⚡ *Cache Entries:* `{len(_api_cache)}`\n"
        f"🐍 *Python:* `v{py}`\n"
        f"🔖 *Version:* `v{VERSION}`"
        f"{footer()}",
        reply_markup=back_kb(),
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  LEGACY SLASH COMMANDS
# ══════════════════════════════════════════════
@bot.message_handler(commands=["aadhar", "AADHAR"])
def cmd_aadhar(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/AADHAR <12-digit-number>`", parse_mode="Markdown")
        return
    d = ''.join(filter(str.isdigit, args[1]))
    if not valid_aadhar(d):
        bot.reply_to(message, "❌ Invalid Aadhaar. Must be 12 digits.", parse_mode="Markdown")
        return
    call_api(message, "Aadhaar Lookup", "🆔", APIS["aadhar"].format(aadhar=d), d)

@bot.message_handler(commands=["vehicle", "VEHICLE"])
def cmd_vehicle(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/VEHICLE <RC_NUMBER>`", parse_mode="Markdown")
        return
    rc = re.sub(r"\s+", "", args[1]).upper()
    if not valid_vehicle(rc):
        bot.reply_to(message, "❌ Invalid RC. Example: `MH12AB1234`", parse_mode="Markdown")
        return
    call_api(message, "Vehicle Lookup", "🚗", APIS["vehicle"].format(vehicle_number=rc), rc)

@bot.message_handler(commands=["num", "NUM"])
def cmd_number(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/NUM <phone_number>`", parse_mode="Markdown")
        return
    d = ''.join(filter(str.isdigit, args[1]))
    if not valid_mobile(d):
        bot.reply_to(message, "❌ Invalid number. Must be 10–13 digits.", parse_mode="Markdown")
        return
    call_api(message, "Number Info", "📱", APIS["number"].format(number=d), d)

@bot.message_handler(commands=["pincode", "PINCODE"])
def cmd_pincode(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/PINCODE <6-digit-code>`", parse_mode="Markdown")
        return
    p = args[1]
    if not valid_pincode(p):
        bot.reply_to(message, "❌ Invalid pincode. Must be 6 digits.", parse_mode="Markdown")
        return
    call_api(message, "Pincode Lookup", "📮", APIS["pincode"].format(pincode=p), p)

@bot.message_handler(commands=["ifsc", "IFSC"])
def cmd_ifsc(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/IFSC <IFSC_CODE>`", parse_mode="Markdown")
        return
    ifsc = args[1].upper()
    if not valid_ifsc(ifsc):
        bot.reply_to(message, "❌ Invalid IFSC. Example: `SBIN0001234`", parse_mode="Markdown")
        return
    call_api(message, "IFSC Lookup", "🏦", APIS["ifsc"].format(ifsc=ifsc), ifsc)

@bot.message_handler(commands=["ip", "IP"])
def cmd_ip(message):
    if not check_access(message):
        return
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/IP <ip_address>`", parse_mode="Markdown")
        return
    ip = args[1].strip()
    if not valid_ip(ip):
        bot.reply_to(message, "❌ Invalid IP. Example: `8.8.8.8`", parse_mode="Markdown")
        return
    call_api(message, "IP Lookup", "🌍", APIS["ip"].format(ip=ip), ip)

@bot.message_handler(commands=["pan", "PAN", "upi", "UPI", "fampay", "FAMPAY"])
def cmd_uc_slash(message):
    under_construction(message.chat.id)

# ══════════════════════════════════════════════
#  OWNER — /allow
# ══════════════════════════════════════════════
@bot.message_handler(commands=["allow"])
def cmd_allow(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /allow | {message.from_user.id}")
    args = message.text.split()
    if len(args) != 2:
        bot.reply_to(message, "Usage: `/allow <group_id>`", parse_mode="Markdown")
        return
    try:
        gid = int(args[1])
        if gid > 0:
            bot.reply_to(message, "❌ Group ID must be negative.")
            return
        groups = load_groups()
        if gid in groups:
            bot.reply_to(message, f"✅ Group `{gid}` is already allowed.", parse_mode="Markdown")
            return
        groups.add(gid)
        save_groups(groups)
        try:
            name = bot.get_chat(gid).title
        except Exception:
            name = "Unknown"
        bot.reply_to(
            message,
            f"✅ *Group Allowed!*\n\n"
            f"• ID: `{gid}`\n"
            f"• Name: `{name}`\n"
            f"• Total Groups: `{len(groups)}`",
            parse_mode="Markdown",
        )
        logger.info(f"GROUP ALLOWED | {gid} | {name}")
    except ValueError:
        bot.reply_to(message, "❌ Invalid group ID. Must be a negative integer.")
    except Exception as e:
        logger.error(f"cmd_allow: {e}")
        bot.reply_to(message, f"❌ Error: {e}")

# ══════════════════════════════════════════════
#  OWNER — /broadcast
# ══════════════════════════════════════════════
@bot.message_handler(commands=["broadcast"])
def cmd_broadcast(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /broadcast | {message.from_user.id}")
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        bot.reply_to(message, "Usage: `/broadcast <message>`", parse_mode="Markdown")
        return
    text = parts[1]
    db   = load_users()
    ok = fail = 0
    status = bot.reply_to(
        message,
        f"📢 *Broadcasting...*\n_Sending to {len(db)} users._",
        parse_mode="Markdown",
    )
    for uid_str in db:
        try:
            bot.send_message(
                int(uid_str),
                f"📢 *Announcement — {BOT_NAME}*\n\n{text}",
                parse_mode="Markdown",
            )
            ok += 1
        except Exception:
            fail += 1
        time.sleep(0.05)
    bot.edit_message_text(
        f"✅ *Broadcast Complete!*\n\n"
        f"• ✅ Delivered: `{ok}`\n"
        f"• ❌ Failed: `{fail}`\n"
        f"• 📊 Total: `{len(db)}`",
        chat_id=message.chat.id,
        message_id=status.message_id,
        parse_mode="Markdown",
    )
    logger.info(f"BROADCAST | ok={ok} fail={fail} total={len(db)}")

# ══════════════════════════════════════════════
#  OWNER — /users
# ══════════════════════════════════════════════
@bot.message_handler(commands=["users"])
def cmd_users(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /users | {message.from_user.id}")
    db = load_users()
    if not db:
        bot.reply_to(message, "ℹ️ No users registered yet.")
        return
    lines = [f"📊 *Users — {len(db)} total*\n"]
    for uid, u in db.items():
        name  = f"{u.get('first_name','') or ''} {u.get('last_name','') or ''}".strip() or "N/A"
        uname = f"@{u.get('username')}" if u.get("username") else "N/A"
        lines.append(
            f"• `{uid}` | {name} | {uname} | {u.get('joined_date','')[:10]}"
        )
    body = "\n".join(lines)
    if len(body) > 4000:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt",
                                         delete=False, encoding="utf-8") as f:
            f.write(body)
            tmp = f.name
        with open(tmp, "rb") as f:
            bot.send_document(
                message.chat.id, f,
                caption=f"📊 *Users:* `{len(db)} total`",
                parse_mode="Markdown",
            )
        os.unlink(tmp)
    else:
        bot.reply_to(message, body, parse_mode="Markdown")

# ══════════════════════════════════════════════
#  OWNER — /stats
# ══════════════════════════════════════════════
@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /stats | {message.from_user.id}")
    db     = load_users()
    groups = load_groups()
    up     = int(time.time() - bot_start_time)
    h, r   = divmod(up, 3600)
    m, s   = divmod(r, 60)
    py     = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    bot.reply_to(
        message,
        f"{DIV}\n📊 *Bot Statistics*\n{DIV}\n\n"
        f"⏱️ Uptime: `{h}h {m}m {s}s`\n"
        f"🕐 Started: `{datetime.fromtimestamp(bot_start_time).strftime('%d %b %Y %I:%M %p')}`\n\n"
        f"👥 Total Users: `{len(db)}`\n"
        f"🏘️ Active Groups: `{len(groups)}`\n"
        f"💾 DB Size: `{len(json.dumps(db))} bytes`\n"
        f"⚡ Cache Entries: `{len(_api_cache)}`\n"
        f"🐍 Python: `v{py}`\n"
        f"🔖 Version: `v{VERSION}`",
        parse_mode="Markdown",
    )

# ══════════════════════════════════════════════
#  OWNER — /backup
# ══════════════════════════════════════════════
@bot.message_handler(commands=["backup"])
def cmd_backup(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /backup | {message.from_user.id}")
    try:
        data = {
            "timestamp":      datetime.now().isoformat(),
            "allowed_groups": list(load_groups()),
            "users_db":       load_users(),
            "bot_stats": {
                "start_time": bot_start_time,
                "uptime":     time.time() - bot_start_time,
                "version":    VERSION,
            },
        }
        fname = f"bot_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(fname, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        with open(fname, "rb") as f:
            bot.send_document(
                message.chat.id, f,
                caption="✅ *Backup created!*\nUse `/load` to restore.",
                parse_mode="Markdown",
            )
        os.remove(fname)
        logger.info("BACKUP CREATED")
    except Exception as e:
        logger.error(f"cmd_backup: {e}")
        bot.reply_to(message, f"❌ Error creating backup: {e}")

# ══════════════════════════════════════════════
#  OWNER — /load
# ══════════════════════════════════════════════
@bot.message_handler(commands=["load"])
def cmd_load(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "❌ Owner only.")
        return
    logger.info(f"OWNER | /load | {message.from_user.id}")
    bot.reply_to(message, "📥 Send the backup `.json` file now.", parse_mode="Markdown")
    action_sessions[message.from_user.id] = "awaiting_backup_file"

@bot.message_handler(
    content_types=["document"],
    func=lambda m: action_sessions.get(m.from_user.id) == "awaiting_backup_file",
)
def handle_backup_upload(message):
    uid = message.from_user.id
    action_sessions.pop(uid, None)
    if not message.document.file_name.endswith(".json"):
        bot.reply_to(message, "❌ Please send a `.json` backup file.", parse_mode="Markdown")
        return
    tmp = "_tmp_backup.json"
    try:
        info = bot.get_file(message.document.file_id)
        raw  = bot.download_file(info.file_path)
        with open(tmp, "wb") as f:
            f.write(raw)
        with open(tmp, "r", encoding="utf-8") as f:
            backup = json.load(f)
        if "allowed_groups" in backup:
            save_json(ALLOWED_GROUPS_FILE, backup["allowed_groups"])
        if "users_db" in backup:
            save_json(USERS_DB_FILE, backup["users_db"])
        os.remove(tmp)
        bot.reply_to(
            message,
            f"✅ *Backup Loaded!*\n\n"
            f"• Groups: `{len(load_groups())}`\n"
            f"• Users: `{len(load_users())}`\n"
            f"• Timestamp: `{backup.get('timestamp', 'Unknown')}`",
            parse_mode="Markdown",
        )
        logger.info("BACKUP LOADED")
    except Exception as e:
        logger.error(f"handle_backup_upload: {e}")
        bot.reply_to(message, f"❌ Error loading backup: `{e}`", parse_mode="Markdown")
        if os.path.exists(tmp):
            os.remove(tmp)

# ══════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════
def main():
    logger.info("=" * 52)
    logger.info(f"  {BOT_NAME} v{VERSION}")
    logger.info(f"  Owner ID : {OWNER_ID}")
    logger.info(f"  Channel  : {CHANNEL2_LINK}")
    logger.info("=" * 52)
    logger.info("BOT STARTED — polling active. Press Ctrl+C to stop.")
    bot.infinity_polling(
        timeout=30,
        long_polling_timeout=20,
        allowed_updates=["message", "callback_query"],
    )

if __name__ == "__main__":
    main()
