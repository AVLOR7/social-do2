import os
import threading
import logging
from http.server import HTTPServer, BaseHTTPRequestHandler
import yt_dlp
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)

TOKEN = "8575028616:AAGOQ44lQN8f7die3C7Ax9D01xpa_3ZxVjo"
COOKIES_PATH = "/tmp/cookies.txt"


# خادم صغير لإبقاء السيرفر نشطاً
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Social Do Bot is Running!")

    def log_message(self, format, *args):
        pass


def run_health_server():
    port = int(os.environ.get("PORT", 8000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()


def prepare_cookies_file():
    cookies_env = os.environ.get("YTDLP_COOKIES")
    if cookies_env and cookies_env.strip():
        with open(COOKIES_PATH, "w", encoding="utf-8") as f:
            f.write(cookies_env)
        return COOKIES_PATH
    return None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "أهلاً بك في بوت Social Do 🎬\n\n"
        "أرسل لي رابط الفيديو من (تيك توك، إنستقرام، يوتيوب، أو X) وسأقوم بتحميله لك فوراً.\n\n"
        "للتواصل والدعم: @QQLLLQQQ"
    )
    await update.message.reply_text(welcome_text)


async def download_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()
    if not url.startswith(("http://", "https://")):
        await update.message.reply_text("الرجاء إرسال رابط صحيح يبدأ بـ http أو https.")
        return

    status_msg = await update.message.reply_text("جاري التحميل والمعالجة... ⏳")
    file_path = f"video_{update.message.chat_id}_{update.message.message_id}.mp4"
    cookie_file = prepare_cookies_file()

    ydl_opts = {
        "format": "bestvideo*+bestaudio/best",
        "outtmpl": file_path,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "max_filesize": 48 * 1024 * 1024,
    }

    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        if os.path.exists(file_path):
            await status_msg.edit_text("جاري الإرسال... 🚀")
            with open(file_path, "rb") as video:
                await update.message.reply_video(
                    video=video,
                    caption="تم التحميل بواسطة بوت Social Do ✅\n@QQLLLQQQ"
                )
            await status_msg.delete()
        else:
            await status_msg.edit_text(
                "تعذر تحميل الفيديو. قد يكون حجمه أكبر من 50 ميجا أو الرابط خاص."
            )

    except Exception as e:
        logging.error(f"Error: {e}")
        await status_msg.edit_text(
            "تعذر إتمام التحميل حالياً. تأكد أن الرابط صحيح وعام (غير خاص)، وقد تكون هناك قيود مؤقتة من المنصة."
        )

    finally:
        if os.path.exists(file_path):
            os.remove(file_path)
        if cookie_file and os.path.exists(cookie_file):
            os.remove(cookie_file)


def main():
    threading.Thread(target=run_health_server, daemon=True).start()
    app = (
        Application.builder()
        .token(TOKEN)
        .read_timeout(30)
        .write_timeout(30)
        .connect_timeout(30)
        .pool_timeout(30)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, download_video))
    print("البوت يعمل الآن...")
    app.run_polling()


if __name__ == "__main__":
    main()
