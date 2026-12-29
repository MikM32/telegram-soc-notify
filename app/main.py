"""Punto de entrada: arranca el bot, el ciclo RSS y el dashboard."""
import asyncio
import logging
import threading
import time

from waitress import serve

from . import config, db, rss
from .bot import build_application
from .dashboard import app as dashboard_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger("main")


def run_bot():
    application = build_application()
    asyncio.run(application.run_polling())


def run_rss_loop():
    time.sleep(15)  # margen inicial para que el bot termine de arrancar
    while True:
        try:
            rss.check_all_feeds()
        except Exception as exc:
            logger.exception("Error en el ciclo RSS: %s", exc)
        time.sleep(config.RSS_CHECK_INTERVAL)


def main():
    db.init_db()

    if not config.TELEGRAM_BOT_TOKEN:
        logger.error("Falta TELEGRAM_BOT_TOKEN. Revisa la configuración.")
        raise SystemExit(1)
    if not config.DASHBOARD_PASSWORD:
        logger.warning("DASHBOARD_PASSWORD está vacío: el dashboard queda sin acceso (no se podrá iniciar sesión).")
    if not config.SECRET_KEY:
        logger.warning("SECRET_KEY no definido: las sesiones se invalidarán al reiniciar.")

    threading.Thread(target=run_bot, name="telegram-bot", daemon=True).start()
    threading.Thread(target=run_rss_loop, name="rss-loop", daemon=True).start()

    logger.info("Bot de Telegram y ciclo RSS iniciados.")
    logger.info("Dashboard escuchando en http://%s:%s", config.HOST, config.PORT)
    serve(dashboard_app, host=config.HOST, port=config.PORT, threads=8)


if __name__ == "__main__":
    main()
