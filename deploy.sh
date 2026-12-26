#!/usr/bin/env bash
#
# Despliegue en el VPS. Lo ejecuta el despachador (/home/ubuntu/bin/deploy.sh)
# después de traer el código nuevo. También a mano: ./deploy.sh

set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

export GUARDADO_PORT="${GUARDADO_PORT:-8790}"
BOVEDA=/home/ubuntu/apps/lab-ai/obsidian-vault
export GUARDADO_DATOS="${GUARDADO_DATOS:-$BOVEDA/Guardado}"
ANTIGUA="${GUARDADO_ANTIGUA:-/home/ubuntu/apps/datos/guardado}"

if [ ! -f secrets.env ]; then
  echo "ERROR: falta secrets.env (cópialo de secrets.env.example)." >&2
  exit 1
fi

# El mismo usuario que la bóveda, para que Syncthing pueda leer y escribir.
export GUARDADO_UID="${GUARDADO_UID:-$(stat -c %u "$BOVEDA" 2>/dev/null || echo 1000)}"

if [ ! -d "$GUARDADO_DATOS" ]; then
  padre="$(dirname "$GUARDADO_DATOS")"
  mkdir -p "$padre"
  docker run --rm --network none -v "$padre:/d" python:3.11-slim \
    install -d -o "$GUARDADO_UID" -g "$GUARDADO_UID" "/d/$(basename "$GUARDADO_DATOS")"

  # Una sola vez: lo guardado antes de vivir en la bóveda se COPIA. El original
  # no se toca.
  if [ -d "$ANTIGUA/fichas" ]; then
    echo "==> Copiando lo ya guardado desde $ANTIGUA"
    docker compose stop 2>/dev/null || true
    docker run --rm --network none --user "$GUARDADO_UID:$GUARDADO_UID" \
      -v "$ANTIGUA:/antes:ro" -v "$GUARDADO_DATOS:/ahora" python:3.11-slim sh -c '
        cp -R /antes/. /ahora/
        for f in /ahora/fichas/*.md; do
          [ -f "$f" ] && sed -i "s#!\[\[imagenes/#![[Guardado/imagenes/#g" "$f"
        done
        true'
  fi
fi

echo "==> docker compose up -d --build (uid $GUARDADO_UID)"
if ! docker compose up -d --build --remove-orphans --wait --wait-timeout 90; then
  docker compose logs --tail 30
  echo "ERROR: guardado no ha arrancado bien." >&2
  exit 1
fi
docker compose ps

estado="$(curl -fsS -m 10 "http://127.0.0.1:$GUARDADO_PORT/healthz")"
echo "OK: $estado"
