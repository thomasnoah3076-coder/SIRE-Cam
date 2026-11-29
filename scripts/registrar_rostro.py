#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Registra rostros para el reconocimiento facial.

Para cada persona toma N capturas de la ESP32-CAM (mira la cámara desde
distintos ángulos mientras se graban) y guarda sus "embeddings" (huellas
numéricas de la cara) en rostros/<nombre>.npy. Después los usa
reconocer_rostro.py para poner nombres y seguir a una persona concreta.

Uso:
    python3 registrar_rostro.py <Nombre>
    python3 registrar_rostro.py <Nombre> --puerto /dev/ttyUSB0 --camara http://192.168.101.20:81/stream

Ejemplos:
    python3 registrar_rostro.py Thomas
    python3 registrar_rostro.py Ana --capturas 30
    python3 registrar_rostro.py --listar          # ver personas ya registradas
    python3 registrar_rostro.py --borrar Ana      # eliminar a una persona
"""
import argparse
import os
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent.parent  # raíz del proyecto
DIR_ROSTROS = BASE / "rostros"
MODELO_YUNET = BASE / "modelos" / "face_detection_yunet_2023mar.onnx"
MODELO_SFACE = BASE / "modelos" / "face_recognition_sface_2021dec.onnx"

CAPTURAS = 25          # capturas por persona
PAUSA_ENTRE = 0.15     # segundos entre capturas (deja mover la cabeza)
SCORE_MIN = 0.80        # calidad mínima de detección para aceptar una captura
MARGEN = 20            # píxeles extra alrededor de la cara al guardar la muestra


def conectar_camara(url, reintentos=10):
    for intento in range(reintentos):
        try:
            return urllib.request.urlopen(url, timeout=10)
        except Exception as e:
            print(f"Cámara no disponible ({e}), reintento {intento + 1}...", flush=True)
            time.sleep(1.5)
    sys.exit("ERROR: la cámara no responde. Comprueba su alimentación y la URL.")


def leer_frame(stream, buf=b""):
    """Lee el siguiente JPEG completo del stream. Devuelve (frame, buf) o (None, buf)."""
    while True:
        buf += stream.read1(65536)
        b = buf.rfind(b"\xff\xd9")
        a = buf.rfind(b"\xff\xd8", 0, b) if b != -1 else -1
        if a != -1 and b != -1:
            jpg, buf = buf[a:b + 2], buf[b + 2:]
            frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            return frame, buf


def main():
    parser = argparse.ArgumentParser(description="Registra rostros para el reconocimiento facial.")
    parser.add_argument("nombre", nargs="?", help="Nombre de la persona a registrar")
    parser.add_argument("--capturas", type=int, default=CAPTURAS,
                        help=f"Capturas a tomar (por defecto {CAPTURAS})")
    parser.add_argument("--camara",
                        default=os.environ.get("CAMARA_URL", "http://192.168.101.20:81/stream"))
    parser.add_argument("--listar", action="store_true", help="Lista las personas registradas")
    parser.add_argument("--borrar", metavar="NOMBRE", help="Elimina a una persona registrada")
    args = parser.parse_args()

    DIR_ROSTROS.mkdir(exist_ok=True)

    if args.listar:
        registradas = sorted(p.stem for p in DIR_ROSTROS.glob("*.npy"))
        print("Personas registradas:", ", ".join(registradas) if registradas else "(ninguna)")
        return

    if args.borrar:
        ruta = DIR_ROSTROS / f"{args.borrar}.npy"
        if ruta.exists():
            ruta.unlink()
            print(f"Eliminado: {args.borrar}")
        else:
            print(f"No hay nadie registrado como {args.borrar}")
        return

    if not args.nombre:
        parser.error("Indica un nombre, o usa --listar / --borrar NOMBRE")

    det = cv2.FaceDetectorYN.create(str(MODELO_YUNET), "", (320, 240), 0.6, 0.3, 5000)
    rec = cv2.FaceRecognizerSF.create(str(MODELO_SFACE), "")

    salida = DIR_ROSTROS / f"{args.nombre}.npy"
    previas = []
    if salida.exists():
        previas = list(np.load(salida))
        print(f"{args.nombre} ya tenía {len(previas)} capturas; se añadirán las nuevas.")

    print(f"\nRegistrando a {args.nombre}: ponte frente a la cámara.")
    print("Ve girando un poco la cabeza (frente, lados, arriba/abajo) mientras se graba.")
    print("Solo se aceptan capturas con UNA cara bien visible.\n")

    stream = conectar_camara(args.camara)
    buf = b""
    guardadas = 0
    intentos = 0
    ultimas = []
    # Alarga el margen de intentos: solo cuenta los frames en los que se ve UNA cara
    while guardadas < args.capturas and intentos < args.capturas * 30:
        frame, buf = leer_frame(stream, buf)
        if frame is None:
            continue
        alto, ancho = frame.shape[:2]
        det.setInputSize((ancho, alto))
        caras = det.detect(frame)[1]
        if caras is None or len(caras) != 1:
            continue      # sin cara o con más de una: no cuenta como intento
        intentos += 1

        vista = frame.copy()
        if caras is None:
            cv2.putText(vista, "Sin cara visible", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        elif len(caras) > 1:
            cv2.putText(vista, "Mas de una cara: apartate", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        else:
            x, y, w, h = caras[0][:4]
            score = float(caras[0][14])   # score de YuNet: último valor de la fila
            if score < SCORE_MIN:
                cv2.putText(vista, "Acercate / mejor luz", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            else:
                cv2.putText(vista, f"{guardadas}/{args.capturas}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.putText(vista, f"calidad {score:.2f}", (10, 55),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1)
                if time.time() - (ultimas[-1] if ultimas else 0) >= PAUSA_ENTRE:
                    alineada = rec.alignCrop(frame, caras[0])
                    previas.append(rec.feature(alineada).astype(np.float32).ravel())
                    guardadas += 1
                    ultimas.append(time.time())
                    # Muestra de comprobación junto a los embeddings
                    margen = MARGEN
                    x0, y0 = max(0, int(x) - margen), max(0, int(y) - margen)
                    x1, y1 = min(ancho, int(x + w) + margen), min(alto, int(y + h) + margen)
                    recorte = frame[y0:y1, x0:x1]
                    muestras = DIR_ROSTROS / "muestras"
                    muestras.mkdir(exist_ok=True)
                    cv2.imwrite(str(muestras / f"{args.nombre}_{guardadas:02d}.jpg"), recorte)

        cv2.imshow(f"Registrando: {args.nombre}", vista)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            print("\nRegistro interrumpido.")
            break

    stream.close()
    cv2.destroyAllWindows()

    if guardadas:
        np.save(salida, np.array(previas))
        print(f"\nGuardado {args.nombre} con {len(previas)} capturas en {salida}")
    else:
        print("\nNo se guardó ninguna captura.")


if __name__ == "__main__":
    main()