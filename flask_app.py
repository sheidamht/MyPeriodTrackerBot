"""Webhook entry point for PythonAnywhere free hosting.
Set BOT_TOKEN in the WSGI file, then set the Telegram webhook to
https://<username>.pythonanywhere.com/<BOT_TOKEN>
"""
import asyncio
import os

from flask import Flask, request
from telegram import Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          MessageHandler, filters)

from bot import on_button, on_text, set_cycle, set_plen, start

TOKEN = os.environ["BOT_TOKEN"]
app = Flask(__name__)
tg_app = Application.builder().token(TOKEN).build()
tg_app.add_handler(CommandHandler("start", start))
tg_app.add_handler(CommandHandler("cycle", set_cycle))
tg_app.add_handler(CommandHandler("plen", set_plen))
tg_app.add_handler(CallbackQueryHandler(on_button))
tg_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
_initialized = False


@app.route(f"/{TOKEN}", methods=["POST"])
def webhook():
    global _initialized
    update = Update.de_json(request.get_json(force=True), tg_app.bot)

    async def handle():
        global _initialized
        if not _initialized:
            await tg_app.initialize()
            _initialized = True
        await tg_app.process_update(update)

    asyncio.run(handle())
    return "ok"


@app.route("/")
def index():
    return "My Period bot is running 🌸"
