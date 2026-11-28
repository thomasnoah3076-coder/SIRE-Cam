"""Hilo de visión: detecta, identifica y anota los fotogramas de la cámara.

Prioridad de rendimiento (regla del proyecto):
- YuNet en cada fotograma (~2 ms) y SFace solo cuando hace falta: una cara se
  identifica al aparecer (con un margen de confirmación) y luego cada N
  fotogramas; entre medias la identidad se mantiene por proximidad de cajas.

Fiabilidad:
- El seguimiento de cajas usa el centro + solapamiento, no solo IoU (la IoU
  pura es frágil cuando la caja cambia de tamaño al mover la cabeza).
- El nombre solo cambia si la nueva similitud supera con margen a la que
  dio el nombre anterior (histéresis), evitando el parpadeo con "DESCONOCIDO".
- La decisión de identidad vive en rostros.identificar (0.55 de similitud, o
  0.45 con 0.10 de margen sobre la siguiente persona), así que aquí se confía
  en el nombre que devuelve; la similitud solo se usa para la histéresis.
- Cada cara conserva la fila completa de YuNet (caja + 5 landmarks + score).
  Es imprescindible: SFace.alignCrop necesita los 5 landmarks reales para
  alinear el rostro antes de calcular el embedding.
"""
import threading
import time

import cv2
import numpy as np

REVISAR_CADA = 6           # fotogramas entre re-identificaciones
CONFIRMAR_NUEVO = 2         # identificaciones seguidas para aceptar un nombre nuevo
SIMILITUD_ALTA = 0.70       # por encima de esto el nombre se acepta al instante
PERDIDA_FRAMES = 10         # fotogramas que una cara no detectada conserva su identidad
SCORE_MIN = 0.60            # score de YuNet válido (0-1); fuera de rango = detección basura
HISTERESIS = 0.04           # margen extra para desbancar un nombre ya asignado
COLOR_OK = (0, 255, 0)
COLOR_DESCONOCIDO = (0, 0, 255)
COLOR_OBJETIVO = (255, 0, 255)   # magenta neón para la persona seguida


def _iou(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix = max(0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0, min(ay1, by1) - max(ay0, by0))
    inter = ix * iy
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return inter / union if union > 0 else 0.0


def _dist_centros(a, b):
    ax, ay = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return float(np.hypot(ax - bx, ay - by))


class Cara:
    __slots__ = ("caja", "fila", "nombre", "sim", "edad", "perdida", "votos")

    def __init__(self, caja, fila, nombre="", sim=0.0):
        self.caja = caja          # (x0, y0, x1, y1)
        self.fila = fila          # fila YuNet de 15 valores (caja + landmarks + score)
        self.nombre = nombre
        self.sim = sim
        self.edad = 0             # fotogramas desde la última identificación
        self.perdida = 0          # fotogramas seguidos sin detección (0 = presente)
        self.votos = {}           # nombre -> confirmaciones seguidas

    def votar(self, nombre):
        """Aplica confirmaciones consecutivas para aceptar un cambio de nombre."""
        if not nombre:
            self.votos = {}
            return None
        self.votos = {nombre: self.votos.get(nombre, 0) + 1}
        if self.votos[nombre] >= CONFIRMAR_NUEVO:
            self.votos = {}
            return nombre
        return None


class HiloVision:
    def __init__(self, camara, motor, eventos, seleccion, calidad=80):
        self.camara = camara
        self.motor = motor
        self._eventos = eventos
        self._seleccion = seleccion      # callable -> nombre o None
        self.calidad = calidad
        self._lock = threading.Lock()
        self._nuevo = threading.Condition(self._lock)
        self._jpeg = None                 # último JPEG anotado
        self._seq = 0
        self.latencia_det = 0.0
        self.latencia_rec = 0.0
        self.caras = []
        self._ancho = 320
        self._alto = 240
        self._t_visto = 0.0
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="vision", daemon=True)

    # ---------------------------------------------------------------- API
    def arrancar(self):
        self._hilo.start()

    def parar(self):
        self._parar.set()
        with self._lock:
            self._nuevo.notify_all()

    def jpeg_anotado(self, timeout=0.5):
        """Espera un JPEG anotado nuevo (para el MJPEG) o el último disponible."""
        with self._lock:
            if self._jpeg is None:
                self._nuevo.wait(timeout)
            return self._jpeg

    @property
    def objetivo(self):
        """Posición de la persona seguida, para el hilo de la torreta."""
        objetivo = self._seleccion()
        with self._lock:
            for c in self.caras:
                if c.perdida == 0 and c.nombre == objetivo:
                    x0, y0, x1, y1 = c.caja
                    return {"visible": True, "cx": (x0 + x1) // 2, "cy": (y0 + y1) // 2,
                            "ancho": self._ancho, "alto": self._alto,
                            "t_visto": time.time()}
            return {"visible": False, "t_visto": self._t_visto,
                    "ancho": self._ancho, "alto": self._alto}

    def estado(self):
        with self._lock:
            presentes = [c for c in self.caras if c.perdida == 0]
            return {
                "caras": len(presentes),
                "latencia_det_ms": round(self.latencia_det * 1000, 1),
                "latencia_rec_ms": round(self.latencia_rec * 1000, 1),
                "detecciones": [
                    {"nombre": c.nombre or "DESCONOCIDO", "sim": round(c.sim, 3),
                     "caja": list(c.caja)} for c in presentes],
            }

    # ------------------------------------------------------------- bucle
    def _identificar(self, frame, fila, t_rec):
        t1 = time.time()
        emb = self.motor.embedding(frame, fila)
        nombre, sim = self.motor.identificar(emb)
        t_rec[0] += time.time() - t1
        return nombre, sim

    def _bucle(self):
        seq = 0
        vivas = []
        t_rec = [0.0]
        while not self._parar.is_set():
            seq, frame = self.camara.esperar_fotograma(seq, timeout=2.0)
            if frame is None:
                with self._lock:
                    self.caras = []
                continue

            # --- 1. detección YuNet (siempre) ---
            t0 = time.time()
            detectadas = self.motor.detectar(frame)
            self.latencia_det = time.time() - t0
            detecciones = []
            if detectadas is not None:
                for d in detectadas:
                    x, y, w, h = d[:4]
                    score = float(d[14])       # último valor de la fila YuNet
                    # filtra detecciones basura: score fuera de [SCORE_MIN, 1]
                    if not (SCORE_MIN <= score <= 1.0):
                        continue
                    detecciones.append((
                        (int(x), int(y), int(x + w), int(y + h)),
                        np.asarray(d, np.float32),   # fila completa con landmarks
                    ))

            # --- 2. emparejar cajas nuevas con las vivas (centro + IoU) ---
            t_rec[0] = 0.0
            nuevas = []
            usadas = set()
            for caja, fila in detecciones:
                w_caja = caja[2] - caja[0]
                # busca la cara viva más cercana / solapada
                mejor_i, mejor_punto = -1, None
                for i, c in enumerate(vivas):
                    if i in usadas:
                        continue
                    d = _dist_centros(caja, c.caja)
                    iou = _iou(caja, c.caja)
                    # aceptable si se solapan o el centro queda a menos de ~1.5 cajas
                    if iou > 0.05 or d < 1.5 * max(w_caja, 20):
                        punto = (iou, -d)
                        if mejor_punto is None or punto > mejor_punto:
                            mejor_i, mejor_punto = i, punto
                if mejor_i >= 0:
                    usadas.add(mejor_i)
                    c = vivas[mejor_i]
                    c.caja, c.fila = caja, fila
                    c.perdida = 0
                    c.edad += 1
                    nuevas.append(c)
                else:
                    nuevas.append(Cara(caja, fila))   # cara nueva sin identidad

            # conserva la identidad de las caras no detectadas unos fotogramas:
            # un fallo aislado de YuNet no debe borrar el nombre (parpadeo)
            for i, c in enumerate(vivas):
                if i in usadas:
                    continue
                c.perdida += 1
                if c.perdida <= PERDIDA_FRAMES:
                    nuevas.append(c)

            # --- 3. identificación (nuevas ya; vivas cada REVISAR_CADA) ---
            resultado = []
            for c in nuevas:
                # no se identifica una cara no vista en este fotograma (caja antigua)
                if c.perdida == 0 and (c.edad == 0 or c.edad >= REVISAR_CADA):
                    nombre, sim = self._identificar(frame, c.fila, t_rec)
                    if c.edad == 0:                    # cara nueva: confirmar antes de nombrar
                        if nombre and sim >= SIMILITUD_ALTA:
                            c.nombre, c.sim = nombre, sim      # confianza alta: inmediato
                        else:
                            confirmado = c.votar(nombre)
                            if confirmado:
                                c.nombre, c.sim = confirmado, sim
                            elif not c.nombre:
                                c.sim = sim
                    else:                               # viva: histéresis para cambiar de nombre
                        if nombre:
                            if nombre == c.nombre:
                                c.sim = sim             # refresca la similitud mostrada
                            elif not c.nombre:
                                c.nombre, c.sim = nombre, sim
                            elif sim >= c.sim + HISTERESIS:
                                c.nombre, c.sim = nombre, sim
                        # si no hay nombre fiable se conserva el actual: no parpadea
                    c.edad = 0
                resultado.append(c)
            vivas = resultado
            if t_rec[0]:
                self.latencia_rec = t_rec[0]

            # --- 4. anotación del fotograma ---
            sel = self._seleccion()
            vista = frame.copy()
            for c in vivas:
                if c.perdida:                       # no detectada ahora: no se dibuja
                    continue
                x0, y0, x1, y1 = c.caja
                color = COLOR_OK if c.nombre else COLOR_DESCONOCIDO
                if sel and c.nombre == sel:
                    color = COLOR_OBJETIVO
                cv2.rectangle(vista, (x0, y0), (x1, y1), color, 2)
                etiqueta = f"{c.nombre} {c.sim:.2f}" if c.nombre else "DESCONOCIDO"
                cv2.putText(vista, etiqueta, (x0, max(12, y0 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)
            alto, ancho = vista.shape[:2]
            # retícula central y zona muerta
            cv2.circle(vista, (ancho // 2, alto // 2), 4, (0, 255, 255), -1)
            cv2.circle(vista, (ancho // 2, alto // 2), 30, (0, 255, 255), 1)

            ok, jpeg = cv2.imencode(".jpg", vista, [cv2.IMWRITE_JPEG_QUALITY, self.calidad])
            if not ok:
                continue
            with self._lock:
                self._jpeg = jpeg.tobytes()
                self._seq += 1
                self._ancho, self._alto = ancho, alto
                # t_visto = última vez que se vio al objetivo (no "ahora" siempre)
                for c in vivas:
                    if c.perdida == 0 and sel and c.nombre == sel:
                        self._t_visto = time.time()
                        break
                self.caras = list(vivas)
                self._nuevo.notify_all()
