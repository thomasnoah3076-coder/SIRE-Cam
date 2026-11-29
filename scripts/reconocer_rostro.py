#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reconocimiento facial y seguimiento de una persona concreta.

Detecta caras (YuNet), las identifica contra los rostros registrados con
registrar_rostro.py (SFace) y dibuja el nombre sobre cada cara. La torreta
sigue SOLO a la persona elegida; si no aparece, la torreta no se mueve.

Uso:
    python3 reconocer_rostro.py                      # sigue a la primera persona registrada
    python3 reconocer_rostro.py Thomas               # sigue a Thomas
    python3 reconocer_rostro.py --listar            # ver personas registradas

Teclas: [q] salir  [r] imprimir registro de identificaciones en consola
Las demás teclas cambian el objetivo si coinciden con la inicial de alguien.
"""
import argparse
import os
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from torreta_serial import abrir_torreta

BASE = Path(__file__).resolve().parent.parent  # raíz del proyecto
DIR_ROSTROS = BASE / "rostros"
MODELO_YUNET = BASE / "modelos" / "face_detection_yunet_2023mar.onnx"
MODELO_SFACE = BASE / "modelos" / "face_recognition_sface_2021dec.onnx"

SIMILITUD_MIN = 0.55      # umbral de identificación: propia persona 0.7-0.85, entre personas ~0.4
CONFIRMACIONES = 3        # detecciones seguidas iguales para creer un cambio de nombre
MARGEN = 30               # píxeles de separación del texto

# Control de la torreta (igual que seg_ros.py)
ZONA_MUERTA = 30
GANANCIA = 0.03
PASO_MAX = 3
INTERVALO_ORDENES = 0.1


def paso_proporcional(error):
    return min(PASO_MAX, max(1, round(abs(error) * GANANCIA)))


def conectar_camara(url, reintentos=10):
    for intento in range(reintentos):
        try:
            return urllib.request.urlopen(url, timeout=10)
        except Exception as e:
            print(f"Cámara no disponible ({e}), reintento {intento + 1}...", flush=True)
            time.sleep(1.5)
    sys.exit("ERROR: la cámara no responde. Comprueba su alimentación y la URL.")


def cerrar_camara(stream):
    try:
        stream.close()
    except Exception:
        pass
    time.sleep(1)


def cargar_registrados():
    """Devuelve {nombre: embeddings(np.array[N,512])}."""
    registrados = {}
    for ruta in sorted(DIR_ROSTROS.glob("*.npy")):
        datos = np.load(ruta)
        registrados[ruta.stem] = datos.reshape(len(datos), -1)
    return registrados


def main():
    parser = argparse.ArgumentParser(description="Reconocimiento facial con seguimiento de torreta.")
    parser.add_argument("objetivo", nargs="?", help="Persona a seguir (por defecto: la primera registrada)")
    parser.add_argument("--camara",
                        default=os.environ.get("CAMARA_URL", "http://192.168.101.20:81/stream"))
    parser.add_argument("--puerto", default=os.environ.get("PUERTO_ESP32"))
    parser.add_argument("--listar", action="store_true", help="Lista las personas registradas")
    args = parser.parse_args()

    if not MODELO_YUNET.exists() or not MODELO_SFACE.exists():
        sys.exit("ERROR: faltan los modelos en modelos/. Ejecuta de nuevo la instalación.")

    registrados = cargar_registrados()
    if not registrados:
        sys.exit("ERROR: no hay nadie registrado. Usa primero:  python3 registrar_rostro.py <Nombre>")

    if args.listar:
        print("Personas registradas:", ", ".join(registrados))
        return

    objetivo = args.objetivo or next(iter(registrados))
    if objetivo not in registrados:
        print(f"AVISO: '{objetivo}' no está registrado. Registrados: {', '.join(registrados)}")
        objetivo = next(iter(registrados))
        print(f"Siguiendo por defecto a: {objetivo}")

    # Una matriz con todos los embeddings y la lista paralela de nombres
    nombres = []
    filas = []
    for nombre, embeddings in registrados.items():
        nombres += [nombre] * len(embeddings)
        filas.append(embeddings)
    biblio = np.vstack(filas).astype(np.float32)
    normas_biblio = np.linalg.norm(biblio, axis=1)

    det = cv2.FaceDetectorYN.create(str(MODELO_YUNET), "", (320, 240), 0.6, 0.3, 5000)
    rec = cv2.FaceRecognizerSF.create(str(MODELO_SFACE), "")

    esp32 = abrir_torreta(args.puerto, "reconocer_rostro.py")
    esp32.timeout = 1

    ang_x, ang_y = 90, 90
    esp32.write(f"{ang_x},{ang_y}\n".encode())
    time.sleep(0.5)

    print(f"\nRegistrados: {', '.join(registrados)}. Objetivo: {objetivo}")
    print("La ventana muestra el nombre de cada cara. [q] para salir.\n")

    stream = conectar_camara(args.camara)
    buf = b""
    ultima_orden = 0.0
    nombres_actuales = {}    # nombre "pendiente" -> confirmaciones seguidas
    estables = {}            # nombre confirmado y estable

    try:
        while True:
            try:
                buf += stream.read1(65536)
                b = buf.rfind(b"\xff\xd9")
                a = buf.rfind(b"\xff\xd8", 0, b) if b != -1 else -1
                if a == -1:
                    continue
                jpg, buf = buf[a:b + 2], buf[b + 2:]
                frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue

                alto, ancho = frame.shape[:2]
                det.setInputSize((ancho, alto))
                caras = det.detect(frame)[1]

                objetivo_vista = None
                vista = frame.copy()
                cv2.putText(vista, f"Objetivo: {objetivo}", (10, 25),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)

                if caras is not None:
                    # Identifica cada cara contra toda la biblioteca (coseno, como SFace).
                    # NOTA: cv2.FaceRecognizerSF.match() da valores sin sentido / crashea
                    # en OpenCV 4.14 con Python 3.14; la similitud se calcula con NumPy
                    # (matemáticamente equivalente al FR_COSINE de SFace).
                    datos_caras = []
                    for cara in caras:
                        emb = rec.feature(rec.alignCrop(frame, cara)).ravel().astype(np.float32)
                        norma = max(float(np.linalg.norm(emb)), 1e-6)
                        similitudes = biblio @ emb / (normas_biblio * norma)
                        mejor = int(np.argmax(similitudes))
                        nombre = nombres[mejor] if similitudes[mejor] >= SIMILITUD_MIN else "Desconocido"
                        datos_caras.append((cara, nombre, float(similitudes[mejor])))
                        x, y, w, h = cara[:4].astype(int)
                        color = (0, 0, 255) if nombre == "Desconocido" else (0, 255, 0)
                        if nombre == objetivo:
                            color = (0, 255, 255)
                            objetivo_vista = (int(x + w / 2), int(y + h / 2))
                        cv2.rectangle(vista, (x, y), (x + w, y + h), color, 2)
                        cv2.putText(vista, f"{nombre} {similitudes[mejor]:.2f}",
                                    (x, max(MARGEN, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

                    # Confirma nombres tras varias detecciones seguidas (evita saltos)
                    vistos = [n for _, n, _ in datos_caras if n != "Desconocido"]
                    pendientes = {}
                    for n in set(vistos):
                        pendientes[n] = nombres_actuales.get(n, 0) + 1
                    nombres_actuales = {n: c for n, c in pendientes.items() if c < CONFIRMACIONES}
                    for n, c in pendientes.items():
                        if c >= CONFIRMACIONES and estables.get(n) != c:
                            estables[n] = c
                            print(f"[{time.strftime('%H:%M:%S')}] Confirmado en vista: {n}", flush=True)

                # --- MOVIMIENTO: solo si el objetivo está a la vista ---
                if objetivo_vista is not None:
                    ex = objetivo_vista[0] - ancho // 2
                    ey = objetivo_vista[1] - alto // 2
                    if time.time() - ultima_orden >= INTERVALO_ORDENES:
                        mov = False
                        if abs(ex) > ZONA_MUERTA:
                            ang_x += -paso_proporcional(ex) if ex > 0 else paso_proporcional(ex)
                            mov = True
                        if abs(ey) > ZONA_MUERTA:
                            ang_y += paso_proporcional(ey) if ey > 0 else -paso_proporcional(ey)
                            mov = True
                        if mov:
                            ang_x = max(10, min(170, ang_x))
                            ang_y = max(20, min(160, ang_y))
                            esp32.write(f"{ang_x},{ang_y}\n".encode())
                            ultima_orden = time.time()
                    cv2.circle(vista, (ancho // 2, alto // 2), ZONA_MUERTA, (255, 255, 0), 1)

                cv2.imshow("Reconocimiento facial - ESP32", vista)
                tecla = cv2.waitKey(1) & 0xFF
                if tecla == ord("q"):
                    break
                elif tecla == ord("r"):
                    print("Estables ahora:", dict(estables) or "ninguno", flush=True)
                elif tecla:
                    tecla_char = chr(tecla).upper()
                    for n in registrados:
                        if n.upper().startswith(tecla_char):
                            objetivo = n
                            print(f"Nuevo objetivo: {n}", flush=True)
                            break

            except Exception as e:
                print(f"Error de lectura ({e}), reconectando...", flush=True)
                cerrar_camara(stream)
                stream = conectar_camara(args.camara)
                buf = b""

    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario.")

    # --- CIERRE LIMPIO ---
    try:
        cerrar_camara(stream)
    except Exception:
        pass
    try:
        esp32.write(b"90,90\n")
        time.sleep(0.3)
        esp32.close()
    except Exception:
        pass
    cv2.destroyAllWindows()
    print("Torreta centrada. Hasta luego.")


if __name__ == "__main__":
    main()