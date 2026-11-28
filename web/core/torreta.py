"""Control de la torreta pan/tilt: conexión serie, modos y envío limitado.

Reutiliza torreta_serial.py (del directorio padre) para localizar y verificar
la ESP32. Reglas del proyecto:
- Nunca abrir el puerto dos veces: un solo hilo dueño con lock.
- Ángulos siempre saturados: pan 10-170, tilt 20-160.
- Limitar la frecuencia de envío (0.1 s mínimo) para no saturar la ESP32.
"""
import os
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
GANANCIA = 0.045             # control proporcional (grados por píxel), suave
PASO_MAX = 1.0               # grados por ciclo de 50 ms: hasta 20°/s
ZONA_MUERTA = 35             # px: bien dentro del círculo (radio visible 30 px)
ALFA_SUAVIZADO = 0.30        # peso de la medida nueva en el centro suavizado (EMA)
VISTOS_MIN = 2               # fotogramas seguidos antes de aceptar una posición
SALTO_MAX = 80               # px por fotograma; mayor suele ser un cambio de identidad
CONFIRMAR_SALTO = 2          # muestras coherentes para aceptar un salto de posición
RADIO_CANDIDATO = 40         # px de tolerancia entre muestras del salto
PERDIDA_MAX = 0.3            # s sin ver el objetivo antes de quedarse quieto (conservador)
REINTENTO_CONEXION = 5.0     # s entre intentos de conectar la torreta


def _limitar(paso):
    """Limita el cambio por ciclo para que la velocidad de los servos sea suave."""
    return max(-PASO_MAX, min(PASO_MAX, paso))


class FiltroCentro:
    """Suaviza el centro del objetivo y rechaza saltos por cambios de identidad."""

    def __init__(self):
        self.x = self.y = None
        self._ultimo = None
        self._candidato = None
        self._muestras = 0

    def reiniciar(self):
        self.x = self.y = self._ultimo = self._candidato = None
        self._muestras = 0

    def actualizar(self, x, y):
        punto = (float(x), float(y))
        if self._ultimo is None:
            return self._confirmar_adquisicion(punto)

        distancia = ((punto[0] - self._ultimo[0]) ** 2 +
                     (punto[1] - self._ultimo[1]) ** 2) ** 0.5
        if distancia > SALTO_MAX:
            # No perseguir inmediatamente una cara que apareció en otra zona.
            return self._confirmar_salto(punto)

        self._candidato = None
        self._muestras = 0
        self._ultimo = punto
        if self.x is None:
            self.x, self.y = punto
        else:
            self.x += ALFA_SUAVIZADO * (punto[0] - self.x)
            self.y += ALFA_SUAVIZADO * (punto[1] - self.y)
        return self.x, self.y

    def _confirmar_adquisicion(self, punto):
        if self._candidato is None or self._distancia(punto, self._candidato) > RADIO_CANDIDATO:
            self._candidato, self._muestras = punto, 1
        else:
            self._muestras += 1
            self._candidato = punto
        if self._muestras < VISTOS_MIN:
            return None
        self._ultimo = self._candidato
        self.x, self.y = self._candidato
        self._candidato = None
        self._muestras = 0
        return self.x, self.y

    def _confirmar_salto(self, punto):
        if self._candidato is None or self._distancia(punto, self._candidato) > RADIO_CANDIDATO:
            self._candidato, self._muestras = punto, 1
        else:
            self._muestras += 1
            # Mantiene el centro candidato cerca de las últimas muestras.
            self._candidato = (
                self._candidato[0] + ALFA_SUAVIZADO * (punto[0] - self._candidato[0]),
                self._candidato[1] + ALFA_SUAVIZADO * (punto[1] - self._candidato[1]),
            )
        if self._muestras < CONFIRMAR_SALTO:
            return None
        self._ultimo = punto
        self.x, self.y = punto
        self._candidato = None
        self._muestras = 0
        return self.x, self.y

    @staticmethod
    def _distancia(a, b):
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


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
        self._fallo_serie = False
        self.objetivo = None    # lo publica la visión: dict(visible, cx, cy, t)
        self._ultimo_envio = 0.0
        self._filtro_objetivo = FiltroCentro()
        self._ultimo_centro = None      # último centro filtrado, para no parar entre frames
        self._ultimo_t_visto = 0.0
        self._ultimo_ancho = 320        # dimensiones del frame (actualizadas al ver objetivo)
        self._ultimo_alto = 240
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
                self._fallo_serie = True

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
            self._fallo_serie = True

    def _revisar_conexion(self):
        """Cierra el puerto si desapareció o si la última escritura falló.

        Al liberar el descriptor, Linux puede reutilizar el mismo ttyUSB y el
        hilo de reconexión vuelve a encontrar la torreta sin reiniciar la web.
        """
        with self._lock:
            if not self.conectada:
                return
            if not self._fallo_serie and os.path.exists(self.puerto or ""):
                return
            try:
                if self._serie is not None:
                    self._serie.close()
            except Exception:
                pass
            self._serie = None
            self.conectada = False
            self.puerto = None
            self._fallo_serie = False
            self._eventos.agregar("TORRETA desconectada; reintentando", "torreta")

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
            self._revisar_conexion()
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
            ahora = time.time()
            objetivo_visible = objetivo is not None and objetivo.get("visible")

            if modo == "auto" and objetivo_visible:
                # Objetivo visible (identidad confirmada): actualizar filtro, último centro y dimensiones
                centro = self._filtro_objetivo.actualizar(objetivo["cx"], objetivo["cy"])
                if centro is not None:
                    self._ultimo_centro = centro
                    self._ultimo_t_visto = ahora
                    self._ultimo_ancho = objetivo["ancho"]
                    self._ultimo_alto = objetivo["alto"]
                    ex = centro[0] - self._ultimo_ancho / 2
                    ey = centro[1] - self._ultimo_alto / 2
                    if abs(ex) > ZONA_MUERTA or abs(ey) > ZONA_MUERTA:
                        with self._lock:
                            if abs(ex) > ZONA_MUERTA:
                                self.pan -= _limitar(ex * GANANCIA)
                            if abs(ey) > ZONA_MUERTA:
                                self.tilt += _limitar(ey * GANANCIA)
                            self.pan = max(PAN_MIN, min(PAN_MAX, self.pan))
                            self.tilt = max(TILT_MIN, min(TILT_MAX, self.tilt))
                        self._enviar_si_toca()
            else:
                # Objetivo no visible (perdido o identidad no confirmada):
                # frenamos en seco y reseteamos memoria.
                # No continuamos moviéndonos hacia el último centro: eso causa
                # movimientos agresivos cuando la identidad cambia a "DESCONOCIDO".
                self._filtro_objetivo.reiniciar()
                self._ultimo_centro = None
            time.sleep(0.05)
