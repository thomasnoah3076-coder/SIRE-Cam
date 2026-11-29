"""Registro de rostros desde la web: 25 capturas desde la ESP32-CAM.

Compatibilidad: guarda rostros/<nombre>.npy con el mismo formato que
scripts/registrar_rostro.py, así scripts/reconocer_rostro.py sigue funcionando.
Escritura atómica: temporal + os.replace; cancelar no deja archivos a medias.
"""
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from .rostros import (DIR_ROSTROS, MAX_ROSTROS, MotorRostros, SCORE_CALIDAD)

PATRON_NOMBRE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")
CAPTURAS = 25
ESPACIADO = 0.25          # s entre capturas
DURACION_MAX = 120         # s máximos de sesión de registro

RESPETAR = {
    "esperando": "A la espera de una cara",
    "capturando": "Capturando",
    "pausa_0": "Pausa: no hay ninguna cara",
    "pausa_varias": "Pausa: hay mas de una cara",
    "calidad": "Pausa: acercate o mejora la luz",
    "guardando": "Guardando registro",
    "completado": "Registro completado",
    "cancelado": "Registro cancelado",
    "error": "Error de registro",
}


def sanear_nombre(nombre):
    """True si el nombre es seguro (evita rutas tipo ../)."""
    return bool(PATRON_NOMBRE.match(nombre or ""))


class RegistroRostro:
    def __init__(self, camara, motor, eventos, seleccion_hook):
        self.camara = camara
        self.motor = motor
        self._eventos = eventos
        self._seleccion_hook = seleccion_hook      # callable(nombre) al terminar
        self._lock = threading.RLock()   # reentrante: estado() consulta activo con el lock tomado
        self._hilo = None
        self._cancelar = threading.Event()
        self.nombre = None
        self.capturas = 0
        self.fase = None       # texto corto para la UI (ver RESPETAR)

    # ---------------------------------------------------------------- API
    @property
    def activo(self):
        with self._lock:
            return self._hilo is not None and self._hilo.is_alive()

    def estado(self):
        with self._lock:
            return {
                "activo": self.activo,
                "nombre": self.nombre,
                "capturas": self.capturas,
                "objetivo": CAPTURAS,
                "fase": self.fase,
            }

    def iniciar(self, nombre, reemplazo=False):
        """Valida y arranca el registro. Devuelve (ok, codigo_http, mensaje)."""
        if not sanear_nombre(nombre):
            return False, 400, "Nombre no valido: solo letras, numeros, guion y guion bajo (max 24)"
        if self.activo:
            return False, 409, "Ya hay un registro en curso"
        existentes = self.motor.personas
        ruta = DIR_ROSTROS / f"{nombre}.npy"
        if ruta.exists() and not reemplazo:
            return False, 409, f"'{nombre}' ya esta registrado (marca reemplazar para sobreescribir)"
        if not ruta.exists() and len(existentes) >= MAX_ROSTROS:
            return False, 409, ("Memoria llena: hay 5 rostros registrados; "
                                "elimina uno para registrar otro")
        DIR_ROSTROS.mkdir(exist_ok=True)
        self._cancelar.clear()
        with self._lock:
            self.nombre, self.capturas, self.fase = nombre, 0, "esperando"
        self._hilo = threading.Thread(target=self._bucle, args=(nombre,), daemon=True)
        self._hilo.start()
        self._eventos.agregar(f"REGISTRO iniciado: {nombre}", "registro")
        return True, 202, f"Registrando a {nombre}"

    def cancelar(self):
        if not self.activo:
            return False, 409, "No hay registro en curso"
        self._cancelar.set()
        return True, 200, "Cancelando registro..."

    # ------------------------------------------------------------- bucle
    def _fase(self, texto):
        with self._lock:
            self.fase = texto

    def _bucle(self, nombre):
        try:
            embeddings, seq, ultima = [], 0, 0.0
            inicio = time.time()
            ruta_tmp = DIR_ROSTROS / f".tmp_{nombre}.npy"
            ruta = DIR_ROSTROS / f"{nombre}.npy"

            while self.capturas < CAPTURAS:
                if self._cancelar.is_set() or time.time() - inicio > DURACION_MAX:
                    self._fase("cancelado")
                    self._eventos.agregar(f"REGISTRO cancelado: {nombre}", "registro")
                    if ruta_tmp.exists():
                        ruta_tmp.unlink(missing_ok=True)
                    return
                seq, frame = self.camara.esperar_fotograma(seq, timeout=1.0)
                if frame is None:
                    self._fase("esperando")
                    continue
                caras = self.motor.detectar(frame)
                if caras is None or len(caras) == 0:
                    self._fase("pausa_0")
                    continue
                if len(caras) > 1:
                    self._fase("pausa_varias")
                    continue
                if float(caras[0][14]) < SCORE_CALIDAD:   # score de YuNet: último valor
                    self._fase("calidad")
                    continue
                if time.time() - ultima < ESPACIADO:
                    continue
                embeddings.append(self.motor.embedding(frame, caras[0]))
                ultima = time.time()
                with self._lock:
                    self.capturas = len(embeddings)
                self._fase("capturando")
                # miniatura con la primera captura
                if len(embeddings) == 1:
                    (DIR_ROSTROS / "muestras").mkdir(exist_ok=True)
                    self.motor.miniatura(frame, caras[0],
                                         DIR_ROSTROS / "muestras" / f"{nombre}_01.jpg")

            # --- escritura atómica ---
            self._fase("guardando")
            np.save(str(ruta_tmp), np.array(embeddings, dtype=np.float32))
            os.replace(ruta_tmp, ruta)
            self.motor.recargar()
            with self._lock:
                self.fase = "completado"
            self._eventos.agregar(
                f"REGISTRO completado: {nombre} ({len(embeddings)} capturas)", "registro")
            self._seleccion_hook(nombre)
        except Exception as e:
            with self._lock:
                self.fase = "error"
            self._eventos.agregar(f"ERROR de registro ({e})", "error")