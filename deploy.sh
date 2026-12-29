#!/usr/bin/env bash
#
# Despliegue automático de telegram-soc-notify con Docker Compose.
# Uso: ./deploy.sh
#
# Qué hace:
#   1. Verifica que Docker y Docker Compose estén instalados.
#   2. Crea .env desde .env.example si no existe.
#   3. Valida que TELEGRAM_BOT_TOKEN y DASHBOARD_PASSWORD estén completos.
#   4. Genera una SECRET_KEY si falta y la guarda en .env.
#   5. Construye y levanta los contenedores, y muestra su estado.
#
set -euo pipefail

cd "$(dirname "$0")"

ENV_FILE=".env"

log()  { printf '[deploy] %s\n' "$*"; }
fail() { printf '[deploy] ERROR: %s\n' "$*" >&2; exit 1; }

# ----------------------------------------------------------- Docker / Compose
command -v docker >/dev/null 2>&1 || fail "Docker no está instalado. Instálalo antes de continuar."

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  fail "No se encontró 'docker compose' ni 'docker-compose'."
fi

# ----------------------------------------------------------------- Archivo .env
if [ ! -f "$ENV_FILE" ]; then
  if [ -f ".env.example" ]; then
    cp .env.example "$ENV_FILE"
    log "Se creó '$ENV_FILE' a partir de '.env.example'."
  else
    fail "No existe '$ENV_FILE' ni '.env.example'."
  fi
fi

# Devuelve el valor de una variable del .env (todo lo que sigue al primer '=').
get_env() {
  sed -nE "s/^[[:space:]]*${1}[[:space:]]*=[[:space:]]*//p" "$ENV_FILE" | tail -n 1
}

# ------------------------------------------------------- Variables requeridas
for key in TELEGRAM_BOT_TOKEN DASHBOARD_PASSWORD; do
  if [ -z "$(get_env "$key")" ]; then
    fail "La variable '$key' está vacía en '$ENV_FILE'. Complétala y vuelve a ejecutar."
  fi
done

# SECRET_KEY: se genera automáticamente si falta.
if [ -z "$(get_env SECRET_KEY)" ]; then
  new_key="$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  printf 'SECRET_KEY=%s\n' "$new_key" >> "$ENV_FILE"
  log "Se generó una SECRET_KEY y se guardó en '$ENV_FILE'."
fi

# -------------------------------------------------------------------- Deploy
log "Desplegando con: ${COMPOSE[*]}"
"${COMPOSE[@]}" up -d --build --remove-orphans

log "Contenedores:"
"${COMPOSE[@]}" ps

log "Listo. Dashboard en http://localhost:8009 (o la IP/dominio de tu servidor en el puerto mapeado)."
log "Para ver los logs: ${COMPOSE[*]} logs -f"
