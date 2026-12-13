import asyncio
import glob
import http.server
import os
import socketserver
import threading
from typing import Dict, Optional, Set
import yt_dlp
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PORT = int(os.getenv("PORT", "10000"))
ADMIN_ID = int(os.getenv("ADMIN_ID", "6037861631"))

DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# عدّاد المستخدمين الفريدين في الذاكرة فقط
unique_users: Set[int] = set()

# تتبع مهام التحميل الجارية لكل مستخدم لإلغائها عبر /stop
active_tasks: Dict[int, asyncio.Task] = {}


class HealthCheckHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def start_health_server() -> None:
    server = socketserver.TCPServer(("0.0.0.0", PORT), HealthCheckHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()


def cleanup_user_files(user_id: int) -> None:
    pattern = os.path.join(DOWNLOAD_DIR, f"{user_id}_*")
    for file_path in glob.glob(pattern):
        try:
            if os.path.isfile(file_path):
                os.remove(file_path)
        except OSError:
            pass


def download_media_sync(url: str, user_id: int) -> str:
    output_template = os.path.join(DOWNLOAD_DIR, f"{user_id}_%(id)s.%(ext)s")
    ydl_opts = {
        "outtmpl": output_template,
        "format": "best[ext=mp4]/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": 50 * 1024 * 1024,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filepath = ydl.prepare_filename(info)
        if not os.path.exists(filepath):
            base, _ = os.path.splitext(filepath)
            matches = glob.glob(f"{base}.*")
            if matches:
                filepath = matches[0]
        return filepath


async def run_download_task(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:
    user = update.effective_user
    chat_id = update.effective_chat.id
    user_id = user.id

    status_msg = await context.bot.send_message(chat_id=chat_id, text="جاري التحميل...")
    filepath: Optional[str] = None

    try:
        loop = asyncio.get_running_loop()
        filepath = await loop.run_in_executor(None, download_media_sync, url, user_id)

        if not filepath or not os.path.exists(filepath):
            await status_msg.edit_text("تعذر إتمام التحميل.")
            return

        await status_msg.edit_text("جاري الإرسال...")
        with open(filepath, "rb") as media_file:
            await context.bot.send_video(
                chat_id=chat_id,
                video=media_file,
                supports_streaming=True,
            )
        await status_msg.delete()

    except asyncio.CancelledError:
        try:
            await status_msg.edit_text("تم إيقاف التحميل.")
        except Exception:
            pass
        raise

    except Exception:
        try:
            await status_msg.edit_text("حدث خطأ أثناء التحميل أو أن الملف أكبر من الحد المسموح.")
        except Exception:
            pass

    finally:
        cleanup_user_files(user_id)
        active_tasks.pop(user_id, None)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user:
        unique_users.add(update.effective_user.id)

    await update.message.reply_text(
        "أهلاً بك، أرسل رابط المقطع لتحميله مباشرة."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user:
        unique_users.add(update.effective_user.id)

    await update.message.reply_text(
        "طريقة الاستخدام:\n"
        "1. انسخ رابط الفيديو العام من المنصة.\n"
        "2. أرسله هنا في المحادثة مباشرة.\n"
        "3. انتظر لحظات حتى يتم التحميل والإرسال.\n\n"
        "ملاحظات:\n"
        "- الحد الأقصى لحجم الفيديو 50 ميجابايت.\n"
        "- لإلغاء التحميل الحالي استخدم الأمر /stop\n"
        "- للتواصل: @QQLLLQQQ"
    )


async def stop_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    unique_users.add(user.id)

    task = active_tasks.get(user.id)
    if task and not task.done():
        task.cancel()
    else:
        cleanup_user_files(user.id)
        await update.message.reply_text("لا يوجد تحميل جارٍ حالياً.")


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return

    unique_users.add(user.id)
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Stats", callback_data="show_stats")]
    ])
    await update.message.reply_text("لوحة المالك:", reply_markup=keyboard)


async def stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return

    user = query.from_user
    if not user or user.id != ADMIN_ID:
        await query.answer("غير متاح", show_alert=False)
        return

    await query.answer()
    await query.edit_message_text(
        text=f"عدد المستخدمين الفريدين: {len(unique_users)}"
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text or not update.effective_user:
        return

    user_id = update.effective_user.id
    unique_users.add(user_id)

    text = update.message.text.strip()
    if not (text.startswith("http://") or text.startswith("https://")):
        await update.message.reply_text("أرسل رابطاً صحيحاً يبدأ بـ http:// أو https://.")
        return

    existing_task = active_tasks.get(user_id)
    if existing_task and not existing_task.done():
        await update.message.reply_text("لديك تحميل قيد التنفيذ حالياً. استخدم /stop لإلغائه أولاً.")
        return

    task = asyncio.create_task(run_download_task(update, context, text))
    active_tasks[user_id] = task


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([
        BotCommand("start", "بدء الاستخدام"),
        BotCommand("stop", "إلغاء التحميل الحالي"),
        BotCommand("help", "المساعدة"),
    ])


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN غير مضبوط في متغيرات البيئة.")

    start_health_server()

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("stop", stop_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CallbackQueryHandler(stats_callback, pattern="^show_stats$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
