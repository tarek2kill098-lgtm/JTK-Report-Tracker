
import os
import sqlite3
from urllib.parse import urlparse

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler,
    ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "7588204274"))

URL, CATEGORY = range(2)
DB = "reports.db"


def database():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                url TEXT,
                reason TEXT,
                status TEXT DEFAULT 'Pending'
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                name TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        con.execute("""
            INSERT OR IGNORE INTO settings VALUES ('paused', '0')
        """)


def paused():
    with sqlite3.connect(DB) as con:
        row = con.execute(
            "SELECT value FROM settings WHERE name='paused'"
        ).fetchone()
        return row and row[0] == "1"


def is_admin(user_id):
    return user_id == ADMIN_ID


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📩 Submit Report", callback_data="submit")],
        [InlineKeyboardButton("📋 My Reports", callback_data="mine")]
    ]
    if is_admin(update.effective_user.id):
        keyboard.append([
            InlineKeyboardButton("👑 Admin Panel", callback_data="admin")
        ])

    await update.message.reply_text(
        "🤖 JTK REPORT TRACKER\n\nChoose an option:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def submit_start(update, context):
    query = update.callback_query
    await query.answer()

    if paused():
        await query.message.reply_text(
            "⏸ Report submission is temporarily paused."
        )
        return ConversationHandler.END

    await query.message.reply_text(
        "Send the TikTok video URL:"
    )
    return URL


async def receive_url(update, context):
    url = update.message.text.strip()
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not (
        parsed.netloc.lower() == "tiktok.com"
        or parsed.netloc.lower().endswith(".tiktok.com")
    ):
        await update.message.reply_text(
            "Please send a valid TikTok URL."
        )
        return URL

    context.user_data["url"] = url

    keyboard = [
        [InlineKeyboardButton("Spam", callback_data="reason:Spam")],
        [InlineKeyboardButton("Harassment", callback_data="reason:Harassment")],
        [InlineKeyboardButton("Impersonation", callback_data="reason:Impersonation")],
        [InlineKeyboardButton("Other", callback_data="reason:Other")]
    ]

    await update.message.reply_text(
        "Select the report category:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return CATEGORY


async def save_report(update, context):
    query = update.callback_query
    await query.answer()

    if paused():
        await query.message.reply_text("Report submission is paused.")
        return ConversationHandler.END

    reason = query.data.split(":", 1)[1]
    user = query.from_user
    url = context.user_data.get("url")

    with sqlite3.connect(DB) as con:
        cur = con.execute(
            """INSERT INTO reports
            (user_id, username, url, reason)
            VALUES (?, ?, ?, ?)""",
            (user.id, user.username or "", url, reason)
        )
        report_id = cur.lastrowid

    await query.message.reply_text(
        f"✅ Report submitted!\n\n"
        f"Report ID: #{report_id}\n"
        f"Category: {reason}\n"
        f"Status: Pending"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔵 Reviewing",
                callback_data=f"status:{report_id}:Reviewing"
            ),
            InlineKeyboardButton(
                "🟢 Resolved",
                callback_data=f"status:{report_id}:Resolved"
            )
        ]
    ])

    await context.bot.send_message(
        ADMIN_ID,
        f"📩 NEW REPORT #{report_id}\n\n"
        f"User ID: {user.id}\n"
        f"Username: @{user.username or 'None'}\n"
        f"Category: {reason}\n"
        f"URL: {url}",
        reply_markup=keyboard
    )

    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update, context):
    context.user_data.clear()
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


async def menu_buttons(update, context):
    query = update.callback_query
    await query.answer()

    if query.data == "mine":
        with sqlite3.connect(DB) as con:
            rows = con.execute(
                """SELECT id, reason, status FROM reports
                WHERE user_id=? ORDER BY id DESC LIMIT 20""",
                (query.from_user.id,)
            ).fetchall()

        if not rows:
            await query.message.reply_text("No reports found.")
            return

        text = "\n".join(
            f"#{r[0]} | {r[1]} | {r[2]}" for r in rows
        )
        await query.message.reply_text(text)

    elif query.data == "admin":
        if not is_admin(query.from_user.id):
            return

        keyboard = [
            [InlineKeyboardButton("📋 All Reports", callback_data="admin:all")],
            [InlineKeyboardButton("🟡 Pending", callback_data="admin:pending")],
            [InlineKeyboardButton("⏸ Pause Submissions", callback_data="admin:pause")],
            [InlineKeyboardButton("▶ Resume Submissions", callback_data="admin:resume")]
        ]
        await query.message.reply_text(
            "👑 JTK ADMIN PANEL",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def admin_buttons(update, context):
    query = update.callback_query
    await query.answer()

    if not is_admin(query.from_user.id):
        return

    action = query.data.split(":")

    if action[0] == "status":
        report_id = int(action[1])
        status = action[2]

        if status not in ("Pending", "Reviewing", "Resolved"):
            return

        with sqlite3.connect(DB) as con:
            row = con.execute(
                "SELECT user_id FROM reports WHERE id=?",
                (report_id,)
            ).fetchone()

            if not row:
                await query.message.reply_text("Report not found.")
                return

            con.execute(
                "UPDATE reports SET status=? WHERE id=?",
                (status, report_id)
            )

        await query.message.reply_text(
            f"Report #{report_id} updated: {status}"
        )

        try:
            await context.bot.send_message(
                row[0],
                f"📋 Your Report #{report_id} status: {status}"
            )
        except Exception:
            pass
        return

    if action[1] in ("pause", "resume"):
        value = "1" if action[1] == "pause" else "0"

        with sqlite3.connect(DB) as con:
            con.execute(
                "UPDATE settings SET value=? WHERE name='paused'",
                (value,)
            )

        await query.message.reply_text(
            "⏸ Submissions paused." if value == "1"
            else "▶ Submissions resumed."
        )
        return

    if action[1] in ("all", "pending"):
        with sqlite3.connect(DB) as con:
            if action[1] == "pending":
                rows = con.execute(
                    "SELECT id, user_id, reason, status FROM reports "
                    "WHERE status='Pending' ORDER BY id DESC LIMIT 20"
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT id, user_id, reason, status FROM reports "
                    "ORDER BY id DESC LIMIT 20"
                ).fetchall()

        if not rows:
            await query.message.reply_text("No reports found.")
            return

        for r in rows:
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "Reviewing",
                        callback_data=f"status:{r[0]}:Reviewing"
                    ),
                    InlineKeyboardButton(
                        "Resolved",
                        callback_data=f"status:{r[0]}:Resolved"
                    )
                ]
            ])
            await query.message.reply_text(
                f"Report #{r[0]}\nUser: {r[1]}\n"
                f"Category: {r[2]}\nStatus: {r[3]}",
                reply_markup=keyboard
            )


async def admin_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    keyboard = [
        [InlineKeyboardButton("📋 All Reports", callback_data="admin:all")],
        [InlineKeyboardButton("🟡 Pending", callback_data="admin:pending")],
        [InlineKeyboardButton("⏸ Pause", callback_data="admin:pause")],
        [InlineKeyboardButton("▶ Resume", callback_data="admin:resume")]
    ]
    await update.message.reply_text(
        "👑 ADMIN PANEL",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing.")

    database()

    app = Application.builder().token(TOKEN).build()

    conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(submit_start, pattern="^submit$")
        ],
        states={
            URL: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_url)
            ],
            CATEGORY: [
                CallbackQueryHandler(save_report, pattern="^reason:")
            ]
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(conversation)
    app.add_handler(
        CallbackQueryHandler(admin_buttons, pattern="^(admin:|status:)")
    )
    app.add_handler(
        CallbackQueryHandler(menu_buttons, pattern="^(mine|admin)$")
    )

    print("JTK Report Tracker is running.")
    app.run_polling()


if __name__ == "__main__":
    main()
