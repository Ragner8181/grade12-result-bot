"""
Grade 12 Entrance Exam Result Telegram Bot (Amharic)
-----------------------------------------------------
- /start shows an Amharic welcome message.
- Checks if the user has joined the required channel.
- If NOT joined -> shows "Join Channel" + "I've Joined ✅" (recheck) buttons.
- If joined -> shows a "See your result here" button that opens your
  result website as a Telegram Mini App (WebApp).

SETUP:
1. pip install python-telegram-bot==21.*
2. Fill in the 4 values below (BOT_TOKEN, CHANNEL_USERNAME, CHANNEL_ID, RESULT_WEBSITE_URL)
3. Run: python result_bot.py
"""

import os
import sqlite3
import logging
from datetime import date
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ContextTypes,
)

# ============ CONFIG - set these as environment variables on your host (e.g. Railway) ============
BOT_TOKEN = os.environ["BOT_TOKEN"]                      # from @BotFather
CHANNEL_USERNAME = os.environ["CHANNEL_USERNAME"]        # e.g. "@mychannel" - shown to users for the join link
CHANNEL_ID = os.environ["CHANNEL_ID"]                     # numeric channel id, e.g. "-1001234567890"
RESULT_WEBSITE_URL = os.environ.get("RESULT_WEBSITE_URL", "https://result.eaes.et")
ADMIN_IDS = {
    int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x
}  # comma-separated Telegram user IDs allowed to run /stats, e.g. "111111111,222222222"
DB_PATH = os.environ.get("DB_PATH", "bot_users.db")
# ===================================================================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)


# ---------------- Simple SQLite user tracking ----------------

def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def record_visit(user_id: int) -> None:
    today = date.today().isoformat()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO users (user_id, first_seen, last_seen)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET last_seen = excluded.last_seen
        """,
        (user_id, today, today),
    )
    conn.commit()
    conn.close()


def get_stats() -> dict:
    today = date.today().isoformat()
    conn = sqlite3.connect(DB_PATH)
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    today_users = conn.execute(
        "SELECT COUNT(*) FROM users WHERE last_seen = ?", (today,)
    ).fetchone()[0]
    new_today = conn.execute(
        "SELECT COUNT(*) FROM users WHERE first_seen = ?", (today,)
    ).fetchone()[0]
    conn.close()
    return {"total": total_users, "active_today": today_users, "new_today": new_today}

WELCOME_TEXT = (
    "🎓 *እንኳን ደህና መጡ!*\n\n"
    "ይህ ቦት ለ12ኛ ክፍል ተማሪዎች የመግቢያ ፈተና ውጤታቸውን ለማየት የተዘጋጀ ነው።\n\n"
    "እባክዎ ከዚህ በታች ያለውን የቴሌግራም ቻናል ይቀላቀሉ፣ ከዚያ በኋላ የመግቢያ ፈተና ውጤትዎን ማየት ይችላሉ።"
)

NOT_JOINED_TEXT = (
    "⚠️ ይቅርታ፣ ውጤትዎን ለማየት መጀመሪያ ቻናሉን መቀላቀል አለብዎት።\n"
    "ካልተቀላቀሉ ውጤትዎን ማየት አይችሉም።\n\n"
    "ቻናሉን ከተቀላቀሉ በኋላ ከታች ያለውን *«ተቀላቅያለሁ ✅»* የሚለውን ይጫኑ።"
)

JOINED_TEXT = "✅ አመሰግናለሁ! አሁን ውጤትዎን ማየት ይችላሉ።"


async def check_membership(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Returns True if the user is a member of the required channel."""
    try:
        member = await context.bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        logger.warning(f"Membership check failed for {user_id}: {e}")
        return False


def join_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📢 ቻናሉን ይቀላቀሉ", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}")],
            [InlineKeyboardButton("ተቀላቅያለሁ ✅", callback_data="check_join")],
        ]
    )


def gate_keyboard() -> InlineKeyboardMarkup:
    # Step 1: a normal callback button. Pressing it triggers a FRESH,
    # real-time membership recheck before the actual Mini App link is revealed.
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("📄 ውጤትዎን ለማየት ይህን ይጫኑ", callback_data="open_result")]]
    )


def final_webapp_keyboard() -> InlineKeyboardMarkup:
    # Step 2: only shown right after a successful recheck.
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✅ ውጤትዎን ይክፈቱ", web_app=WebAppInfo(url=RESULT_WEBSITE_URL))]]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    record_visit(user_id)
    is_member = await check_membership(user_id, context)

    if is_member:
        await update.message.reply_text(
            WELCOME_TEXT + "\n\n" + JOINED_TEXT,
            reply_markup=gate_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        await update.message.reply_text(
            WELCOME_TEXT,
            reply_markup=join_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )


async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user_id = query.from_user.id
    is_member = await check_membership(user_id, context)

    # IMPORTANT: answerCallbackQuery can only be called ONCE per button tap.
    # Calling it twice (once unconditionally, then again in the else branch)
    # throws an error that silently kills the handler - which is why the
    # button appeared to "do nothing" when the user wasn't yet detected as a member.
    if is_member:
        await query.answer()  # just closes the loading spinner
        await query.edit_message_text(
            JOINED_TEXT,
            reply_markup=gate_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        await query.answer("❌ ገና አልተቀላቀሉም። እባክዎ ቻናሉን ይቀላቀሉ።", show_alert=True)


async def open_result_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """This runs a FRESH real-time membership check right before revealing
    the Mini App button, so leaving the channel after /start blocks access."""
    query = update.callback_query
    user_id = query.from_user.id
    is_member = await check_membership(user_id, context)

    if is_member:
        await query.answer()
        await query.edit_message_text(
            "✅ አባልነትዎ ተረጋግጧል! ከታች ያለውን ይጫኑ።",
            reply_markup=final_webapp_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        # They left the channel (or were never a member) -> block access
        await query.answer("❌ ቻናሉን ለቀዋል ወይም አልተቀላቀሉም። ውጤትዎን ማየት አይችሉም።", show_alert=True)
        await query.edit_message_text(
            WELCOME_TEXT + "\n\n" + NOT_JOINED_TEXT,
            reply_markup=join_keyboard(),
            parse_mode=ParseMode.MARKDOWN,
        )


async def track_channel_leave(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Optional: logs when a user leaves/is removed from the channel,
    via Telegram's chat_member update (requires the bot to be a channel admin)."""
    result = update.chat_member
    if result is None:
        return
    old_status = result.old_chat_member.status
    new_status = result.new_chat_member.status
    if old_status in ("member", "administrator", "creator") and new_status in ("left", "kicked"):
        logger.info(f"User {result.new_chat_member.user.id} left the channel.")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin-only: /stats shows total users and today's active/new users."""
    user_id = update.effective_user.id
    if ADMIN_IDS and user_id not in ADMIN_IDS:
        return  # silently ignore non-admins

    s = get_stats()
    await update.message.reply_text(
        "📊 *የቦት ስታትስቲክስ*\n\n"
        f"👥 ጠቅላላ ተጠቃሚዎች: *{s['total']}*\n"
        f"🟢 ዛሬ ንቁ የነበሩ: *{s['active_today']}*\n"
        f"🆕 ዛሬ አዲስ የተቀላቀሉ: *{s['new_today']}*",
        parse_mode=ParseMode.MARKDOWN,
    )


def main() -> None:
    init_db()

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
    app.add_handler(CallbackQueryHandler(open_result_callback, pattern="^open_result$"))
    app.add_handler(ChatMemberHandler(track_channel_leave, ChatMemberHandler.CHAT_MEMBER))

    logger.info("Bot started...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
