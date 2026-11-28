#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Panel local SOLO para esta PC (copia de web/, sin modificar el original).

Arranque:      python panel_local/app.py
URL:           http://127.0.0.1:5001  (solo localhost, nunca expuesto)
Variable:      CAMARA_URL=http://<ip>:81/stream   si cambia la IP de la cámara
Torreta:       deshabilitada por defecto en esta PC. Para controlarla por USB
               aquí, arranca con SIN_TORRETA=0.

Hilos:
- camara: único dueño de la conexión con la ESP32-CAM.
- vision: YuNet cada frame + SFace diferido; produce el MJPEG anotado.
- torreta: único dueño del puerto serie (/dev/ttyUSB0) con lock y rate limit.
- registro: sesión de 25 capturas con escritura atómica.
"""
import json
import os
import threading
import time
from collections import deque
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from core.camara import LectorCamara
from core.registro import RegistroRostro, sanear_nombre
from core.rostros import DIR_ROSTROS, MAX_ROSTROS, MotorRostros
from core.torreta import ControlTorreta
from core.vision import HiloVision

BASE = Path(__file__).resolve().parent
PROYECTO = BASE.parent
PUERTO = 5001
SIN_TORRETA = os.environ.get("SIN_TORRETA", "1") != "0"


# ------------------------------------------------------------------ eventos
class RegistroEventos:
    def __init__(self):
        self._lock = threading.Lock()
        self._lista = deque(maxlen=400)
        self._id = 0

    def agregar(self, mensaje, tipo="info"):
        with self._lock:
            self._id += 1
            self._lista.append({
                "id": self._id,
                "t": time.strftime("%H:%M:%S"),
                "tipo": tipo,
                "mensaje": mensaje,
            })

    def desde(self, indice=0):
        with self._lock:
            return [e for e in self._lista if e["id"] > indice]


# ------------------------------------------------------------------ estado
class EstadoCompartido:
    """Selección de persona y demás ajustes persistentes (web/config.json)."""

    def __init__(self, ruta):
        self.ruta = ruta
        self._lock = threading.Lock()
        self.seleccion = None
        self._cargar()

    def _cargar(self):
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
            sel = datos.get("seleccion")
            if sel is None or sanear_nombre(sel):
                self.seleccion = sel
        except Exception:
            pass

    def guardar(self):
        with self._lock:
            try:
                self.ruta.write_text(
                    json.dumps({"seleccion": self.seleccion}, ensure_ascii=False),
                    encoding="utf-8")
            except Exception:
                pass


# ------------------------------------------------------------------ montaje
class TorretaNula:
    """Torreta deshabilitada: esta PC solo muestra el vídeo de la cámara."""

    def __init__(self):
        self.pan = 90
        self.tilt = 90
        self.modo = "paro"
        self.conectada = False
        self.puerto = None

    def arrancar(self):
        pass

    def parar(self):
        pass

    def estado(self):
        return {"conectada": False, "puerto": None, "pan": 90, "tilt": 90, "modo": self.modo}

    def fijar_modo(self, modo):
        self.modo = modo

    def comando_manual(self, cmd):
        return False

    def fijar_angulos(self, pan, tilt):
        return False


eventos = RegistroEventos()
estado = EstadoCompartido(BASE / "config.json")
motor = MotorRostros()
eventos.agregar("Servidor iniciado", "info")

URL_CAM = os.environ.get(
    "CAMARA_URL", "http://192.168.1.19:81/stream")
camara = LectorCamara(URL_CAM)
camara.arrancar()
vision = HiloVision(camara, motor, eventos, lambda: estado.seleccion)
vision.arrancar()
if SIN_TORRETA:
    torreta = TorretaNula()
    eventos.agregar("Torreta deshabilitada en este panel local", "torreta")
else:
    torreta = ControlTorreta(eventos, obtener_objetivo=lambda: vision.objetivo)
    torreta.arrancar()
registro = RegistroRostro(camara, motor, eventos, lambda _n: None)

# ¿La selección guardada sigue existiendo?
if estado.seleccion and estado.seleccion not in motor.personas:
    estado.seleccion = None
    estado.guardar()

app = Flask(__name__, static_folder=str(BASE / "static"), static_url_path="/static")


# ------------------------------------------------------------------ helpers
def _rostros():
    """Lista de personas con metadatos (fuente de verdad: rostros/*.npy)."""
    personas = []
    for ruta in sorted(DIR_ROSTROS.glob("*.npy")):
        datos = None
        try:
            import numpy as np
            datos = np.load(ruta, mmap_mode="r")
            n = datos.shape[0]
        except Exception:
            n = 0
        mini = DIR_ROSTROS / "muestras" / f"{ruta.stem}_01.jpg"
        personas.append({
            "nombre": ruta.stem,
            "capturas": int(n),
            "fecha": time.strftime(
                "%Y-%m-%d %H:%M",
                time.localtime(ruta.stat().st_mtime)),
            "miniatura": f"/api/rostros/{ruta.stem}/miniatura" if mini.exists() else None,
            "seleccionada": estado.seleccion == ruta.stem,
        })
    return personas


def _respuesta(ok, codigo, mensaje):
    return jsonify({"ok": ok, "mensaje": mensaje}), (codigo if ok else codigo)


# ------------------------------------------------------------------ páginas
@app.get("/")
def indice():
    return send_from_directory(BASE / "static", "index.html")


@app.get("/video")
def video():
    """MJPEG anotado (cajas + nombres)."""
    def generar():
        while True:
            jpeg = vision.jpeg_anotado(timeout=0.5)
            if jpeg is None:
                time.sleep(0.05)
                continue
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n")
            time.sleep(1 / 24)
    return Response(generar(), mimetype="multipart/x-mixed-replace; boundary=frame")


# ------------------------------------------------------------------ API
@app.get("/api/estado")
def api_estado():
    sel_valida = estado.seleccion in motor.personas if estado.seleccion else False
    return jsonify({
        "camara": {"estado": camara.estado, "fps": camara.fps, "url": URL_CAM},
        "torreta": torreta.estado() | {"puerto_serie": torreta.puerto},
        "vision": vision.estado(),
        "seleccion": estado.seleccion,
        "seleccion_valida": sel_valida,
        "registro": registro.estado(),
        "n_rostros": len(motor.personas),
        "max_rostros": MAX_ROSTROS,
        "hora": time.strftime("%H:%M:%S"),
    })


@app.get("/api/rostros")
def api_rostros():
    return jsonify(_rostros())


@app.get("/api/rostros/<nombre>/miniatura")
def api_miniatura(nombre):
    if not sanear_nombre(nombre):
        return "Nombre no valido", 400
    ruta = DIR_ROSTROS / "muestras" / f"{nombre}_01.jpg"
    if not ruta.exists():
        return "Sin miniatura", 404
    return send_from_directory(ruta.parent, ruta.name)


@app.post("/api/rostros")
def api_registrar():
    datos = request.get_json(silent=True) or {}
    nombre = (datos.get("nombre") or "").strip()
    reemplazo = bool(datos.get("reemplazo"))
    ok, codigo, mensaje = registro.iniciar(nombre, reemplazo)
    return jsonify({"ok": ok, "mensaje": mensaje}), codigo


@app.get("/api/registro")
def api_registro():
    return jsonify(registro.estado())


@app.post("/api/registro/cancelar")
def api_registro_cancelar():
    ok, codigo, mensaje = registro.cancelar()
    return jsonify({"ok": ok, "mensaje": mensaje}), codigo


@app.delete("/api/rostros/<nombre>")
def api_eliminar(nombre):
    if not sanear_nombre(nombre):
        return jsonify({"ok": False, "mensaje": "Nombre no valido"}), 400
    ruta = DIR_ROSTROS / f"{nombre}.npy"
    if not ruta.exists():
        return jsonify({"ok": False, "mensaje": f"No hay nadie registrado como {nombre}"}), 404
    ruta.unlink(missing_ok=True)
    for mini in (DIR_ROSTROS / "muestras").glob(f"{nombre}_*.jpg"):
        mini.unlink(missing_ok=True)
    motor.recargar()
    era_la_seleccion = estado.seleccion == nombre
    if era_la_seleccion:
        estado.seleccion = None
        estado.guardar()
        torreta.fijar_modo("paro")
        eventos.agregar("SELECCION vaciada (persona eliminada)", "seleccion")
    eventos.agregar(f"ROSTRO eliminado: {nombre}", "rostro")
    return jsonify({"ok": True, "mensaje": f"{nombre} eliminado",
                    "era_seleccion": era_la_seleccion})


@app.post("/api/seleccion")
def api_seleccion():
    datos = request.get_json(silent=True) or {}
    nombre = datos.get("nombre")
    if nombre is None:
        estado.seleccion = None
        estado.guardar()
        eventos.agregar("SELECCION vaciada", "seleccion")
        if torreta.modo == "auto":
            torreta.fijar_modo("paro")
        return jsonify({"ok": True, "mensaje": "Sin persona seleccionada"})
    nombre = str(nombre).strip()
    if not sanear_nombre(nombre) or nombre not in motor.personas:
        return jsonify({"ok": False, "mensaje": "Persona no registrada"}), 404
    estado.seleccion = nombre
    estado.guardar()
    # "SEGUIR" implica seguimiento: activa AUTO (si no, la torreta se queda quieta)
    torreta.fijar_modo("auto")
    eventos.agregar(f"SELECCION: {nombre} (modo AUTO)", "seleccion")
    return jsonify({"ok": True, "mensaje": f"Siguiendo a {nombre}"})


@app.post("/api/modo")
def api_modo():
    datos = request.get_json(silent=True) or {}
    modo = datos.get("modo")
    if modo not in ("auto", "manual", "paro"):
        return jsonify({"ok": False, "mensaje": "Modo no valido (auto|manual|paro)"}), 400
    if modo == "auto" and not estado.seleccion:
        return jsonify({"ok": False,
                        "mensaje": "No hay persona seleccionada: elige un zocalo primero"}), 409
    torreta.fijar_modo(modo)
    return jsonify({"ok": True, "mensaje": f"Modo {modo}"})


@app.post("/api/torreta")
def api_torreta():
    datos = request.get_json(silent=True) or {}
    if "cmd" in datos:
        cmd = str(datos["cmd"]).lower()
        if cmd not in ("w", "a", "s", "d", "c"):
            return jsonify({"ok": False, "mensaje": "Comando no valido"}), 400
        if not torreta.conectada:
            return jsonify({"ok": False, "mensaje": "Torreta desconectada"}), 409
        torreta.comando_manual(cmd)
        return jsonify({"ok": True, "mensaje": f"cmd {cmd}"})
    try:
        pan = int(datos["pan"])
        tilt = int(datos["tilt"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": "Especifica pan y tilt"}), 400
    if not torreta.conectada:
        return jsonify({"ok": False, "mensaje": "Torreta desconectada"}), 409
    torreta.fijar_angulos(pan, tilt)
    return jsonify({"ok": True, "mensaje": f"pan={pan} tilt={tilt}"})


@app.get("/api/eventos")
def api_eventos():
    try:
        desde = int(request.args.get("desde", 0))
    except ValueError:
        desde = 0
    return jsonify(eventos.desde(desde))


# ------------------------------------------------------------------ arranque
def _apagar():
    eventos.agregar("Servidor deteniendose", "info")
    torreta.parar()
    vision.parar()
    camara.parar()


if __name__ == "__main__":
    print(f"\n  Web del proyecto en http://127.0.0.1:{PUERTO}\n")
    try:
        # threaded=False: Flask atiende cada petición en su propio hilo, pero
        # los hilos de trabajo (cámara/visión/torreta) ya son nuestros y únicos.
        app.run(host="127.0.0.1", port=PUERTO, threaded=True, debug=False)
    finally:
        _apagar()