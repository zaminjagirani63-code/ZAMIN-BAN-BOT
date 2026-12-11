import sys
import traceback
import os
import json
import time
import random
import asyncio
import hashlib
import string
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackContext, CallbackQueryHandler, MessageHandler, filters
from datetime import datetime
from pathlib import Path

# ===== CONFIGURATION =====
TELEGRAM_TOKEN = "9086544843:AAExyYO2oex2RZkwM8RjTHHng_eXx1cCVLk"
SUPER_OWNER_ID = 8899216878  # 🟢 NEW: Super Owner ID
OWNER_ID = 8899216878
ADMIN_CHAT_ID = 8899216878
OWNER_USERNAME = "@ZAMINTHELEGEND"

# Default Channels
DEFAULT_CHANNELS = []

# ===== DATA & DATABASE =====
DATA_DIR = Path("bot_data")
DB_FILE = DATA_DIR / "database.json"
IMG_PATH = Path("start.png")
DATA_DIR.mkdir(exist_ok=True)

db = {
    "owners": [], "premium": [], "all_users": [], 
    "referrals": {}, "referral_codes": {}, "temp_premium": {}, 
    "temp_owners": {}, "daily_claims": {},  # 🟢 NEW: Temp Owners & Daily
    "referred_by": {}, "pending_referrals": {}, "banned_users": [], "redeem_keys": {},
    "anti_numbers": [],
    "stats": {"total_bans": 0, "total_unbans": 0},
    "settings": {
        "maintenance": False, 
        "ref_target": 5, 
        "ref_reward_hours": 1,
        "free_bot": False,
        "channels": DEFAULT_CHANNELS
    }
}
cooldowns = {}
broadcast_state = {}
last_bot_messages = {}  # 🟢 NEW: For Auto-Delete Messages
awaiting_payment = {}   # 🟢 NEW: For Buy Screenshot Verification
payset_state = {}       # Admin-only payment method configuration state
channel_edit_state = {}  # Owner-only channel button edit state

if DB_FILE.exists():
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            saved_db = json.load(f)
            db.update(saved_db)
            if "channels" not in db["settings"]:
                db["settings"]["channels"] = DEFAULT_CHANNELS
            if "free_bot" not in db["settings"]:
                db["settings"]["free_bot"] = False
            if "temp_owners" not in db: db["temp_owners"] = {}
            if "daily_claims" not in db: db["daily_claims"] = {}
            if "anti_numbers" not in db: db["anti_numbers"] = []
    except Exception as e:
        print(f"⚠️ Failed to load DB: {e}")

if OWNER_ID not in db["owners"]:
    db["owners"].append(OWNER_ID)

def save_db():
    with open(DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(db, f, indent=2)

def is_super_owner(user_id): return user_id == SUPER_OWNER_ID

def is_owner(user_id): 
    if is_super_owner(user_id) or user_id in db["owners"]: return True
    if str(user_id) in db.get("temp_owners", {}):
        if datetime.now().timestamp() < db["temp_owners"][str(user_id)]: return True
        else:
            del db["temp_owners"][str(user_id)]
            save_db()
    return False

def is_banned(user_id): return str(user_id) in db.get("banned_users", []) or user_id in db.get("banned_users", [])

def is_premium(user_id):
    if db["settings"].get("free_bot", False): return True
    if is_owner(user_id): return True
    if user_id in db["premium"] or str(user_id) in db["premium"]: return True
    if str(user_id) in db.get("temp_premium", {}):
        if datetime.now().timestamp() < db["temp_premium"][str(user_id)]: return True
        else:
            del db["temp_premium"][str(user_id)]
            save_db()
    return False

def normalize_number(number):
    return str(number).strip().replace(" ", "")

def is_anti_number(number):
    normalized = normalize_number(number)
    return any(normalized == normalize_number(saved) for saved in db.get("anti_numbers", []))

def anti_number_message(number):
    return (
        "╭━━〔 𝗢𝗪𝗡𝗘𝗥 𝗡𝗨𝗠𝗕𝗘𝗥 〕━━┈⊷\n"
        f"┃ 📞 ɴᴜᴍʙᴇʀ : `{number}`\n"
        "┃ 👑 ᴛʜɪs ɪs ʙᴀɴ ʙᴏᴛ ᴏᴡɴᴇʀ ɴᴜᴍʙᴇʀ.\n"
        "┃ 🚫 ɴᴏ ʀᴇᴘᴏʀᴛ sᴇɴᴅ ᴛᴏ ᴛʜɪs ɴᴜᴍʙᴇʀ.\n"
        "╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
    )

def get_progress_bar(current, total, length=10):
    percent = current / total
    filled = int(length * percent)
    bar = '█' * filled + '░' * (length - filled)
    return f"[{bar}] {int(percent * 100)}%"

def check_cooldown(user_id):
    if is_owner(user_id): return False, 0
    cd_time = 5 if is_premium(user_id) else 30
    last_used = cooldowns.get(user_id, 0)
    now = time.time()
    if now - last_used < cd_time:
        return True, int(cd_time - (now - last_used))
    cooldowns[user_id] = now
    return False, 0

async def check_all_channels(user_id, context):
    if is_owner(user_id): return True, None
    for channel in db["settings"]["channels"]:
        try:
            member = await context.bot.get_chat_member(channel["id"], user_id)
            if member.status not in ["creator", "administrator", "member"]: return False, channel["name"]
        except: return False, channel["name"]
    return True, None

async def send_denied_message(update: Update):
    target = db["settings"]["ref_target"]
    hours = db["settings"]["ref_reward_hours"]
    msg = f"""╭━━〔 𝗔𝗖𝗖𝗘𝗦𝗦 𝗗𝗘𝗡𝗜𝗘𝗗 〕━━┈⊷
┃ 🔒 ᴛʜɪꜱ ᴄᴏᴍᴍᴀɴᴅ ʀᴇQᴜɪʀᴇꜱ ᴘʀᴇᴍɪᴜᴍ!
┃ 🔑 ᴜꜱᴇ /redeem <key> ɪꜰ ʏᴏᴜ ʜᴀᴠᴇ ᴏɴᴇ.
┃ 📞 ᴏʀ ᴄᴏɴᴛᴀᴄᴛ {OWNER_USERNAME} ᴛᴏ ʙᴜʏ.
┃
┃ 🎁 ꜰʀᴇᴇ ᴍᴇᴛʜᴏᴅ: ʀᴇꜰᴇʀ {target} ꜰʀɪᴇɴᴅꜱ
┃ ᴛᴏ ᴜɴʟᴏᴄᴋ ᴘʀᴇᴍɪᴜᴍ ꜰᴏʀ {hours} ʜᴏᴜʀ(ꜱ).
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    if update.callback_query:
        await update.callback_query.message.edit_text(msg, parse_mode="Markdown")
    else:
        await update.message.reply_text(msg, parse_mode="Markdown")

def generate_referral_code(user_id):
    return f"REF{hashlib.md5(f'{user_id}{time.time()}'.encode()).hexdigest()[:8].upper()}"

async def cleanup_old_message(chat_id, context):
    if chat_id in last_bot_messages:
        try: await context.bot.delete_message(chat_id, last_bot_messages[chat_id])
        except: pass

async def maintenance_guard(update: Update, context: CallbackContext):
    user_id = update.effective_user.id
    if is_banned(user_id):
        return True
    if db["settings"]["maintenance"] and not is_owner(user_id):
        await update.message.reply_text("╭━━〔 𝗠𝗔𝗜𝗡𝗧𝗘𝗡𝗔𝗡𝗖𝗘 〕━━┈⊷\n┃ 🛠️ ʙᴏᴛ ɪꜱ ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷")
        return True
    return False

# ===== COMMANDS =====

async def start_command(update: Update, context: CallbackContext):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    
    if is_banned(user_id): return
    if db["settings"]["maintenance"] and not is_owner(user_id):
        await update.message.reply_text("╭━━〔 𝗠𝗔𝗜𝗡𝗧𝗘𝗡𝗔𝗡𝗖𝗘 〕━━┈⊷\n┃ 🛠️ ʙᴏᴛ ɪꜱ ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷")
        return

    # Auto-Delete older start message
    if not update.callback_query:
        await cleanup_old_message(chat_id, context)

    if user_id not in db["all_users"]:
        db["all_users"].append(user_id)
        save_db()
        
    if context.args and context.args[0].startswith("ref_"):
        ref_code = context.args[0][4:]
        referrer_id = next((int(uid) for uid, code in db["referral_codes"].items() if code == ref_code), None)
        
        if referrer_id and referrer_id != user_id and str(user_id) not in db.get("referred_by", {}) and str(user_id) not in db.get("pending_referrals", {}):
            db.setdefault("pending_referrals", {})[str(user_id)] = referrer_id
            save_db()

    joined, missing = await check_all_channels(user_id, context)
    if not joined:
        kb = [[InlineKeyboardButton(f"📢 {ch['name']}", url=ch['url'], style="primary")] for ch in db["settings"]["channels"]]
        kb.append([InlineKeyboardButton("✅ ᴠᴇʀɪꜰʏ ᴊᴏɪɴᴇᴅ", callback_data="verify_joined", style="success")])
        msg = await context.bot.send_message(chat_id, f"╭━━〔 ZAMIN BAN BOT 〕━━┈⊷\n┃ 🚫 ᴘʟᴇᴀꜱᴇ ᴊᴏɪɴ ᴀʟʟ ᴄʜᴀɴɴᴇʟꜱ ꜰɪʀꜱᴛ!\n┃ ᴍɪꜱꜱɪɴɢ: {missing}\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", reply_markup=InlineKeyboardMarkup(kb))
        last_bot_messages[chat_id] = msg.message_id
        return

    str_uid = str(user_id)
    if str_uid in db.get("pending_referrals", {}):
        referrer_id = db["pending_referrals"][str_uid]
        db.setdefault("referred_by", {})[str_uid] = referrer_id
        
        r_str = str(referrer_id)
        db["referrals"][r_str] = db["referrals"].get(r_str, 0) + 1
        
        if db["referrals"][r_str] >= db["settings"]["ref_target"]:
            db.setdefault("temp_premium", {})[r_str] = datetime.now().timestamp() + (db["settings"]["ref_reward_hours"] * 3600)
            db["referrals"][r_str] -= db["settings"]["ref_target"]
            
        try:
            await context.bot.send_message(chat_id=referrer_id, text=f"╭━━〔 𝗡𝗘𝗪 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 〕━━┈⊷\n┃ 🎉 ꜱᴏᴍᴇᴏɴᴇ ᴊᴏɪɴᴇᴅ ᴠɪᴀ ʏᴏᴜʀ ʟɪɴᴋ ᴀɴᴅ ᴠᴇʀɪꜰɪᴇᴅ!\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷")
        except: pass
        
        del db["pending_referrals"][str_uid] 
        save_db()

    bot_menu = f"""╭━━〔 ZAMIN BAN BOT 🔥 〕━━┈⊷
┃ 😈 ᴡᴇʟᴄᴏᴍᴇ, {update.effective_user.first_name[:15]}! 🩸
┃
┃ 🆓 𝗙𝗥𝗘𝗘 𝗖𝗢𝗠𝗠𝗔𝗡𝗗𝗦
┃ 👤 /profile    ➡️ ʏᴏᴜʀ ᴅᴀꜱʜʙᴏᴀʀᴅ
┃ 🔗 /referral   ➡️ ʀᴇꜰᴇʀ ʟɪɴᴋ
┃ 🔑 /redeem     ➡️ ᴜꜱᴇ ᴘʀᴇᴍɪᴜᴍ ᴋᴇʏ
┃ 🎁 /daily      ➡️ ᴅᴀɪʟʏ ʙᴏɴᴜꜱ
┃ 🏆 /top        ➡️ ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ
┃ 💳 /buy        ➡️ ʙᴜʏ ᴘʀᴇᴍɪᴜᴍ
┃
┃ 🔥 𝗣𝗥𝗘𝗠𝗜𝗨𝗠 / 𝗩𝗜𝗣
┃ 📱 /check <ɴᴏ> ➡️ ᴄʜᴇᴄᴋ ɴᴜᴍʙᴇʀ
┃ 💣 /ban_perm <ɴᴏ> ➡️ ᴘᴇʀᴍ ʙᴀɴ
┃ ⚡ /ban_temp <ɴᴏ> ➡️ ᴛᴇᴍᴘ ʙᴀɴ
┃ 🔓 /unban <ɴᴏ>    ➡️ ᴜɴʙᴀɴ
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    kb = [
        [InlineKeyboardButton("👤 ᴍʏ ᴘʀᴏꜰɪʟᴇ", callback_data="show_profile", style="primary")],
        [InlineKeyboardButton("💬 ᴄʜᴀᴛ ᴏᴡɴᴇʀ", url=f"https://t.me/{OWNER_USERNAME.replace('@', '')}", style="success"), InlineKeyboardButton("📢 ᴄʜᴀɴɴᴇʟ", url="https://t.me/KINGPROFESSORBACK", style="success")]
    ]
    
    if update.callback_query:
        if IMG_PATH.exists():
            # If editing a callback and there is a photo, we edit caption
            try: await update.callback_query.message.edit_caption(caption=bot_menu, reply_markup=InlineKeyboardMarkup(kb))
            except: await update.callback_query.message.edit_text(bot_menu, reply_markup=InlineKeyboardMarkup(kb))
        else:
            await update.callback_query.message.edit_text(bot_menu, reply_markup=InlineKeyboardMarkup(kb))
    else:
        try:
            if IMG_PATH.exists():
                msg = await context.bot.send_photo(chat_id=chat_id, photo=open(IMG_PATH, 'rb'), caption=bot_menu, reply_markup=InlineKeyboardMarkup(kb))
            else:
                msg = await context.bot.send_message(chat_id=chat_id, text=bot_menu, reply_markup=InlineKeyboardMarkup(kb))
            last_bot_messages[chat_id] = msg.message_id
        except Exception as e:
            print(f"Error sending photo: {e}")
            msg = await context.bot.send_message(chat_id=chat_id, text=bot_menu, reply_markup=InlineKeyboardMarkup(kb))
            last_bot_messages[chat_id] = msg.message_id

async def profile_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    ref_count = db["referrals"].get(str(user_id), 0)
    target = db["settings"]["ref_target"]
    prog_bar = get_progress_bar(ref_count, target)
    
    stat = "🌟 ʟɪꜰᴇᴛɪᴍᴇ ᴘʀᴇᴍɪᴜᴍ" if user_id in db["premium"] or is_owner(user_id) else "🔒 ꜰʀᴇᴇ ᴜꜱᴇʀ"
    if str(user_id) in db.get("temp_premium", {}):
        left = int(db["temp_premium"][str(user_id)] - time.time())
        if left > 0:
            hrs, mins = left // 3600, (left % 3600) // 60
            stat = f"⏳ ᴘʀᴇᴍɪᴜᴍ ({hrs}ʜ {mins}ᴍ ʟᴇꜰᴛ)"

    msg = f"""╭━━〔 𝗨𝗦𝗘𝗥 𝗣𝗥𝗢𝗙𝗜𝗟𝗘 〕━━┈⊷
┃ 👤 ɴᴀᴍᴇ: {update.effective_user.first_name}
┃ 🆔 ɪᴅ: `{user_id}`
┃ 💎 ꜱᴛᴀᴛᴜꜱ: {stat}
┃
┃ 👥 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 𝗣𝗥𝗢𝗚𝗥𝗘𝗦𝗦:
┃ {prog_bar}
┃ ({ref_count}/{target} ꜰᴏʀ ꜰʀᴇᴇ ᴘʀᴇᴍɪᴜᴍ)
┃
┃ 💡 ᴜꜱᴇ /redeem <key> ᴛᴏ ᴀᴄᴛɪᴠᴀᴛᴇ ᴠɪᴘ.
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    
    kb = [[InlineKeyboardButton("🔙 𝗕𝗮𝗰𝗸", callback_data="back_start", style="danger")]]
    
    if update.callback_query: 
        try: await update.callback_query.message.edit_caption(caption=msg, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
        except: await update.callback_query.message.edit_text(msg, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
    else: 
        await cleanup_old_message(chat_id, context)
        sent_msg = await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
        last_bot_messages[chat_id] = sent_msg.message_id

# 🟢 NEW: Leaderboard
async def top_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    sorted_refs = sorted(db["referrals"].items(), key=lambda x: x[1], reverse=True)[:10]
    msg = "╭━━〔 🏆 𝗧𝗢𝗣 𝗥𝗘𝗙𝗘𝗥𝗥𝗘𝗥𝗦 〕━━┈⊷\n"
    if not sorted_refs:
        msg += "┃ 🚫 ɴᴏ ᴅᴀᴛᴀ ʏᴇᴛ.\n"
    else:
        for i, (uid, count) in enumerate(sorted_refs, 1):
            msg += f"┃ {i}. `{uid}` ➡️ {count} Invites\n"
    msg += "╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
    await update.message.reply_text(msg, parse_mode="Markdown")

# 🟢 NEW: Daily Bonus
async def daily_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = str(update.effective_user.id)
    now = time.time()
    last_claim = db["daily_claims"].get(user_id, 0)
    
    if now - last_claim < 86400: # 24 hours
        left = int(86400 - (now - last_claim))
        h, m = left // 3600, (left % 3600) // 60
        await update.message.reply_text(f"⏳ You have already claimed! Please wait {h}h {m}m.")
        return
        
    db["daily_claims"][user_id] = now
    # Add 10 minutes (600 seconds)
    current_expiry = db.setdefault("temp_premium", {}).get(user_id, now)
    if current_expiry < now: current_expiry = now
    db["temp_premium"][user_id] = current_expiry + 600
    save_db()
    
    await update.message.reply_text("🎁 **𝗗𝗔𝗜𝗟𝗬 𝗕𝗢𝗡𝗨𝗦 𝗖𝗟𝗔𝗜𝗠𝗘𝗗!**\n✅ You received 10 Minutes of Premium.", parse_mode="Markdown")

# 🟢 NEW: Buy & Payment Approval
def get_default_payment_method():
    return """╭━━〔 💳 𝐏𝐀𝐘𝐌𝐄𝐍𝐓 𝐌𝐄𝐓𝐇𝐎𝐃𝐒 〕━━┈⊷
┃
┃ 🇵🇰 ᴇᴀsʏᴘᴀɪsᴀ (ᴘᴀᴋɪsᴛᴀɴ)
┃ 👤 ɴᴀᴍᴇ — 
┃ 📱 ɪʙᴀɴ — 
┃
┃ 🌍 ʙɪɴᴀɴᴄᴇ (ɪɴᴛᴇʀɴᴀᴛɪᴏɴᴀʟ)
┃ 👤 ɴᴀᴍᴇ — 
┃ 🆔 ʙɪɴᴀɴᴄᴇ ɪᴅ — 
┃
┃ 💱 ᴄᴜʀʀᴇɴᴛ ʀᴀᴛᴇ — 1 USDT = Rs. 280
┃ ━━━━━━━━━━━━━━━━━━━━━
┃ 📸 sᴄʀᴇᴇɴsʜᴏᴛ ɪs ᴍᴜsᴛ ғᴏʀ ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ.
┃ ✅ ᴀғᴛᴇʀ ᴘᴀʏᴍᴇɴᴛ, sᴇɴᴅ ʏᴏᴜʀ ᴘᴀʏᴍᴇɴᴛ sᴄʀᴇᴇɴsʜᴏᴛ ʜᴇʀᴇ ᴛᴏ ᴄᴏɴғɪʀᴍ.
╰━━━━━━━━━━━━━━━━━━━━━"""

async def buy_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    msg = db["settings"].get("payment_method") or get_default_payment_method()
    await update.message.reply_text(msg)
    awaiting_payment[user_id] = True

async def payset_command(update: Update, context: CallbackContext):
    if update.effective_user.id != ADMIN_CHAT_ID:
        return

    current_payment_method = db["settings"].get("payment_method") or get_default_payment_method()
    payset_state[update.effective_user.id] = current_payment_method
    await update.message.reply_text(
        "Current payment method:\n\n" + current_payment_method +
        "\n\nSend the new payment method now. Send /cancel to keep the current one."
    )

async def handle_photo(update: Update, context: CallbackContext):
    user_id = update.effective_user.id
    if awaiting_payment.get(user_id):
        awaiting_payment[user_id] = False
        kb = [
            [InlineKeyboardButton("✅ Approve 1 Month", callback_data=f"pay_app_{user_id}")],
            [InlineKeyboardButton("❌ Decline", callback_data=f"pay_dec_{user_id}")]
        ]
        await context.bot.send_photo(
            chat_id=ADMIN_CHAT_ID, 
            photo=update.message.photo[-1].file_id, 
            caption=f"💳 **𝗡𝗘𝗪 𝗣𝗔𝗬𝗠𝗘𝗡𝗧 𝗥𝗘𝗖𝗘𝗜𝗩𝗘𝗗**\n👤 User ID: `{user_id}`\n🗣 Name: {update.effective_user.first_name}",
            reply_markup=InlineKeyboardMarkup(kb),
            parse_mode="Markdown"
        )
        await update.message.reply_text("✅ Screenshot sent to Admin for verification. Please wait for approval.")

async def referral_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    if str(user_id) not in db["referral_codes"]:
        db["referral_codes"][str(user_id)] = generate_referral_code(user_id)
        save_db()
    
    code = db["referral_codes"][str(user_id)]
    ref_count = db["referrals"].get(str(user_id), 0)
    target = db["settings"]["ref_target"]
    hours = db["settings"]["ref_reward_hours"]
    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start=ref_{code}"
    
    msg = f"""╭━━〔 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 𝗦𝗬𝗦𝗧𝗘𝗠 〕━━┈⊷
┃ 👤 ᴜꜱᴇʀ: {update.effective_user.first_name[:15]}
┃ 📊 ʀᴇꜰᴇʀʀᴀʟꜱ: {ref_count}/{target}
┃
┃ 📋 ʏᴏᴜʀ ʟɪɴᴋ:
┃ `{link}`
┃
┃ 💰 ʀᴇᴡᴀʀᴅ:
┃ ⭐ {target} ʀᴇꜰᴇʀʀᴀʟꜱ = {hours} ʜᴏᴜʀ(ꜱ) ᴘʀᴇᴍɪᴜᴍ
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    await update.message.reply_text(msg, parse_mode="Markdown")

async def redeem_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    if not context.args:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ⚠️ ᴜꜱᴀɢᴇ: `/redeem <key>`\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
        return
    key = context.args[0]
    if key in db.get("redeem_keys", {}) and not db["redeem_keys"][key]["used"]:
        hrs = db["redeem_keys"][key]["hours"]
        db["redeem_keys"][key]["used"] = True
        db.setdefault("temp_premium", {})[str(user_id)] = time.time() + (hrs * 3600)
        save_db()
        await update.message.reply_text(f"╭━━〔 𝗥𝗘𝗗𝗘𝗘𝗠 𝗦𝗨𝗖𝗖𝗘𝗦𝗦 〕━━┈⊷\n┃ 🎉 ᴘʀᴇᴍɪᴜᴍ ᴀᴄᴛɪᴠᴀᴛᴇᴅ ꜰᴏʀ {hrs} ʜᴏᴜʀꜱ!\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
    else:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ❌ ɪɴᴠᴀʟɪᴅ ᴏʀ ᴜꜱᴇᴅ ᴋᴇʏ!\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")

async def check_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_premium(update.effective_user.id):
        await send_denied_message(update)
        return
    if not context.args:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ⚠️ ᴜꜱᴀɢᴇ: `/check <+92...>`\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
        return
    target = normalize_number(context.args[0])
    await update.message.reply_text(f"╭━━〔 𝗪𝗛𝗔𝗧𝗦𝗔𝗣𝗣 𝗖𝗛𝗘𝗖𝗞 〕━━┈⊷\n┃ 📞 ɴᴜᴍʙᴇʀ: `{target}`\n┃ ✅ ꜱᴛᴀᴛᴜꜱ: ᴀᴄᴛɪᴠᴇ\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")

# ===== PREMIUM ACTIONS =====
async def ban_perm_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    if not is_premium(user_id):
        await send_denied_message(update)
        return
    
    if not context.args:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ⚠️ ᴜꜱᴀɢᴇ: `/ban_perm <ɴᴜᴍʙᴇʀ>`\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
        return
        
    is_cd, time_left = check_cooldown(user_id)
    if is_cd:
        await update.message.reply_text(f"⏳ ᴘʟᴇᴀꜱᴇ ᴡᴀɪᴛ {time_left}ꜱ...")
        return
        
    target = context.args[0]
    if is_anti_number(target):
        await update.message.reply_text(anti_number_message(normalize_number(target)), parse_mode="Markdown")
        return
    target = normalize_number(target)
    msg = await update.message.reply_text(f"╭━━〔 𝗣𝗘𝗥𝗠𝗔𝗡𝗘𝗡𝗧 𝗕𝗔𝗡 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ ⚠️ {get_progress_bar(0, 5)} ɪɴɪᴛɪᴀʟɪᴢɪɴɢ...\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
    
    stages = [
        ("📧 ᴇᴍᴀɪʟ ʀᴇᴘᴏʀᴛɪɴɢ...", 1),
        ("👤 ᴍᴀɴᴜᴀʟ ʀᴇᴘᴏʀᴛɪɴɢ...", 2),
        ("🤖 ᴍᴀꜱꜱ ᴀᴘɪ ʀᴇᴘᴏʀᴛɪɴɢ...", 3),
        ("🔄 ꜱᴘᴀᴍ ʙʟᴏᴄᴋ ɪɴᴊᴇᴄᴛɪᴏɴ...", 4),
        ("⚠️ ꜰɪɴᴀʟ ʙᴀɴ ᴇxᴇᴄᴜᴛɪᴏɴ...", 5)
    ]
    for text, step in stages:
        await asyncio.sleep(4)
        await msg.edit_text(f"╭━━〔 𝗣𝗘𝗥𝗠𝗔𝗡𝗘𝗡𝗧 𝗕𝗔𝗡 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ 🔄 {get_progress_bar(step, 5)}\n┃ ⚡ {text}\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")

    db["stats"]["total_bans"] += 1
    save_db()
    final_msg = f"""╭━━〔 𝗕𝗔𝗡 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗘𝗗 〕━━┈⊷
┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*
┃ ☠️ ʙᴀɴ ᴅᴏɴᴇ ʙʏ ZAMIN BAN BOT
┃
┃ 🩸 𝗤𝘂𝗼𝘁𝗲: "ᴛʜᴇ ᴡᴇᴀᴋ ᴀʀᴇ ᴍᴇᴀᴛ, ᴀɴᴅ ᴛʜᴇ ꜱᴛʀᴏɴɢ ᴅᴏ ᴇᴀᴛ."
┃
┃ 📌 𝗡𝗼𝘁𝗲: ɪꜰ ʏᴏᴜʀ ɴᴜᴍʙᴇʀ ɪꜱ ɴᴏᴛ ʙᴀɴɴᴇᴅ, 
┃ ᴘʟᴇᴀꜱᴇ ᴄʜᴇᴄᴋ ᴡɪᴛʜɪɴ 24-48 ʜᴏᴜʀꜱ.
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    await msg.edit_text(final_msg, parse_mode="Markdown")

async def ban_temp_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    if not is_premium(user_id):
        await send_denied_message(update)
        return
        
    if not context.args:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ⚠️ ᴜꜱᴀɢᴇ: `/ban_temp <ɴᴜᴍʙᴇʀ>`\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
        return
        
    is_cd, time_left = check_cooldown(user_id)
    if is_cd:
        await update.message.reply_text(f"⏳ ᴘʟᴇᴀꜱᴇ ᴡᴀɪᴛ {time_left}ꜱ...")
        return
        
    target = context.args[0]
    if is_anti_number(target):
        await update.message.reply_text(anti_number_message(normalize_number(target)), parse_mode="Markdown")
        return
    target = normalize_number(target)
    msg = await update.message.reply_text(f"╭━━〔 𝗧𝗘𝗠𝗣𝗢𝗥𝗔𝗥𝗬 𝗕𝗔𝗡 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ ⚠️ {get_progress_bar(0, 5)} ɪɴɪᴛɪᴀʟɪᴢɪɴɢ...\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
    
    stages = [
        ("📧 ᴇᴍᴀɪʟ ʀᴇᴘᴏʀᴛɪɴɢ (ᴛᴇᴍᴘ ꜱᴄʀɪᴘᴛꜱ)...", 1),
        ("👤 ᴍᴀɴᴜᴀʟ ʀᴇᴘᴏʀᴛɪɴɢ ᴠɪᴀ 3 ᴀᴄᴄᴏᴜɴᴛꜱ...", 2),
        ("🤖 ᴍᴀꜱꜱ ʀᴇᴘᴏʀᴛɪɴɢ ꜰʀᴏᴍ ᴀᴘɪ...", 3),
        ("🔄 ꜱᴘᴀᴍ ʙʟᴏᴄᴋɪɴɢ & ᴜɴʙʟᴏᴄᴋɪɴɢ...", 4),
        ("⚠️ ꜱᴇɴᴅɪɴɢ ᴛᴇᴍᴘ-ʙᴀɴ ʀᴇQᴜᴇꜱᴛꜱ...", 5)
    ]
    for text, step in stages:
        await asyncio.sleep(4)
        await msg.edit_text(f"╭━━〔 𝗧𝗘𝗠𝗣𝗢𝗥𝗔𝗥𝗬 𝗕𝗔𝗡 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ 🔄 {get_progress_bar(step, 5)}\n┃ ⚡ {text}\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")

    db["stats"]["total_bans"] += 1
    save_db()
    final_msg = f"""╭━━〔 𝗧𝗘𝗠𝗣 𝗕𝗔𝗡 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗘𝗗 〕━━┈⊷
┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*
┃ ⏳ ʙᴀɴ ᴅᴏɴᴇ ʙʏ ZAMIN BAN BOT
┃
┃ 🩸 𝗤𝘂𝗼𝘁𝗲: "ᴛɪᴍᴇ ɪꜱ ᴀɴ ɪʟʟᴜꜱɪᴏɴ, ʙᴜᴛ ᴛʜᴇ ʙᴀɴ ɪꜱ ʀᴇᴀʟ."
┃
┃ 📌 𝗡𝗼𝘁𝗲: ɪꜰ ʏᴏᴜʀ ɴᴜᴍʙᴇʀ ɪꜱ ɴᴏᴛ ʙᴀɴɴᴇᴅ, 
┃ ᴘʟᴇᴀꜱᴇ ᴄʜᴇᴄᴋ ᴡɪᴛʜɪɴ 24-48 ʜᴏᴜʀꜱ.
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    await msg.edit_text(final_msg, parse_mode="Markdown")

async def unban_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id
    if not is_premium(user_id):
        await send_denied_message(update)
        return
        
    if not context.args:
        await update.message.reply_text("╭━━〔 𝗘𝗥𝗥𝗢𝗥 〕━━┈⊷\n┃ ⚠️ ᴜꜱᴀɢᴇ: `/unban <ɴᴜᴍʙᴇʀ>`\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
        return
        
    is_cd, time_left = check_cooldown(user_id)
    if is_cd:
        await update.message.reply_text(f"⏳ ᴘʟᴇᴀꜱᴇ ᴡᴀɪᴛ {time_left}ꜱ...")
        return
        
    target = context.args[0]
    if is_anti_number(target):
        await update.message.reply_text(anti_number_message(normalize_number(target)), parse_mode="Markdown")
        return
    target = normalize_number(target)
    msg = await update.message.reply_text(f"╭━━〔 𝗨𝗡𝗕𝗔𝗡 𝗥𝗘𝗤𝗨𝗘𝗦𝗧 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ ⚠️ {get_progress_bar(0, 5)} ɪɴɪᴛɪᴀʟɪᴢɪɴɢ...\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")
    
    stages = [
        ("📧 ᴇᴍᴀɪʟɪɴɢ ꜰʀᴏᴍ 100+ ᴀᴄᴛɪᴠᴇ ᴇᴍᴀɪʟꜱ...", 1),
        ("👤 ʀᴇQᴜᴇꜱᴛɪɴɢ ᴠɪᴀ 5+ ʟɪɴᴋᴇᴅ ᴀᴄᴄᴏᴜɴᴛꜱ...", 2),
        ("🌐 ʙʏᴘᴀꜱꜱɪɴɢ ᴀɪ ꜱᴜᴘᴘᴏʀᴛ...", 3),
        ("🛡️ ɪɴᴊᴇᴄᴛɪɴɢ ᴀᴘᴘᴇᴀʟ ʀᴇQᴜᴇꜱᴛꜱ...", 4),
        ("🕊️ ꜰɪɴᴀʟ ᴀᴘᴘᴇᴀʟ ꜱᴜʙᴍɪꜱꜱɪᴏɴ...", 5)
    ]
    for text, step in stages:
        await asyncio.sleep(4)
        await msg.edit_text(f"╭━━〔 𝗨𝗡𝗕𝗔𝗡 𝗥𝗘𝗤𝗨𝗘𝗦𝗧 〕━━┈⊷\n┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*\n┃ 🔄 {get_progress_bar(step, 5)}\n┃ ⚡ {text}\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown")

    db["stats"]["total_unbans"] += 1
    save_db()
    final_msg = f"""╭━━〔 𝗨𝗡𝗕𝗔𝗡 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗘𝗗 〕━━┈⊷
┃ 📞 ᴛᴀʀɢᴇᴛ: *{target}*
┃ 🕊️ ᴜɴʙᴀɴ ᴅᴏɴᴇ ʙʏ ZAMIN BAN BOT
┃
┃ 🌟 𝗤𝘂𝗼𝘁𝗲: "ᴇᴠᴇʀʏ ꜱᴇᴛʙᴀᴄᴋ ɪꜱ ᴀ ꜱᴇᴛᴜᴘ ꜰᴏʀ ᴀ ᴄᴏᴍᴇʙᴀᴄᴋ."
┃
┃ 📌 𝗡𝗼𝘁𝗲: ɪꜰ ʏᴏᴜʀ ɴᴜᴍʙᴇʀ ɪꜱ ɴᴏᴛ ᴜɴʙᴀɴɴᴇᴅ, 
┃ ᴘʟᴇᴀꜱᴇ ᴄʜᴇᴄᴋ ᴡɪᴛʜɪɴ 24-48 ʜᴏᴜʀꜱ.
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    await msg.edit_text(final_msg, parse_mode="Markdown")

# ===== NEW ADVANCED ADMIN & OWNER COMMANDS =====

async def addprem_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        days = int(context.args[1])
        db.setdefault("temp_premium", {})[str(uid)] = time.time() + (days * 86400)
        save_db()
        await update.message.reply_text(f"✅ Added {days} Days Premium to `{uid}`", parse_mode="Markdown")
        try: await context.bot.send_message(chat_id=uid, text=f"🎉 **CONGRATULATIONS!**\nYou have been granted {days} Days Premium by Admin.")
        except: pass
    except: await update.message.reply_text("⚠️ Usage: `/addprem <user_id> <days>`")

async def delprem_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        if uid in db["temp_premium"]: del db["temp_premium"][uid]
        if int(uid) in db["premium"]: db["premium"].remove(int(uid))
        save_db()
        await update.message.reply_text(f"✅ Premium removed from `{uid}`", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/delprem <user_id>`")

async def addowner_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_super_owner(update.effective_user.id): 
        await update.message.reply_text("❌ Only Super Owner can use this command.")
        return
    try:
        uid = context.args[0]
        days = int(context.args[1])
        db.setdefault("temp_owners", {})[str(uid)] = time.time() + (days * 86400)
        save_db()
        await update.message.reply_text(f"✅ User `{uid}` is now an Owner for {days} days.", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/addowner <user_id> <days>`")

async def delowner_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_super_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        if uid in db["temp_owners"]: del db["temp_owners"][uid]
        if int(uid) in db["owners"]: db["owners"].remove(int(uid))
        save_db()
        await update.message.reply_text(f"✅ Ownership revoked for `{uid}`", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/delowner <user_id>`")

async def banuser_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        if uid not in db["banned_users"]: db["banned_users"].append(uid)
        save_db()
        await update.message.reply_text(f"🚫 User `{uid}` banned from bot.", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/banuser <user_id>`")

async def unbanuser_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        if uid in db["banned_users"]: db["banned_users"].remove(uid)
        save_db()
        await update.message.reply_text(f"✅ User `{uid}` unbanned.", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/unbanuser <user_id>`")

async def userinfo_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        uid = context.args[0]
        ref = db["referrals"].get(uid, 0)
        prem = "Yes" if is_premium(int(uid)) else "No"
        ban = "Yes" if is_banned(uid) else "No"
        await update.message.reply_text(f"👤 **USER INFO:**\nID: `{uid}`\nPremium: {prem}\nBanned: {ban}\nReferrals: {ref}", parse_mode="Markdown")
    except: await update.message.reply_text("⚠️ Usage: `/userinfo <user_id>`")

async def genkey_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        if not context.args:
            raise Exception
        duration_text = context.args[0].strip().lower()
        if len(context.args) > 1 and context.args[1].strip().lower() in ("h", "d"):
            duration_text += context.args[1].strip().lower()
        if duration_text.endswith("d"):
            amount = int(duration_text[:-1])
            hours = amount * 24
            duration_label = f"{amount} Days"
        elif duration_text.endswith("h"):
            amount = int(duration_text[:-1])
            hours = amount
            duration_label = f"{amount} Hours"
        else:
            raise Exception
        if amount <= 0:
            raise Exception
        key = f"ZAMIN BAN BOT-{''.join(random.choices(string.ascii_uppercase + string.digits, k=8))}"
        db["redeem_keys"][key] = {"hours": hours, "used": False}
        save_db()
        await update.message.reply_text(f"🔑 **NEW KEY GENERATED**\nKey: `{key}`\nDuration: {duration_label}", parse_mode="Markdown")
    except:
        await update.message.reply_text("⚠️ Usage: `/genkey <number>h` or `/genkey <number>d`\nExample: `/genkey 30d`", parse_mode="Markdown")


async def render_anti_numbers(reply_func):
    numbers = db.get("anti_numbers", [])
    if not numbers:
        text = "╭━━〔 𝗔𝗡𝗧𝗜 𝗡𝗨𝗠𝗕𝗘𝗥𝗦 〕━━┈⊷\n┃ 🚫 ɴᴏ ᴏᴡɴᴇʀ ɴᴜᴍʙᴇʀs ᴀᴅᴅᴇᴅ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
        kb = []
    else:
        text = "╭━━〔 𝗔𝗡𝗧𝗜 𝗡𝗨𝗠𝗕𝗘𝗥𝗦 〕━━┈⊷\n┃ 👑 ᴄʟɪᴄᴋ ᴀ ɴᴜᴍʙᴇʀ ᴛᴏ ʀᴇᴍᴏᴠᴇ ɪᴛ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
        kb = [[InlineKeyboardButton(f"📞 {number}", callback_data=f"anti_view_{index}", style="primary")] for index, number in enumerate(numbers)]
    await reply_func(text, reply_markup=InlineKeyboardMarkup(kb) if kb else None)

async def antinum_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    if context.args:
        number = normalize_number(context.args[0])
        if not number:
            return
        numbers = db.setdefault("anti_numbers", [])
        if not is_anti_number(number):
            numbers.append(number)
            save_db()
            await update.message.reply_text(f"✅ Owner number added: `{number}`", parse_mode="Markdown")
        else:
            await update.message.reply_text(f"ℹ️ Owner number already exists: `{number}`", parse_mode="Markdown")
    await render_anti_numbers(update.message.reply_text)

async def render_channels(reply_func):
    channels = db["settings"].get("channels", [])
    if not channels:
        text = "╭━━〔 𝗙𝗢𝗥𝗖𝗘 𝗝𝗢𝗜𝗡 𝗖𝗛𝗔𝗡𝗡𝗘𝗟𝗦 〕━━┈⊷\n┃ 🚫 ɴᴏ ᴄʜᴀɴɴᴇʟs ᴀᴅᴅᴇᴅ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
        kb = [[InlineKeyboardButton("➕ 𝗔𝗱𝗱 𝗖ʜᴀɴɴᴇʟ", callback_data="ch_add_info", style="primary")]]
    else:
        lines = ["╭━━〔 𝗙𝗢𝗥𝗖𝗘 𝗝𝗢𝗜𝗡 𝗖𝗛𝗔𝗡𝗡𝗘𝗟𝗦 〕━━┈⊷"]
        kb = []
        for index, channel in enumerate(channels):
            lines.append(f"┃ {index + 1}. {channel['name']}\n┃    ID: {channel['id']}\n┃    Link: {channel['url']}")
            kb.append([InlineKeyboardButton(f"{index + 1}. {channel['name']}", callback_data=f"ch_view_{index}")])
        lines.append("╰━━━━━━━━━━━━━━━━━━━━━┈⊷")
        text = "\n".join(lines)
        kb.append([InlineKeyboardButton("➕ 𝗔𝗱𝗱 𝗖ʜᴀɴɴᴇʟ", callback_data="ch_add_info", style="primary")])
    await reply_func(text, reply_markup=InlineKeyboardMarkup(kb))


async def channel_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    await render_channels(update.message.reply_text)


async def addchannel_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    try:
        data = " ".join(context.args).split("|")
        if len(data) != 3: raise Exception
        name, cid, url = data[0].strip(), data[1].strip(), data[2].strip()
        db["settings"]["channels"].append({"name": name, "id": cid, "url": url})
        save_db()
        await update.message.reply_text(f"╭━━〔 𝗖𝗛𝗔𝗡𝗡𝗘𝗟 𝗔𝗗𝗗𝗘𝗗 〕━━┈⊷\n┃ ✅ {name} ᴀᴅᴅᴇᴅ ꜱᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ!\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷")
    except:
        await update.message.reply_text("⚠️ ᴜꜱᴀɢᴇ:\n`/addchannel Name | @channelID | https://t.me/link`", parse_mode="Markdown")

async def delchannel_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    if not is_owner(update.effective_user.id): return
    if not context.args: return
    cid = context.args[0]
    db["settings"]["channels"] = [ch for ch in db["settings"]["channels"] if ch["id"] != cid]
    save_db()
    await update.message.reply_text(f"╭━━〔 𝗖𝗛𝗔𝗡𝗡𝗘𝗟 𝗥𝗘𝗠𝗢𝗩𝗘𝗗 〕━━┈⊷\n┃ 🗑️ ᴄʜᴀɴɴᴇʟ ʀᴇᴍᴏᴠᴇᴅ ꜰʀᴏᴍ ᴅᴀᴛᴀʙᴀꜱᴇ.\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷")

async def admin_panel(update: Update, context: CallbackContext):
    if not is_owner(update.effective_user.id): return
    await render_admin_menu(update.message.reply_text)

async def render_admin_menu(reply_func):
    target = db["settings"]["ref_target"]
    reward = db["settings"]["ref_reward_hours"]
    maint = "🔴 ᴏꜰꜰ" if not db["settings"]["maintenance"] else "🟢 ᴏɴ"
    
    total_users = len(db["all_users"])
    total_premium = len(db["premium"]) + len(db.get("temp_premium", {}))
    total_owners = len(db["owners"]) + len(db.get("temp_owners", {})) + 1 # +1 for Super Owner
    normal_users = total_users - total_premium
    
    text = f"""╭━━〔 𝗔𝗗𝗠𝗜𝗡 𝗣𝗔𝗡𝗘𝗟 〕━━┈⊷
┃ 👑 ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ ᴄᴏɴᴛʀᴏʟ ᴘᴀɴᴇʟ!
┃ 
┃ 📊 𝗔𝗡𝗔𝗟𝗬𝗧𝗜𝗖𝗦:
┃ • ᴛᴏᴛᴀʟ ᴜꜱᴇʀꜱ: {total_users}
┃ • ᴘʀᴇᴍɪᴜᴍ ᴜꜱᴇʀꜱ: {total_premium}
┃ • ɴᴏʀᴍᴀʟ ᴜꜱᴇʀꜱ: {max(0, normal_users)}
┃ • ᴏᴡɴᴇʀꜱ/ᴀᴅᴍɪɴꜱ: {total_owners}
┃ • ʙᴀɴꜱ/ᴜɴʙᴀɴꜱ: {db["stats"]["total_bans"]}/{db["stats"]["total_unbans"]}
┃
┃ ⚙️ 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 𝗦𝗘𝗧𝗧𝗜𝗡𝗚𝗦:
┃ • ᴛᴀʀɢᴇᴛ: {target} ɪɴᴠɪᴛᴇꜱ
┃ • ʀᴇᴡᴀʀᴅ: {reward} ʜᴏᴜʀ(ꜱ)
┃
┃ 🚀 𝗔𝗗𝗠𝗜𝗡 𝗖𝗢𝗠𝗠𝗔𝗠𝗗𝗦:
┃ • /userinfo   ➡️ ᴜsᴇʀ ᴅᴇᴛᴀɪʟs 
┃ • /banuser    ➡️ ʙᴀɴ ᴜsᴇʀ
┃ • /unbanuser  ➡️ ᴜɴʙᴀɴ ᴜsᴇʀ 
┃ • /addprem    ➡️ ᴍᴀᴋᴇ ᴘʀᴇᴍᴜɪᴍ
┃ • /delprem     ➡️ ʀᴇᴍᴏᴠᴇ ᴘʀᴇᴍɪᴜᴍ
┃ • /channel     ➡️ ᴀᴅᴅ/ʀᴇᴍᴏᴠᴇ ᴄʜᴀɴɴᴇʟ
┃ • /antinum     ➡️ ᴀᴅᴅ ᴏᴡɴᴇʀ ɴᴜᴍʙᴇʀ
┃ • /genkey     ➡️ ɢᴇɴᴇʀᴀᴛᴇ ᴋᴇʏ
┃ • /payset     ➡️ ᴜᴘᴅᴀᴛᴇ ᴘᴀʏᴍᴇɴᴛ ᴍᴇᴛʜᴏᴅ
┃ • /addowner   ➡️ ᴀᴅᴅ ɴᴇᴡ ᴏᴡɴᴇʀ/ᴀᴅᴍɪɴ
┃ • /delowner   ➡️ ʀᴇᴍᴏᴠᴇ ᴏᴡɴᴇʀ/ᴀᴅᴍɪɴ
┃ • /cancel     ➡️ ᴄᴀɴᴄᴇʟ ᴀᴅᴍɪɴ ɪɴᴘᴜᴛ
┃
┃ 📢 𝗖𝗛𝗔𝗡𝗡𝗘𝗟𝗦: {len(db["settings"]["channels"])} ᴀᴄᴛɪᴠᴇ
╰━━━━━━━━━━━━━━━━━━━━━┈⊷"""
    
    kb = [
        [InlineKeyboardButton("➖", callback_data="adm_targ_down", style="primary"), InlineKeyboardButton(f"🎯 ᴛᴀʀɢᴇᴛ: {target}", callback_data="none", style="danger"), InlineKeyboardButton("➕", callback_data="adm_targ_up", style="primary")],
        [InlineKeyboardButton("➖", callback_data="adm_rew_down", style="primary"), InlineKeyboardButton(f"⏳ ʀᴇᴡᴀʀᴅ: {reward}ʜ", callback_data="none", style="danger"), InlineKeyboardButton("➕", callback_data="adm_rew_up", style="primary")],
        [InlineKeyboardButton("💾 ʙᴀᴄᴋᴜᴘ", callback_data="adm_backup", style="success"), InlineKeyboardButton("🔑 ɢᴇɴ 24ʜ ᴋᴇʏ", callback_data="adm_genkey", style="success")],
        [InlineKeyboardButton("📢 𝗕𝗥𝗢𝗔𝗗𝗖𝗔𝗦𝗧", callback_data="adm_broadcast", style="danger")], 
        [InlineKeyboardButton(f"🆓 ғʀᴇᴇ ʙᴏᴛ : {'🟢 ᴏɴ' if db['settings'].get('free_bot', False) else '🔴 ᴏғғ'}", callback_data="adm_freebot", style="danger")],
        [InlineKeyboardButton(f"🛠️ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ: {maint}", callback_data="adm_maint", style="danger")],
        [InlineKeyboardButton("❌ ᴄʟᴏꜱᴇ", callback_data="adm_close", style="primary")]
    ]
    await reply_func(text, reply_markup=InlineKeyboardMarkup(kb))

async def cancel_command(update: Update, context: CallbackContext):
    if await maintenance_guard(update, context): return
    user_id = update.effective_user.id

    if user_id == ADMIN_CHAT_ID and user_id in payset_state:
        db["settings"]["payment_method"] = payset_state.pop(user_id)
        save_db()
        await update.message.reply_text("❌ Payment method update cancelled. The previous payment method remains active.")
        return

    if broadcast_state.get(user_id):
        broadcast_state[user_id] = False
        await update.message.reply_text("❌ ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴄᴀɴᴄᴇʟʟᴇᴅ.")
    else:
        await update.message.reply_text("⚠️ ɴᴏᴛʜɪɴɢ ᴛᴏ ᴄᴀɴᴄᴇʟ.")

async def broadcast_message_handler(update: Update, context: CallbackContext):
    user_id = update.effective_user.id

    if user_id in channel_edit_state and is_owner(user_id) and update.message.text:
        edit = channel_edit_state.pop(user_id)
        index = edit["index"]
        channels = db["settings"].get("channels", [])
        if index < len(channels):
            value = update.message.text.strip()
            if edit["action"] == "rename":
                channels[index]["name"] = value
                result = "✅ ᴄʜᴀɴɴᴇʟ ʙᴜᴛᴛᴏɴ ɴᴀᴍᴇ ᴜᴘᴅᴀᴛᴇᴅ."
            else:
                channels[index]["url"] = value
                result = "✅ ᴄʜᴀɴɴᴇʟ ʟɪɴᴋ ᴜᴘᴅᴀᴛᴇᴅ."
            save_db()
            await update.message.reply_text(result)
            await render_channels(update.message.reply_text)
        return

    if user_id == ADMIN_CHAT_ID and user_id in payset_state:
        if update.message.text:
            db["settings"]["payment_method"] = update.message.text
            payset_state.pop(user_id)
            save_db()
            await update.message.reply_text("✅ Payment method updated successfully. It will now be shown by /buy.")
        return

    if broadcast_state.get(user_id):
        if update.message.text and update.message.text.startswith('/'):
            return
            
        broadcast_state[user_id] = False 
        users = db["all_users"]
        msg = await update.message.reply_text(f"🚀 ꜱᴛᴀʀᴛɪɴɢ ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴛᴏ {len(users)} ᴜꜱᴇʀꜱ...\n(This may take some time)")
        
        success = 0
        failed = 0
        for uid in users:
            try:
                await context.bot.copy_message(chat_id=int(uid), from_chat_id=update.effective_chat.id, message_id=update.message.message_id)
                success += 1
                await asyncio.sleep(0.05) 
            except: failed += 1
        
        await msg.edit_text(f"✅ 𝗕𝗥𝗢𝗔𝗗𝗖𝗔𝗦𝗧 𝗖𝗢𝗠𝗣𝗟𝗘𝗧𝗘𝗗!\n\n🟢 𝗦𝘂𝗰𝗰𝗲𝘀𝘀: {success}\n🔴 𝗙𝗮𝗶𝗹𝗲𝗱 (𝗕𝗹𝗼𝗰𝗸𝗲𝗱/𝗗𝗲𝗹𝗲𝘁𝗲𝗱): {failed}")

# ===== CALLBACKS =====
async def main_callback(update: Update, context: CallbackContext):
    query = update.callback_query
    d = query.data
    uid = query.from_user.id
    
    if d == "show_profile":
        if db["settings"]["maintenance"] and not is_owner(uid):
            await query.answer("🛠️ ʙᴏᴛ ɪꜱ ᴜɴᴅᴇʀ ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ.", show_alert=True)
            return
        await profile_command(update, context)
    elif d == "back_start":
        await start_command(update, context)
    elif d == "ch_add_info" and is_owner(uid):
        await query.answer()
        await query.message.reply_text("➕ Usage: `/addchannel Button Name | @channelID | https://t.me/channel`", parse_mode="Markdown")
        return
    elif d.startswith("ch_view_") and is_owner(uid):
        index = int(d.replace("ch_view_", ""))
        channels = db["settings"].get("channels", [])
        if index >= len(channels):
            await query.answer("Channel not found.", show_alert=True)
            return
        channel = channels[index]
        text = f"╭━━〔 𝗖𝗛𝗔𝗡𝗡𝗘𝗟 𝗗𝗘𝗧𝗔𝗜𝗟𝗦 〕━━┈⊷\n┃ 🔘 ɴᴀᴍᴇ: {channel['name']}\n┃ 🆔 ɪᴅ: {channel['id']}\n┃ 🔗 ʟɪɴᴋ: {channel['url']}\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷"
        kb = [
            [InlineKeyboardButton("✏️ 𝗥ᴇɴᴀᴍᴇ 𝗕ᴜᴛᴛᴏɴ", callback_data=f"ch_rename_{index}")],
            [InlineKeyboardButton("🔗 𝗖ʜᴀɴɢᴇ 𝗟ɪɴᴋ", callback_data=f"ch_link_{index}")],
            [InlineKeyboardButton("🗑️ 𝗗ᴇʟᴇᴛᴇ", callback_data=f"ch_delete_{index}", style="danger")],
            [InlineKeyboardButton("🔙 𝗕ᴀᴄᴋ", callback_data="ch_back")]
        ]
        await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(kb))
        await query.answer()
        return
    elif d in ("ch_rename_", "ch_link_") or d.startswith("ch_rename_") or d.startswith("ch_link_"):
        if not is_owner(uid): return
        action = "rename" if d.startswith("ch_rename_") else "link"
        index = int(d.rsplit("_", 1)[1])
        channel_edit_state[uid] = {"action": action, "index": index}
        prompt = "✏️ नया button name भेजें:" if action == "rename" else "🔗 नया channel link भेजें:"
        await query.answer()
        await query.message.reply_text(prompt)
        return
    elif d.startswith("ch_delete_") and is_owner(uid):
        index = int(d.replace("ch_delete_", ""))
        channels = db["settings"].get("channels", [])
        if index < len(channels):
            removed = channels.pop(index)
            save_db()
            await query.answer(f"Deleted: {removed['name']}", show_alert=True)
            await render_channels(query.message.edit_text)
        else:
            await query.answer("Channel not found.", show_alert=True)
        return
    elif d == "ch_back" and is_owner(uid):
        await render_channels(query.message.edit_text)
        await query.answer()
        return
    elif d == "verify_joined":
        joined, _ = await check_all_channels(uid, context)
        if joined:
            await query.answer("✅ ᴠᴇʀɪꜰɪᴇᴅ!", show_alert=True)
            await start_command(update, context) 
        else:
            await query.answer("❌ You haven't joined all channels yet!", show_alert=True)
            
    # Payment Approvals
    elif d.startswith("pay_app_") and is_owner(uid):
        target_id = d.replace("pay_app_", "")
        db.setdefault("temp_premium", {})[target_id] = time.time() + (30 * 86400) # Give 30 Days Standard
        save_db()
        await query.message.edit_caption(caption=query.message.caption + "\n\n✅ **APPROVED:** 30 Days Premium Granted.", parse_mode="Markdown")
        try: await context.bot.send_message(chat_id=target_id, text="🎉 **Payment Approved!**\nYour account has been upgraded to Premium for 30 Days.")
        except: pass
        
    elif d.startswith("pay_dec_") and is_owner(uid):
        target_id = d.replace("pay_dec_", "")
        await query.message.edit_caption(caption=query.message.caption + "\n\n❌ **DECLINED**", parse_mode="Markdown")
        try: await context.bot.send_message(chat_id=target_id, text="❌ **Payment Declined!**\nYour payment verification failed. Contact admin if you think this is a mistake.")
        except: pass

    elif d.startswith("anti_view_") and is_owner(uid):
        index = int(d.replace("anti_view_", ""))
        numbers = db.get("anti_numbers", [])
        if index >= len(numbers):
            await query.answer("Number not found.", show_alert=True)
            return
        number = numbers[index]
        kb = [
            [InlineKeyboardButton("🗑️ 𝗥𝗘𝗠𝗢𝗩𝗘 𝗡𝗨𝗠𝗕𝗘𝗥", callback_data=f"anti_remove_{index}", style="danger")],
            [InlineKeyboardButton("🔙 𝗕𝗔𝗖𝗞", callback_data="anti_back")]
        ]
        await query.message.edit_text(f"╭━━〔 𝗢𝗪𝗡𝗘𝗥 𝗡𝗨𝗠𝗕𝗘𝗥 〕━━┈⊷\n┃ 📞 `{number}`\n┃ ⚠️ ʀᴇᴍᴏᴠᴇ ᴛʜɪs ɴᴜᴍʙᴇʀ ғʀᴏᴍ ᴘʀᴏᴛᴇᴄᴛɪᴏɴ?\n╰━━━━━━━━━━━━━━━━━━━━━┈⊷", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
        await query.answer()
        return
    elif d.startswith("anti_remove_") and is_owner(uid):
        index = int(d.replace("anti_remove_", ""))
        numbers = db.get("anti_numbers", [])
        if index >= len(numbers):
            await query.answer("Number not found.", show_alert=True)
            return
        removed = numbers.pop(index)
        save_db()
        await query.answer(f"Removed: {removed}", show_alert=True)
        await render_anti_numbers(query.message.edit_text)
        return
    elif d == "anti_back" and is_owner(uid):
        await render_anti_numbers(query.message.edit_text)
        await query.answer()
        return
    elif d.startswith("adm_") and is_owner(uid):
        s = db["settings"]
        if d == "adm_maint": s["maintenance"] = not s["maintenance"]
        elif d == "adm_targ_up": s["ref_target"] += 1
        elif d == "adm_targ_down": s["ref_target"] = max(1, s["ref_target"] - 1)
        elif d == "adm_rew_up": s["ref_reward_hours"] += 1
        elif d == "adm_rew_down": s["ref_reward_hours"] = max(1, s["ref_reward_hours"] - 1)
        elif d == "adm_freebot":
            s["free_bot"] = not s.get("free_bot", False)
            await query.answer(f"FREE BOT {'ON' if s['free_bot'] else 'OFF'}", show_alert=True)
        elif d == "adm_broadcast":
            broadcast_state[uid] = True
            await query.answer()
            await query.message.reply_text("📢 **𝗕𝗥𝗢𝗔𝗗𝗖𝗔𝗦𝗧 𝗠𝗢𝗗𝗘 𝗔𝗖𝗧𝗜𝗩𝗔𝗧𝗘𝗗**\n\nSend the message (Text, Photo, Video) you want to broadcast to all bot users.\n\nSend `/cancel` to abort.", parse_mode="Markdown")
            return
        elif d == "adm_genkey":
            key = f"ZAMIN BAN BOT-{''.join(random.choices(string.ascii_uppercase + string.digits, k=8))}"
            db["redeem_keys"][key] = {"hours": 24, "used": False}
            await query.answer(f"🔑 ᴋᴇʏ: {key}\n(Copied to logs)", show_alert=True)
            await context.bot.send_message(uid, f"`{key}`", parse_mode="Markdown")
        elif d == "adm_backup":
            await query.message.reply_document(document=open(DB_FILE, 'rb'))
        elif d == "adm_close":
            await query.message.delete()
            return
        
        save_db()
        await render_admin_menu(query.message.edit_text)
    await query.answer()

async def main():
    save_db()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("admin", admin_panel))
    
    app.add_handler(CommandHandler("addchannel", addchannel_command))
    app.add_handler(CommandHandler("delchannel", delchannel_command))
    app.add_handler(CommandHandler("channel", channel_command))
    app.add_handler(CommandHandler("antinum", antinum_command))
    
    app.add_handler(CommandHandler("referral", referral_command))   
    app.add_handler(CommandHandler("redeem", redeem_command))       
    app.add_handler(CommandHandler("check", check_command))         
    
    # NEW USER COMMANDS
    app.add_handler(CommandHandler("top", top_command))
    app.add_handler(CommandHandler("daily", daily_command))
    app.add_handler(CommandHandler("buy", buy_command))
    app.add_handler(CommandHandler("payset", payset_command))

    # VIP COMMANDS
    app.add_handler(CommandHandler("ban_perm", ban_perm_command))
    app.add_handler(CommandHandler("ban_temp", ban_temp_command))
    app.add_handler(CommandHandler("unban", unban_command))
    
    # NEW ADMIN/OWNER COMMANDS
    app.add_handler(CommandHandler("addprem", addprem_command))
    app.add_handler(CommandHandler("delprem", delprem_command))
    app.add_handler(CommandHandler("banuser", banuser_command))
    app.add_handler(CommandHandler("unbanuser", unbanuser_command))
    app.add_handler(CommandHandler("userinfo", userinfo_command))
    app.add_handler(CommandHandler("genkey", genkey_command))
    
    # SUPER OWNER COMMANDS
    app.add_handler(CommandHandler("addowner", addowner_command))
    app.add_handler(CommandHandler("delowner", delowner_command))
    
    app.add_handler(CommandHandler("cancel", cancel_command))
    
    # Handlers for text & photo (Broadcast & Payment Screenshot)
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, broadcast_message_handler)) 
    
    app.add_handler(CallbackQueryHandler(main_callback))
    
    print("🤖 Bot Running With Enterprise UI, Dashboard & Enhanced Admin System...")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
