"""Envío de mensajes a Telegram a través de la API HTTP (desacoplado del bot)."""
import logging

import requests

from . import config

logger = logging.getLogger("notify")


def send_message(chat_id, text, parse_mode="HTML", disable_web_page_preview=True, thread_id=None):
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN no configurado")

    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }
    if thread_id is not None:
        payload["message_thread_id"] = thread_id
    resp = requests.post(url, json=payload, timeout=config.REQUEST_TIMEOUT)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "error de Telegram"))
    return data
