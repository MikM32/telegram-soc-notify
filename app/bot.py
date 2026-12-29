"""Bot de Telegram: long-polling directo (sin dependencias pesadas) para comandos.

Funciona en supergrupos con hilos (topics): las respuestas se envían al mismo
hilo desde el que se escribió el comando.
"""
import html as html_mod
import logging
import time

import requests

from . import config, db, rss
from .notify import send_message

logger = logging.getLogger("bot")

API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"


def _reply(chat_id, text, thread_id=None):
    try:
        send_message(chat_id, text, thread_id=thread_id)
    except Exception as exc:
        logger.warning("No se pudo responder a %s (hilo %s): %s", chat_id, thread_id, exc)


def _authorized(chat_id):
    return any(
        str(d["chat_id"]) == str(chat_id) for d in db.list_destinations(enabled_only=True)
    )


def _chatid_text(chat_id, thread_id):
    lines = [f"Chat ID: <code>{chat_id}</code>"]
    if thread_id is not None:
        lines.append(f"Hilo (topic): <code>{thread_id}</code>")
    else:
        lines.append("Hilo (topic): ninguno (tema General del grupo)")
    return "\n".join(lines)


def _handle(update):
    msg = update.get("message") or update.get("edited_message")
    if not msg or "text" not in msg:
        return

    chat_id = msg["chat"]["id"]
    thread_id = msg.get("message_thread_id")
    text = (msg.get("text") or "").strip()
    if not text:
        return

    cmd = text.split()[0].split("@")[0].lower()

    if cmd == "/start":
        _reply(
            chat_id,
            "Este bot te avisa cuando llegan publicaciones nuevas de los feeds RSS del SOC.\n\n"
            + _chatid_text(chat_id, thread_id)
            + "\n\nAgrega el Chat ID y el hilo en el dashboard para recibir los avisos.",
            thread_id=thread_id,
        )
    elif cmd == "/chatid":
        _reply(chat_id, _chatid_text(chat_id, thread_id), thread_id=thread_id)
    elif cmd == "/feeds":
        if not _authorized(chat_id):
            _reply(chat_id, "No tienes permisos para usar este comando.", thread_id=thread_id)
            return
        feeds = db.list_feeds()
        if not feeds:
            _reply(chat_id, "Todavía no hay feeds configurados.", thread_id=thread_id)
            return
        lines = []
        for f in feeds:
            estado = "Activo" if f["enabled"] else "Pausado"
            label = f["name"] or f["url"]
            if f["error"]:
                lines.append(
                    f"{estado}: <b>{html_mod.escape(label)}</b> "
                    f"(error: {html_mod.escape(f['error'][:60])})"
                )
            else:
                lines.append(f"{estado}: <b>{html_mod.escape(label)}</b>")
        _reply(chat_id, "\n".join(lines), thread_id=thread_id)
    elif cmd == "/check":
        if not _authorized(chat_id):
            _reply(chat_id, "No tienes permisos para usar este comando.", thread_id=thread_id)
            return
        sent = rss.check_all_feeds()
        if sent:
            _reply(chat_id, f"Revisión lista. Se enviaron {sent} avisos nuevos.", thread_id=thread_id)
        else:
            _reply(chat_id, "Revisión lista, sin avisos nuevos.", thread_id=thread_id)


def run_polling():
    """Bucle de long-polling contra getUpdates."""
    offset = None
    while True:
        try:
            params = {"timeout": 30}
            if offset is not None:
                params["offset"] = offset

            resp = requests.get(f"{API}/getUpdates", params=params, timeout=60)
            data = resp.json()
            if not data.get("ok"):
                logger.warning("getUpdates falló: %s", data.get("description"))
                time.sleep(5)
                continue

            for update in data.get("result", []):
                offset = update["update_id"] + 1
                try:
                    _handle(update)
                except Exception as exc:
                    logger.exception("Error procesando update: %s", exc)

        except requests.exceptions.Timeout:
            continue  # fin del long-poll sin actualizaciones: normal
        except Exception as exc:
            logger.exception("Error en getUpdates: %s", exc)
            time.sleep(5)
