"""Bot de Telegram: solo recibe comandos. Los avisos los envía el ciclo RSS."""
import asyncio
import html as html_mod
import logging

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

from . import config, db, rss

logger = logging.getLogger("bot")


def _authorized(chat_id: int) -> bool:
    return any(str(c["chat_id"]) == str(chat_id) for c in db.list_chat_ids(enabled_only=True))


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Este bot te avisa cuando llegan publicaciones nuevas de los feeds RSS del SOC.\n\n"
        f"Tu Chat ID es <code>{update.effective_chat.id}</code>.\n"
        "Agrégalo en el dashboard para empezar a recibir los avisos."
    )
    await update.message.reply_text(text, parse_mode="HTML")


async def cmd_chatid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Tu Chat ID es <code>{update.effective_chat.id}</code>.", parse_mode="HTML"
    )


async def cmd_feeds(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update.effective_chat.id):
        await update.message.reply_text("No tienes permisos para usar este comando.")
        return

    feeds = db.list_feeds()
    if not feeds:
        await update.message.reply_text("Todavía no hay feeds configurados.")
        return

    lines = []
    for f in feeds:
        estado = "Activo" if f["enabled"] else "Pausado"
        label = f["name"] or f["url"]
        if f["error"]:
            lines.append(f"{estado}: <b>{html_mod.escape(label)}</b> (error: {html_mod.escape(f['error'][:60])})")
        else:
            lines.append(f"{estado}: <b>{html_mod.escape(label)}</b>")

    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def cmd_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _authorized(update.effective_chat.id):
        await update.message.reply_text("No tienes permisos para usar este comando.")
        return

    sent = await asyncio.to_thread(rss.check_all_feeds)
    if sent:
        await update.message.reply_text(f"Revisión lista. Se enviaron {sent} avisos nuevos.")
    else:
        await update.message.reply_text("Revisión lista, sin avisos nuevos.")


def build_application():
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN no configurado")

    application = ApplicationBuilder().token(config.TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("chatid", cmd_chatid))
    application.add_handler(CommandHandler("feeds", cmd_feeds))
    application.add_handler(CommandHandler("check", cmd_check))
    return application
