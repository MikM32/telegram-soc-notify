# telegram-soc-notify

Bot de Telegram que avisa cuando llegan publicaciones nuevas de feeds RSS, con un
dashboard web sencillo y seguro para gestionar los feeds y los chats destinatarios.

Pensado para analistas SOC: agregas URLs de feeds (blogs de herramientas, avisos de
vulnerabilidades, etc.) y los avisos llegan solos a Telegram.

## Qué hace

- Revisa periódicamente todos los feeds RSS configurados.
- Detecta publicaciones nuevas y las envía por Telegram (sin repetir las ya vistas).
- Dashboard web con login para agregar, editar, pausar y eliminar feeds.
- Gestión de los destinos de Telegram (supergrupo + hilos/topics) que reciben avisos.
- Comandos en el bot: `/start`, `/chatid`, `/feeds` y `/check`.

## Estructura

```
app/
  config.py      # lee variables de entorno
  db.py          # SQLite (feeds, destinos, dedupe de items)
  notify.py      # envía mensajes por la API de Telegram
  rss.py         # obtiene feeds y detecta items nuevos
  bot.py         # bot de Telegram (comandos)
  dashboard.py   # dashboard web (Flask)
  main.py        # arranca bot + ciclo RSS + dashboard
  templates/     # vistas del dashboard
  static/        # estilos
Dockerfile
docker-compose.yml
.env.example
```

## Requisitos

- Python 3.10+ (o Docker).
- Un token de bot de Telegram (creado con [@BotFather](https://t.me/BotFather)).
- Pensado para entornos con pocos recursos: corre bien con ~256 MB de RAM.

## Configuración

Copia `.env.example` a `.env` y completa:

| Variable | Obligatoria | Descripción |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | sí | Token del bot de Telegram. |
| `TELEGRAM_CHAT_ID` | no | ID del supergrupo (número negativo), o varios separados por comas. |
| `TELEGRAM_THREAD_IDS` | no | Hilo(s)/topic(s) del supergrupo separados por comas. Vacío = tema General. |
| `DASHBOARD_USERNAME` | no | Usuario del dashboard (por defecto `admin`). |
| `DASHBOARD_PASSWORD` | sí | Contraseña del dashboard. |
| `SECRET_KEY` | recomendada | Clave para firmar la sesión del dashboard. |
| `RSS_CHECK_INTERVAL_SECONDS` | no | Frecuencia de revisión de feeds (por defecto 300). |
| `SESSION_COOKIE_SECURE` | no | `false` por defecto. Ponlo en `true` solo si accedes por HTTPS. |

Para generar una `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## Obtener el Chat ID y el hilo (topic)

Works con supergrupos y sus hilos:

1. Agrega el bot al supergrupo y dale permisos para publicar (y de ser necesario, que
   tenga "modo privado" desactivado en BotFather para leer los comandos en grupos).
2. Escríbele `/chatid` por Telegram (en el tema General o dentro de un hilo).
3. El bot responde con el **Chat ID** (el número negativo del supergrupo) y, si estás
   dentro de un hilo, el **Hilo (topic)**.
4. Agrégalos al dashboard (o en `TELEGRAM_CHAT_ID` / `TELEGRAM_THREAD_IDS`).

> Para que el bot pueda publicar en un hilo concreto debe ser administrador del
> supergrupo o tener permiso de enviar mensajes en ese hilo.

## Ejecutar en local (sin Docker)

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env          # y completa las variables
python -m app.main
```

El dashboard queda en http://localhost:8009.

## Desplegar en Coolify (Docker Compose)

1. Sube el repo a GitHub (ya está apuntando a `git@github.com:MikM32/telegram-soc-notify.git`).
2. En Coolify: **+ New Resource** → **Docker Compose** y conecta el repositorio.
3. En **Environment Variables** define las variables de la tabla de arriba
   (mínimo `TELEGRAM_BOT_TOKEN`, `DASHBOARD_PASSWORD` y `SECRET_KEY`).
   Coolify las inyecta en el contenedor; la red la gestiona Coolify automáticamente.
4. En **Ports Exposes** usa `8009` y activa un dominio con HTTPS desde el proxy de
   Coolify. Mantén `SESSION_COOKIE_SECURE=true`.
5. Despliega. La base de datos queda persistida en el volumen `soc-notify-data`.

> Si tu versión de Compose no soporta `env_file` con `required: false`, borra el
> bloque `env_file` del `docker-compose.yml` y define todas las variables en Coolify.

### Despliegue con Docker (script automático)

```bash
./deploy.sh
```

El script crea `.env` si no existe, valida las variables obligatorias
(`TELEGRAM_BOT_TOKEN` y `DASHBOARD_PASSWORD`), genera la `SECRET_KEY` si falta y
levanta los contenedores con `docker compose up -d --build`.

Si el script no tiene permisos de ejecución, dárselos antes:

```bash
chmod +x deploy.sh
```

## Seguridad

- El dashboard exige login (usuario + contraseña) con sesión firmada por cookie.
- Cookies con `HttpOnly`, `SameSite=Lax` y `Secure` cuando hay HTTPS.
- Protección CSRF en todos los formularios.
- Comparación de credenciales en tiempo constante y límite de intentos de login.
- En producción, expón solo el puerto del dashboard detrás de un proxy con HTTPS
  (Coolify, Nginx, Caddy, etc.).
- El bot solo responde a los comandos administrativos (`/feeds`, `/check`) desde
  chats autorizados (los configurados en el dashboard).

## Notas

- Al agregar un feed nuevo, la primera revisión **no** envía avisos: solo marca las
  publicaciones existentes como vistas, para evitar un aluvión de mensajes.
- Los items se deduplican por `id`/`link` del feed y se limpian automáticamente.

## Huella ligera

- Imagen base `python:3.12-alpine` (más pequeña que `slim`).
- Sin `python-telegram-bot` ni `httpx`: el bot usa long-polling directo contra la
  API de Telegram con `requests`. Menos dependencias y menos memoria.
- Un solo proceso y un solo contenedor (bot + ciclo RSS + dashboard).
- Límite de memoria del contenedor (`256m`) y rotación de logs en el compose.
- Hilos del servidor web configurables con `DASHBOARD_THREADS` (por defecto 4).
