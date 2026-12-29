"""Bot de Telegram: long-polling directo (sin dependencias pesadas) para comandos."""
import html as html_mod
import logging
import time

import requests

from . import config, db, rss
from .notify import send_message

logger = logging.getLogger("bot")

API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"


def _reply(chat_id, text):
    try:
        send_message(chat_id, text)
    except Exception as exc:
        logger.warning("No se pudo responder a %s: %s", chat_id, exc)


def _authorized(chat_id):
    return any(str(c["chat_id"]) == str(chat_id) for c in db.list_chat_ids(enabled_only=True))


def _handle(update):
    msg = update.get("message") or update.get("edited_message")
    if not msg or "text" not in msg:
        return

    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        return

    cmd = text.split()[0].split("@")[0].lower()

    if cmd == "/start":
        _reply(
            chat_id,
            "Este bot te avisa cuando llegan publicaciones nuevas de los feeds RSS del SOC.\n\n"
            f"Tu Chat ID es <code>{chat_id}</code>.\n"
            "Agrégalo en el dashboard para empezar a recibir los avisos.",
        )
    elif cmd == "/chatid":
        _reply(chat_id, f"Tu Chat ID es <code>{chat_id}</code>.")
    elif cmd == "/feeds":
        if not _authorized(chat_id):
            _reply(chat_id, "No tienes permisos para usar este comando.")
            return
        feeds = db.list_feeds()
        if not feeds:
            _reply(chat_id, "Todavía no hay feeds configurados.")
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
        _reply(chat_id, "\n".join(lines))
    elif cmd == "/check":
        if not _authorized(chat_id):
            _reply(chat_id, "No tienes permisos para usar este comando.")
            return
        sent = rss.check_all_feeds()
        if sent:
            _reply(chat_id, f"Revisión lista. Se enviaron {sent} avisos nuevos.")
        else:
            _reply(chat_id, "Revisión lista, sin avisos nuevos.")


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
