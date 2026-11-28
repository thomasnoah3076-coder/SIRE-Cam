"""Lector del stream MJPEG de la ESP32-CAM (único dueño de la conexión).

Reglas del proyecto aplicadas:
- Lectura con read1(65536) (no trozos pequeños).
- Del búfer se extrae siempre el ÚLTIMO JPEG completo (rfind) para evitar retraso.
- Reconexión automática con espera si la cámara se corta (se reinicia sola a veces).
"""
import threading
import time
import urllib.request

import cv2
import numpy as np


class LectorCamara:
    """Hilo que mantiene actualizado el último fotograma de la cámara."""

    def __init__(self, url):
        self.url = url
        self._lock = threading.Condition()
        self._frame = None          # último fotograma decodificado (BGR)
        self._seq = 0                # contador de fotogramas nuevos
        self._estado = "conectando"  # conectando | conectado | reconectando | sin senal
        self._instantes = []         # marcas de tiempo para el FPS
        self._parar = threading.Event()
        self._stream = None
        self._hilo = threading.Thread(target=self._bucle, name="camara", daemon=True)

    # ---------------------------------------------------------------- API
    def arrancar(self):
        self._hilo.start()

    def parar(self):
        self._parar.set()
        with self._lock:
            self._lock.notify_all()
        self._cerrar_stream()

    def ultimo(self):
        """Copia del último fotograma (o None si aún no llegó ninguno)."""
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def esperar_fotograma(self, mi_seq, timeout=2.0):
        """Bloquea hasta que haya un fotograma más nuevo que mi_seq.

        Devuelve (seq, frame) o (mi_seq, None) si se agota el tiempo.
        """
        fin = time.time() + timeout
        with self._lock:
            while self._seq <= mi_seq and not self._parar.is_set():
                restante = fin - time.time()
                if restante <= 0:
                    return mi_seq, None
                self._lock.wait(restante)
            return self._seq, (None if self._frame is None else self._frame.copy())

    @property
    def estado(self):
        with self._lock:
            return self._estado

    @property
    def fps(self):
        with self._lock:
            ahora = time.time()
            self._instantes = [t for t in self._instantes if ahora - t <= 1.0]
            return len(self._instantes)

    # ------------------------------------------------------------- bucle
    def _cerrar_stream(self):
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _conectar(self):
        for intento in range(8):
            if self._parar.is_set():
                raise RuntimeError("lector detenido")
            try:
                self._stream = urllib.request.urlopen(self.url, timeout=10)
                with self._lock:
                    self._estado = "conectado"
                return
            except Exception:
                time.sleep(1.5)
        raise RuntimeError("la cámara no responde")

    def _bucle(self):
        buf = b""
        while not self._parar.is_set():
            try:
                if self._stream is None:
                    with self._lock:
                        self._estado = "reconectando"
                    self._conectar()
                    buf = b""
                chunk = self._stream.read1(65536)
                if not chunk:
                    raise ConnectionError("stream vacío")

                buf += chunk
                # Último JPEG completo del búfer: descarta los atrasados
                fin = buf.rfind(b"\xff\xd9")
                ini = buf.rfind(b"\xff\xd8", 0, fin) if fin != -1 else -1
                if ini == -1:
                    # Protección: no acumular sin límite si no aparece imagen
                    if len(buf) > 4_000_000:
                        buf = buf[-65536:]
                    continue
                jpg, buf = buf[ini:fin + 2], buf[fin + 2:]

                frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue
                with self._lock:
                    self._frame = frame
                    self._seq += 1
                    self._estado = "conectado"
                    self._instantes.append(time.time())
                    self._lock.notify_all()

            except Exception:
                self._cerrar_stream()
                with self._lock:
                    self._estado = "reconectando"
                    self._lock.notify_all()
                time.sleep(1.0)

        self._cerrar_stream()