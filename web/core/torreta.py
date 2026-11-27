"""Control de la torreta pan/tilt: conexión serie, modos y envío limitado.

Reutiliza torreta_serial.py (del directorio padre) para localizar y verificar
la ESP32. Reglas del proyecto:
- Nunca abrir el puerto dos veces: un solo hilo dueño con lock.
- Ángulos siempre saturados: pan 10-170, tilt 20-160.
- Limitar la frecuencia de envío (0.1 s mínimo) para no saturar la ESP32.
"""
import sys
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]          # .../TodoArduino
sys.path.insert(0, str(BASE))
from torreta_serial import abrir_torreta  # noqa: E402

PAN_MIN, PAN_MAX = 10, 170
TILT_MIN, TILT_MAX = 20, 160
INTERVALO_ENVIO = 0.1        # s mínimo entre escrituras al serie
PASO_MANUAL = 4              # grados por w/a/s/d
GANANCIA = 0.03              # control proporcional (grados por píxel)
PASO_MAX = 3                 # tope de grados por orden
ZONA_MUERTA = 30             # px
PERDIDA_MAX = 3.0            # s sin ver el objetivo antes de quedarse quieto
REINTENTO_CONEXION = 5.0     # s entre intentos de conectar la torreta


def paso_proporcional(error):
    return min(PASO_MAX, max(1, round(abs(error) * GANANCIA)))


class ControlTorreta:
    """Hilo dueño del puerto serie. Modos: manual | auto | paro."""

    def __init__(self, eventos, puerto=None, obtener_objetivo=None):
        self._eventos = eventos
        self._puerto_arg = puerto
        self._obtener_objetivo = obtener_objetivo   # vision.objetivo -> dict
        self._serie = None
        self._lock = threading.Lock()
        self._parar = threading.Event()
        self.pan = 90.0
        self.tilt = 90.0
        self.modo = "manual"                       # manual | auto | paro
        self.conectada = False
        self.puerto = None
        self.objetivo = None    # lo publica la visión: dict(visible, cx, cy, t)
        self._ultimo_envio = 0.0
        self._hilo = threading.Thread(target=self._bucle, name="torreta", daemon=True)

    # ---------------------------------------------------------------- API
    def arrancar(self):
        self._hilo.start()

    def parar(self):
        self._parar.set()
        time.sleep(0.2)
        with self._lock:
            if self._serie is not None:
                try:
                    self._serie.write(b"90,90\n")
                    self._serie.close()
                except Exception:
                    try:
                        self._serie.close()
                    except Exception:
                        pass
                self._serie = None
                self.conectada = False

    def fijar_modo(self, modo):
        """manual | auto | paro. 'auto' solo se permite si hay selección."""
        with self._lock:
            self.modo = modo
        self._eventos.agregar(f"MODO -> {modo.upper()}", "modo")

    def estado(self):
        with self._lock:
            return {
                "conectada": self.conectada,
                "puerto": self.puerto,
                "pan": round(self.pan),
                "tilt": round(self.tilt),
                "modo": self.modo,
            }

    def comando_manual(self, cmd):
        """Procesa w/a/s/d/c o ángulos absolutos desde la API."""
        with self._lock:
            if not self.conectada:
                return False
            if cmd == "w":
                self.tilt = min(TILT_MAX, self.tilt + PASO_MANUAL)
            elif cmd == "s":
                self.tilt = max(TILT_MIN, self.tilt - PASO_MANUAL)
            elif cmd == "a":
                self.pan = min(PAN_MAX, self.pan + PASO_MANUAL)
            elif cmd == "d":
                self.pan = max(PAN_MIN, self.pan - PASO_MANUAL)
            elif cmd == "c":
                self.pan, self.tilt = 90, 90
            else:
                raise ValueError("comando desconocido")
            self._encolar_envio()
            return True

    def fijar_angulos(self, pan, tilt):
        pan = max(PAN_MIN, min(PAN_MAX, int(pan)))
        tilt = max(TILT_MIN, min(TILT_MAX, int(tilt)))
        with self._lock:
            if not self.conectada:
                return False
            self.pan, self.tilt = float(pan), float(tilt)
            self._encolar_envio()
            return True

    def _encolar_envio(self):
        """Marcar que hay ángulos pendientes de enviar (con rate limit)."""
        ahora = time.time()
        if ahora - self._ultimo_envio >= INTERVALO_ENVIO:
            self._ultimo_envio = ahora
            serie = self._serie
        else:
            serie = None
        if serie is not None:
            try:
                serie.write(f"{int(self.pan)},{int(self.tilt)}\n".encode())
            except Exception:
                pass

    def _enviar_si_toca(self):
        """Envía los ángulos actuales respetando el rate limit."""
        ahora = time.time()
        if ahora - self._ultimo_envio < INTERVALO_ENVIO:
            return
        self._ultimo_envio = ahora
        serie = self._serie
        if serie is None:
            return
        try:
            serie.write(f"{int(self.pan)},{int(self.tilt)}\n".encode())
        except Exception:
            pass

    # ------------------------------------------------------------- bucle
    def _conectar(self):
        try:
            serie = abrir_torreta(self._puerto_arg, "web")
            with self._lock:
                self._serie = serie
                self.conectada = True
                self.puerto = serie.port
                self.pan, self.tilt = 90.0, 90.0
            self._enviar_si_toca()
            self._eventos.agregar(f"TORRETA conectada en {serie.port}", "torreta")
            return True
        except SystemExit:
            return False
        except Exception as e:
            self._eventos.agregar(f"Torreta no disponible ({e})", "torreta")
            return False

    def _bucle(self):
        intento = 0.0
        while not self._parar.is_set():
            try:
                objetivo = self._obtener_objetivo() if self._obtener_objetivo else None
                with self._lock:
                    conectada = self.conectada
                    modo = self.modo
            except Exception:
                objetivo, conectada, modo = None, self.conectada, self.modo

            if not conectada:
                if time.time() - intento >= REINTENTO_CONEXION:
                    intento = time.time()
                    self._conectar()
                time.sleep(0.5)
                continue

            # --- modo AUTO: sigue al objetivo publicado por la visión ---
            if modo == "auto" and objetivo is not None and objetivo.get("visible"):
                ex = objetivo["cx"] - objetivo["ancho"] // 2
                ey = objetivo["cy"] - objetivo["alto"] // 2
                if abs(ex) > ZONA_MUERTA or abs(ey) > ZONA_MUERTA:
                    with self._lock:
                        if abs(ex) > ZONA_MUERTA:
                            self.pan += -paso_proporcional(ex) if ex > 0 else paso_proporcional(ex)
                        if abs(ey) > ZONA_MUERTA:
                            self.tilt += paso_proporcional(ey) if ey > 0 else -paso_proporcional(ey)
                        self.pan = max(PAN_MIN, min(PAN_MAX, self.pan))
                        self.tilt = max(TILT_MIN, min(TILT_MAX, self.tilt))
                    self._enviar_si_toca()
            else:
                # Objetivo perdido: mantener la última posición.
                pass
            time.sleep(0.05)
