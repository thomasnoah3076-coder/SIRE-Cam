#!/usr/bin/env bash
# Arranca el panel local y localiza la ESP32-CAM en la red actual.
# Uso: ./iniciar.sh
#      CAMARA_URL=http://<ip>:81/stream ./iniciar.sh
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
    echo "No existe .venv. Créalo con:"
    echo "  python3 -m venv .venv"
    echo "  .venv/bin/pip install -r requirements.txt"
    exit 1
fi

if [ -z "${CAMARA_URL:-}" ]; then
    echo "Buscando la ESP32-CAM en la red..."
    if CAMARA_URL="$("$PY" web/detectar_camara.py)"; then
        export CAMARA_URL
    else
        echo "Aviso: el panel arranca sin cámara y se reconectará sola."
    fi
fi

echo "Cámara: ${CAMARA_URL:-sin configurar}"
echo "Panel:  http://127.0.0.1:5000"
exec "$PY" web/app.py
