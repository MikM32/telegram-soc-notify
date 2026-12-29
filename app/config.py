"""Configuración central leída desde variables de entorno (.env)."""
import os
import secrets

from dotenv import load_dotenv

load_dotenv()


def _as_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _as_int(name: str, default: int) -> int:
    value = os.getenv(name)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

# IDs de chat (separados por comas) usados para sembrar la BD en el primer arranque.
# Después se gestionan desde el dashboard.
TELEGRAM_CHAT_IDS = [c.strip() for c in os.getenv("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]

# --- Dashboard ---
DASHBOARD_USERNAME = os.getenv("DASHBOARD_USERNAME", "admin").strip()
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")

# Clave para firmar la sesión del dashboard. Si no se define, se genera una
# efímera (las sesiones se invalidan al reiniciar). Define una fija en producción.
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)

# --- Aplicación ---
RSS_CHECK_INTERVAL = _as_int("RSS_CHECK_INTERVAL_SECONDS", 300)
DB_PATH = os.getenv("DB_PATH", "data/telegram_soc_notify.db")
HOST = os.getenv("HOST", "0.0.0.0")
PORT = _as_int("PORT", 8009)
# Hilos del servidor web (menos hilos = menos memoria; suficiente para tráfico bajo).
DASHBOARD_THREADS = _as_int("DASHBOARD_THREADS", 4)
# Poner en true SOLO si accedes al dashboard por HTTPS. Si entras por HTTP
# (IP/puerto directo o red local) el navegador descartaría la cookie "Secure"
# y el login no guardaría sesión, rebotando al formulario.
SESSION_COOKIE_SECURE = _as_bool("SESSION_COOKIE_SECURE", False)

USER_AGENT = os.getenv("USER_AGENT", "telegram-soc-notify/1.0 (rss-avisos)")
REQUEST_TIMEOUT = _as_int("REQUEST_TIMEOUT", 20)
