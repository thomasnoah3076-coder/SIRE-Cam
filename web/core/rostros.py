"""Detección (YuNet) y reconocimiento (SFace) de rostros + biblioteca de personas.

Reglas del proyecto aplicadas:
- NO se usa cv2.FaceRecognizerSF.match(): crashea en OpenCV 4.14 + Python 3.14.
  La similitud se calcula con NumPy (coseno), matemáticamente equivalente.
- Los embeddings de SFace son de 128 valores (normal en esta versión).
- Umbral de coincidencia: 0.55 (medido con las personas reales del proyecto:
  la propia persona da 0.70-0.90 de cerca y entre personas distintas ~0.40).
"""
import threading
from pathlib import Path

import cv2
import numpy as np

BASE = Path(__file__).resolve().parents[2]      # raíz del proyecto
DIR_ROSTROS = BASE / "rostros"
MODELO_YUNET = BASE / "modelos" / "face_detection_yunet_2023mar.onnx"
MODELO_SFACE = BASE / "modelos" / "face_recognition_sface_2021dec.onnx"

SIMILITUD_MIN = 0.55       # coincidencia clara
SIMILITUD_MIN_LEJOS = 0.45 # aceptable si además se saca margen a la 2ª persona
MARGEN_SEGUNDO = 0.10      # ventaja mínima sobre la segunda persona distinta
MAX_ROSTROS = 5
SCORE_CALIDAD = 0.80        # calidad mínima de detección (registro)
MARGEN_MINIATURA = 20       # píxeles extra alrededor de la cara en la miniatura


class MotorRostros:
    def __init__(self):
        self._lock = threading.Lock()
        self._detector = cv2.FaceDetectorYN.create(
            str(MODELO_YUNET), "", (320, 240), 0.6, 0.3, 5000)
        self._reconocedor = cv2.FaceRecognizerSF.create(str(MODELO_SFACE), "")
        self._biblio = {}          # nombre -> array(N,128) float32
        self._nombres = []         # nombre por fila de la matriz
        self._matriz = None        # array(M,128) normalizada
        self.recargar()

    # --------------------------------------------------------- biblioteca
    def recargar(self):
        """Reconstruye la biblioteca desde rostros/*.npy (fuente de verdad)."""
        with self._lock:
            biblio, nombres, filas = {}, [], []
            for ruta in sorted(DIR_ROSTROS.glob("*.npy")):
                datos = np.load(ruta).astype(np.float32)
                datos = datos.reshape(len(datos), -1)
                biblio[ruta.stem] = datos
                nombres += [ruta.stem] * len(datos)
                filas.append(datos)
            self._biblio = biblio
            self._nombres = nombres
            if filas:
                self._matriz = np.vstack(filas)
                self._matriz = self._matriz / np.maximum(
                    np.linalg.norm(self._matriz, axis=1, keepdims=True), 1e-6)
            else:
                self._matriz = None
        return list(biblio)

    @property
    def personas(self):
        with self._lock:
            return list(self._biblio)

    @property
    def capturas_de(self):
        with self._lock:
            return {n: len(d) for n, d in self._biblio.items()}

    # ----------------------------------------------------------- pipeline
    def detectar(self, frame):
        """Caras YuNet del fotograma. Devuelve array o None."""
        alto, ancho = frame.shape[:2]
        self._detector.setInputSize((ancho, alto))
        return self._detector.detect(frame)[1]

    def embedding(self, frame, cara):
        emb = self._reconocedor.feature(self._reconocedor.alignCrop(frame, cara))
        return emb.ravel().astype(np.float32)

    def identificar(self, emb):
        """Mejor coincidencia contra la biblioteca.

        Devuelve (nombre, similitud); nombre="" si no es fiable.
        Se compara por persona (la mejor de sus 25 muestras), y se acepta:
        - similitud >= SIMILITUD_MIN, o
        - similitud >= SIMILITUD_MIN_LEJOS con MARGEN_SEGUNDO sobre la
          siguiente persona distinta (reconocer de lejos sin confundir).
        """
        with self._lock:
            if self._matriz is None:
                return "", 0.0
            emb = emb / max(float(np.linalg.norm(emb)), 1e-6)
            similitudes = self._matriz @ emb
            mejor_por_persona = {}
            for i, nombre in enumerate(self._nombres):
                s = float(similitudes[i])
                if s > mejor_por_persona.get(nombre, -1.0):
                    mejor_por_persona[nombre] = s
        ranking = sorted(mejor_por_persona.items(), key=lambda kv: kv[1], reverse=True)
        if not ranking:
            return "", 0.0
        nombre, sim = ranking[0]
        segundo = ranking[1][1] if len(ranking) > 1 else 0.0
        if sim >= SIMILITUD_MIN or (sim >= SIMILITUD_MIN_LEJOS
                                    and sim - segundo >= MARGEN_SEGUNDO):
            return nombre, sim
        return "", sim

    @staticmethod
    def miniatura(frame, cara, ruta):
        """Guarda el recorte de la cara como miniatura jpg."""
        alto, ancho = frame.shape[:2]
        x, y, w, h = cara[:4].astype(int)
        x0, y0 = max(0, x - MARGEN_MINIATURA), max(0, y - MARGEN_MINIATURA)
        x1 = min(ancho, x + w + MARGEN_MINIATURA)
        y1 = min(alto, y + h + MARGEN_MINIATURA)
        cv2.imwrite(str(ruta), frame[y0:y1, x0:x1])