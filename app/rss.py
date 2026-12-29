"""Obtención de feeds RSS, detección de items nuevos y generación de avisos."""
import hashlib
import html as html_mod
import logging
import re
import time

import feedparser
import requests

from . import config, db
from .notify import send_message

logger = logging.getLogger("rss")

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text):
    text = _TAG_RE.sub(" ", text or "")
    return html_mod.unescape(text).strip()


def _esc(text):
    return html_mod.escape(str(text or ""))


def _fmt_date(entry):
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return time.strftime("%Y-%m-%d %H:%M:%S UTC", parsed)
            except Exception:
                pass
    return entry.get("published") or entry.get("updated") or ""


def _item_key(entry):
    """Identificador estable para deduplicar items de un feed."""
    if entry.get("id"):
        return "id:" + str(entry["id"])
    if entry.get("link"):
        return "link:" + str(entry["link"])
    raw = "|".join(
        str(entry.get(k, "")) for k in ("title", "link", "published", "updated")
    )
    return "hash:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _fetch(url, etag=None, modified=None):
    headers = {
        "User-Agent": config.USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    }
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified

    resp = requests.get(url, headers=headers, timeout=config.REQUEST_TIMEOUT, allow_redirects=True)
    if resp.status_code == 304:
        return None, None, None  # no modificado

    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"RSS no válido: {getattr(parsed, 'bozo_exception', 'error desconocido')}")

    return parsed, resp.headers.get("ETag"), resp.headers.get("Last-Modified")


def check_feed(feed):
    """Revisa un feed y devuelve una lista de (entry, feed_name) nuevos."""
    feed_id = feed["id"]
    url = feed["url"]
    name = feed.get("name") or url
    first_check = feed.get("last_checked_at") is None

    try:
        parsed, etag, modified = _fetch(url, feed.get("etag"), feed.get("modified"))
        if parsed is None:
            # 304 Not Modified
            db.update_feed_state(feed_id, error=None)
            return []

        new_entries = []
        for entry in parsed.entries:
            key = _item_key(entry)
            if first_check:
                # En la primera revisión no avisamos: solo marcamos lo existente como visto.
                db.mark_seen(feed_id, key)
                continue
            if not db.is_seen(feed_id, key):
                db.mark_seen(feed_id, key)
                new_entries.append(entry)

        db.update_feed_state(feed_id, etag=etag, modified=modified, error=None)
        db.prune_seen(feed_id)
        return [(entry, name) for entry in new_entries]

    except Exception as exc:
        logger.warning("Error en feed %s: %s", url, exc)
        db.update_feed_state(feed_id, error=str(exc))
        return []


def format_item(entry, feed_name):
    title = entry.get("title") or "(sin título)"
    link = entry.get("link") or ""
    summary = _strip_html(entry.get("summary") or entry.get("description") or "")[:500]
    date = _fmt_date(entry)

    lines = [f"<b>{_esc(feed_name)}</b>", ""]
    if link:
        lines.append(f'<a href="{_esc(link)}">{_esc(title)}</a>')
    else:
        lines.append(f"<b>{_esc(title)}</b>")
    if summary:
        lines.append("")
        lines.append(_esc(summary))
    if date:
        lines.append("")
        lines.append(f"Fecha: {_esc(date)}")
    return "\n".join(lines)


def check_all_feeds():
    """Revisa todos los feeds habilitados y envía los avisos nuevos por Telegram."""
    feeds = db.list_feeds(enabled_only=True)
    if not feeds:
        return 0

    destinations = db.list_destinations(enabled_only=True)
    if not destinations:
        logger.warning("No hay destinos de Telegram configurados para recibir avisos.")

    sent = 0
    for feed in feeds:
        for entry, feed_name in check_feed(feed):
            text = format_item(entry, feed_name)[:4096]
            for dest in destinations:
                try:
                    send_message(dest["chat_id"], text, thread_id=dest.get("thread_id"))
                    sent += 1
                except Exception as exc:
                    logger.warning(
                        "No se pudo enviar a %s (hilo %s): %s",
                        dest["chat_id"],
                        dest.get("thread_id"),
                        exc,
                    )
    return sent


def send_test_message():
    """Envía un mensaje de prueba a todos los destinos habilitados."""
    destinations = db.list_destinations(enabled_only=True)
    if not destinations:
        return 0, ["No hay destinos habilitados."]

    text = (
        "Esto es un mensaje de prueba de SOC Notify para confirmar que los avisos "
        "llegan a este supergrupo e hilo."
    )
    sent = 0
    errors = []
    for dest in destinations:
        label = str(dest["chat_id"])
        if dest.get("thread_id") is not None:
            label += f" (hilo {dest['thread_id']})"
        try:
            send_message(dest["chat_id"], text, thread_id=dest.get("thread_id"))
            sent += 1
        except Exception as exc:
            errors.append(f"{label}: {exc}")
    return sent, errors
