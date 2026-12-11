

import os
import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler,
    ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

URL, REASON = range(2)

db = sqlite3.connect("reports.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    url TEXT,
    reason TEXT,
    status TEXT DEFAULT 'Pending'
)
""")
db.commit()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📩 Submit Report", callback_data="submit")],
        [InlineKeyboardButton("📋 My Reports", callback_data="mine")]
    ]
    await update.message.reply_text(
        "🤖 JTK REPORT TRACKER\n\nWelcome!\nChoose an option:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "submit":
        await query.message.reply_text("Send the TikTok video URL:")
        return URL

    if query.data == "mine":
        rows = db.execute(
            "SELECT id, status FROM reports WHERE user_id=? ORDER BY id DESC",
            (query.from_user.id,)
        ).fetchall()

        if not rows:
            await query.message.reply_text("You have no reports yet.")
        else:
            text = "\n".join(
                [f"Report #{r[0]} — {r[1]}" for r in rows]
            )
            await query.message.reply_text(text)

    return ConversationHandler.END


async def get_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()

    if not url.startswith(("https://", "http://")) or "tiktok.com" not in url:
        await update.message.reply_text("Please send a valid TikTok URL.")
        return URL

    context.user_data["url"] = url

    keyboard = [
        [InlineKeyboardButton("Spam", callback_data="Spam")],
        [InlineKeyboardButton("Harassment", callback_data="Harassment")],
        [InlineKeyboardButton("Impersonation", callback_data="Impersonation")],
        [InlineKeyboardButton("Other", callback_data="Other")]
    ]

    await update.message.reply_text(
        "Select the reason:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return REASON


async def get_reason(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    reason = query.data
    user_id = query.from_user.id
    url = context.user_data["url"]

    cursor = db.execute(
        "INSERT INTO reports (user_id, url, reason) VALUES (?, ?, ?)",
        (user_id, url, reason)
    )
    db.commit()

    report_id = cursor.lastrowid

    await query.message.reply_text(
        f"✅ Report submitted!\n\n"
        f"Report ID: #{report_id}\n"
        f"Status: Pending"
    )

    if ADMIN_ID:
        await context.bot.send_message(
            ADMIN_ID,
            f"New report #{report_id}\n"
            f"Reason: {reason}\n"
            f"URL: {url}\n"
            f"User ID: {user_id}"
        )

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID or not ADMIN_ID:
        return

    rows = db.execute(
        "SELECT id, reason, status FROM reports ORDER BY id DESC LIMIT 20"
    ).fetchall()

    if not rows:
        await update.message.reply_text("No reports found.")
        return

    text = "\n".join(
        f"#{r[0]} | {r[1]} | {r[2]}" for r in rows
    )
    await update.message.reply_text(text)


async def set_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID or not ADMIN_ID:
        return

    if len(context.args) != 2:
        await update.message.reply_text(
            "Use: /status REPORT_ID Pending"
        )
        return

    report_id, status = context.args
    allowed = ["Pending", "Reviewing", "Resolved"]

    if status not in allowed:
        await update.message.reply_text("Invalid status.")
        return

    db.execute(
        "UPDATE reports SET status=? WHERE id=?",
        (status, report_id)
    )
    db.commit()

    await update.message.reply_text("Status updated.")


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    conversation = ConversationHandler(
        entry_points=[CallbackQueryHandler(menu, pattern="^submit$")],
        states={
            URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_url)],
            REASON: [CallbackQueryHandler(get_reason)]
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conversation)
    app.add_handler(CallbackQueryHandler(menu, pattern="^mine$"))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("status", set_status))

    app.run_polling()


if __name__ == "__main__":
    main()
