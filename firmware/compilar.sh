#!/usr/bin/env bash
# Compila y, opcionalmente, graba los sketches de SIRE-Cam.
#
# Arduino exige que la carpeta se llame igual que el archivo .ino. El
# repositorio agrupa las variantes por red, así que este script copia el
# sketch a una carpeta temporal con el nombre correcto y compila desde ahí.
#
# Uso:
#   ./firmware/compilar.sh torreta
#   ./firmware/compilar.sh torreta --subir --puerto /dev/ttyUSB0
#   ./firmware/compilar.sh camara
#   ./firmware/compilar.sh camara iphone --subir --puerto /dev/ttyUSB1
#   ./firmware/compilar.sh camara s3_goouuu --subir --puerto /dev/ttyUSB1
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
FQBN_TORRETA="esp32:esp32:esp32"
FQBN_CAMARA="esp32:esp32:esp32cam:PartitionScheme=huge_app"
BASE="$(mktemp -d)"
trap 'rm -rf "$BASE"' EXIT

uso() {
    sed -n '8,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
}

if ! command -v arduino-cli >/dev/null 2>&1; then
    echo "Falta arduino-cli. Instálalo y añade el core ESP32 (ver GUIA.md)."
    exit 1
fi

[ $# -ge 1 ] || uso
TIPO="$1"
shift

case "$TIPO" in
    torreta)
        ORIGEN="$RAIZ/firmware/turret/esp32"
        NOMBRE="torreta_ESP32"
        FQBN="$FQBN_TORRETA"
        OPCIONES=(--libraries "$RAIZ/firmware/turret/libraries")
        ;;
    camara)
        VARIANTE="default"
        if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then
            VARIANTE="$1"
            shift
        fi
        ORIGEN="$RAIZ/firmware/camera/$VARIANTE"
        if [ ! -d "$ORIGEN" ]; then
            echo "No existe la variante de cámara: $VARIANTE"
            echo "Disponibles: $(ls "$RAIZ/firmware/camera" | tr '\n' ' ')"
            exit 1
        fi
        NOMBRE="CameraWebServer"
        FQBN="$FQBN_CAMARA"
        # Cada variante puede fijar su propia placa en fqbn.txt.
        if [ -f "$ORIGEN/fqbn.txt" ]; then
            FQBN="$(tr -d '\r\n' < "$ORIGEN/fqbn.txt")"
        fi
        OPCIONES=()
        ;;
    *)
        uso
        ;;
esac

SUBIR=0
PUERTO=""
while [ $# -gt 0 ]; do
    case "$1" in
        --subir) SUBIR=1; shift ;;
        --puerto)
            [ $# -ge 2 ] || uso
            PUERTO="$2"
            shift 2
            ;;
        *) uso ;;
    esac
done

DESTINO="$BASE/$NOMBRE"
if [ -d "$ORIGEN/CameraWebServer" ]; then
    # Variante organizada como exige Arduino: solo se copia el sketch.
    cp -r "$ORIGEN/CameraWebServer" "$DESTINO"
else
    cp -r "$ORIGEN" "$DESTINO"
fi

echo "Compilando $NOMBRE..."
arduino-cli compile --fqbn "$FQBN" ${OPCIONES[@]+"${OPCIONES[@]}"} "$DESTINO"

if [ "$SUBIR" = 1 ]; then
    if [ -z "$PUERTO" ]; then
        echo "Falta --puerto para grabar."
        exit 1
    fi
    echo "Grabando en $PUERTO..."
    arduino-cli upload -p "$PUERTO" --fqbn "$FQBN" "$DESTINO"
    echo "Listo."
fi
