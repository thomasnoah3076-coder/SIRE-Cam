# --- IMPORTACIÓN DE LIBRERÍAS ---
import os
import sys
import time
import urllib.request

import cv2              # OpenCV: detecta bordes/contornos y muestra el video
import numpy as np      # NumPy: convierte los bytes de red en matrices de imagen
import serial           # PySerial: envía los ángulos por USB hacia la ESP32
from deteccion_figuras import detectar_figuras  # Detecta figuras dibujadas a mano
from torreta_serial import abrir_torreta  # Busca y verifica la ESP32 de la torreta

# --- CONFIGURACIÓN GENERAL ---
# También puedes usar variables de entorno:
#   CAMARA_URL=http://192.168.1.23:81/stream python3 seguir_figura_linea.py
#   PUERTO_ESP32=/dev/ttyUSB0 python3 seguir_figura_linea.py
IP_CAMARA = os.environ.get("CAMARA_URL", "http://192.168.101.20:81/stream")
PUERTO_ESP32 = os.environ.get("PUERTO_ESP32")   # None = autodetectar

# Figura inicial: "TRIANGULO", "CUADRADO" o "CIRCULO"
FIGURA_OBJETIVO = "TRIANGULO"

# Límites de seguridad mecánica (deben coincidir con torreta_ESP32.ino)
PAN_MIN, PAN_MAX = 10, 170
TILT_MIN, TILT_MAX = 20, 160


# --- CONEXIÓN SERIAL CON LA TORRETA ---
def abrir_esp32():
    """Abre la ESP32 de la torreta (verifica que responda antes de usarla)."""
    return abrir_torreta(PUERTO_ESP32, "seguir_figura_linea.py")


def conectar_stream(url):
    """Conecta (y reconecta) al flujo MJPEG de la ESP32-CAM."""
    while True:
        try:
            return urllib.request.urlopen(url, timeout=10)
        except Exception as e:
            print(f"Reintentando conexión ({e})...")
            time.sleep(1)


def reconectar_stream(stream_viejo, url):
    """Cierra la conexión anterior y espera a que la cámara la libere antes de reconectar."""
    try:
        stream_viejo.close()
    except Exception:
        pass
    time.sleep(1)
    return conectar_stream(url)


def enviar_angulos(esp32, angulo_x, angulo_y):
    """Envía 'PAN,TILT\\n' a la torreta. Devuelve la conexión (puede reconectarse)."""
    try:
        esp32.write(f"{angulo_x},{angulo_y}\n".encode("utf-8"))
        return esp32
    except serial.SerialException as e:
        print(f"Se perdió la conexión Serial ({e}). Reconectando...")
        try:
            esp32.close()
        except Exception:
            pass
        return abrir_esp32()


# --- INICIALIZACIÓN DE HARDWARE ---
esp32 = abrir_esp32()

angulo_x = 90        # Ángulo horizontal inicial (90° = centro)
angulo_y = 90        # Ángulo vertical inicial (90° = centro)
ZONA_MUERTA = 30     # Tolerancia en píxeles (evita vibración de los servos)
GANANCIA = 0.03      # Control proporcional: grados por píxel de error
PASO_MAX = 3         # Tope de grados por orden
INTERVALO_ORDENES = 0.1  # Segundos mínimos entre órdenes (evita oscilaciones)
ultima_orden = 0.0


def paso_proporcional(error):
    """1° cerca del centro, hasta PASO_MAX cuando la figura está lejos."""
    return min(PASO_MAX, max(1, round(abs(error) * GANANCIA)))

print(f"Iniciando seguimiento de: {FIGURA_OBJETIVO}")
print("Teclas rápidas: [1] Triángulo | [2] Cuadrado | [3] Círculo | [q] Salir")

stream = conectar_stream(IP_CAMARA)
bytes_data = b""

# --- BUCLE PRINCIPAL DE DETECCIÓN Y SEGUIMIENTO ---
try:
    while True:
        try:
            chunk = stream.read1(65536)
            if not chunk:
                print("Stream interrumpido, reconectando...")
                stream = reconectar_stream(stream, IP_CAMARA)
                bytes_data = b""
                continue

            bytes_data += chunk

            # Protección: si no aparece un JPEG completo, no acumular sin límite
            if len(bytes_data) > 2_000_000:
                bytes_data = bytes_data[-65536:]

            # Usa la imagen completa MÁS RECIENTE y descarta las atrasadas (menos retraso)
            fin = bytes_data.rfind(b"\xff\xd9")
            inicio = bytes_data.rfind(b"\xff\xd8", 0, fin) if fin != -1 else -1

            if inicio != -1 and fin != -1:
                jpg = bytes_data[inicio:fin + 2]
                bytes_data = bytes_data[fin + 2:]

                frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue

                alto, ancho, _ = frame.shape
                centro_pantalla_x = ancho // 2
                centro_pantalla_y = alto // 2

                # --- 1 y 2. DETECCIÓN Y CLASIFICACIÓN DE FIGURAS DIBUJADAS ---
                figuras = detectar_figuras(frame)
                objetivo_encontrado = None
                mayor_area = 0
                for forma, contorno, area in figuras:
                    if forma == FIGURA_OBJETIVO and area > mayor_area:
                        mayor_area = area
                        objetivo_encontrado = contorno
                    elif forma != FIGURA_OBJETIVO:
                        # Otras figuras se marcan en gris para saber qué está viendo
                        cv2.drawContours(frame, [contorno], -1, (160, 160, 160), 1)

                # --- 3. CÁLCULO DE ERROR Y MOVIMIENTO DE SERVOMOTORES ---
                if objetivo_encontrado is not None:
                    x, y, w, h = cv2.boundingRect(objetivo_encontrado)
                    centro_obj_x = x + (w // 2)
                    centro_obj_y = y + (h // 2)

                    cv2.drawContours(frame, [objetivo_encontrado], -1, (0, 255, 0), 3)
                    cv2.putText(
                        frame, FIGURA_OBJETIVO, (x, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2
                    )

                    error_x = centro_obj_x - centro_pantalla_x
                    error_y = centro_obj_y - centro_pantalla_y
                    movimiento = False
                    listo_para_mover = time.time() - ultima_orden >= INTERVALO_ORDENES

                    if listo_para_mover and abs(error_x) > ZONA_MUERTA:
                        paso = paso_proporcional(error_x)
                        angulo_x += -paso if error_x > 0 else paso
                        movimiento = True

                    if listo_para_mover and abs(error_y) > ZONA_MUERTA:
                        paso = paso_proporcional(error_y)
                        angulo_y += paso if error_y > 0 else -paso
                        movimiento = True

                    if movimiento:
                        ultima_orden = time.time()
                        angulo_x = max(PAN_MIN, min(PAN_MAX, angulo_x))
                        angulo_y = max(TILT_MIN, min(TILT_MAX, angulo_y))
                        esp32 = enviar_angulos(esp32, angulo_x, angulo_y)

                # --- 4. VISUALIZACIÓN Y CONTROL EN VIVO POR TECLADO ---
                vista = cv2.resize(frame, (640, 480))
                cv2.putText(
                    vista, f"Buscando: {FIGURA_OBJETIVO}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2
                )
                cv2.imshow("Seguimiento de Formas - ESP32", vista)

                tecla = cv2.waitKey(1) & 0xFF
                if tecla == ord("q"):
                    break
                elif tecla == ord("1"):
                    FIGURA_OBJETIVO = "TRIANGULO"
                    print("Figura objetivo: TRIANGULO")
                elif tecla == ord("2"):
                    FIGURA_OBJETIVO = "CUADRADO"
                    print("Figura objetivo: CUADRADO")
                elif tecla == ord("3"):
                    FIGURA_OBJETIVO = "CIRCULO"
                    print("Figura objetivo: CIRCULO")

        except Exception as e:
            print(f"Error de lectura ({e}), reconectando...")
            stream = reconectar_stream(stream, IP_CAMARA)
            bytes_data = b""

except KeyboardInterrupt:
    print("\nInterrumpido por el usuario.")

# --- CIERRE LIMPIO DEL PROGRAMA ---
try:
    stream.close()
except Exception:
    pass
try:
    esp32.close()
except Exception:
    pass
cv2.destroyAllWindows()
