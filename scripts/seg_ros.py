# --- IMPORTACIÓN DE LIBRERÍAS ---
import os
import sys
import time
import urllib.request

import cv2              # OpenCV: procesa imágenes, muestra ventanas y detecta rostros
import numpy as np      # NumPy: convierte los bytes crudos de internet en arreglos numéricos
import serial           # PySerial: envía y recibe datos por el puerto USB hacia la ESP32
from torreta_serial import abrir_torreta  # Busca y verifica la ESP32 de la torreta

# --- CONFIGURACIÓN GENERAL ---
# Puedes editar estos valores o definirlos como variables de entorno:
#   CAMARA_URL=http://192.168.1.23:81/stream python3 seg_ros.py
#   PUERTO_ESP32=/dev/ttyUSB0 python3 seg_ros.py
IP_CAMARA = os.environ.get("CAMARA_URL", "http://192.168.101.20:81/stream")
PUERTO_ESP32 = os.environ.get("PUERTO_ESP32")   # None = autodetectar

# Límites de seguridad mecánica (deben coincidir con torreta_ESP32.ino)
PAN_MIN, PAN_MAX = 10, 170
TILT_MIN, TILT_MAX = 20, 160


# --- CONEXIÓN SERIAL CON LA TORRETA ---
def abrir_esp32():
    """Abre la ESP32 de la torreta (verifica que responda antes de usarla)."""
    return abrir_torreta(PUERTO_ESP32, "seg_ros.py")


def conectar_stream(url):
    """Conecta (y reconecta) al flujo MJPEG de la ESP32-CAM."""
    while True:
        try:
            print(f"Conectando a {url}...")
            stream = urllib.request.urlopen(url, timeout=10)
            print("¡Conectado al video!")
            return stream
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


# --- INICIALIZACIÓN DE HARDWARE Y MODELOS ---
esp32 = abrir_esp32()

# Carga el modelo preentrenado (Haar Cascade) para reconocer rostros de frente
face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)
if face_cascade.empty():
    print("ERROR: no se pudo cargar el modelo haarcascade_frontalface_default.xml")
    print("Reinstala OpenCV:  pip install --upgrade --force-reinstall 'opencv-python<5'")
    esp32.close()
    sys.exit(1)

# Variables que guardan el ángulo actual de los servos (90° es el centro)
angulo_x = 90
angulo_y = 90

# Tolerancia en píxeles alrededor del centro: evita temblores
ZONA_MUERTA = 30
# Control proporcional: grados por píxel de error, con un tope por orden
GANANCIA = 0.03
PASO_MAX = 3
# Tiempo mínimo entre órdenes: da tiempo a que el servo llegue y la imagen se actualice
INTERVALO_ORDENES = 0.1
ultima_orden = 0.0


def paso_proporcional(error):
    """1° cerca del centro, hasta PASO_MAX cuando el rostro está lejos."""
    return min(PASO_MAX, max(1, round(abs(error) * GANANCIA)))

print("Iniciando seguimiento... Presiona 'q' para salir.")

stream = conectar_stream(IP_CAMARA)
bytes_data = b""

# --- BUCLE PRINCIPAL DE PROCESAMIENTO ---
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

                gris = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                rostros = face_cascade.detectMultiScale(
                    gris, scaleFactor=1.2, minNeighbors=6, minSize=(40, 40)
                )

                if len(rostros) > 0:
                    # El rostro más grande suele ser el real (y el más cercano)
                    (x, y, w, h) = max(rostros, key=lambda r: r[2] * r[3])
                    centro_rostro_x = x + (w // 2)
                    centro_rostro_y = y + (h // 2)

                    cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)

                    error_x = centro_rostro_x - centro_pantalla_x
                    error_y = centro_rostro_y - centro_pantalla_y

                    movimiento = False
                    listo_para_mover = time.time() - ultima_orden >= INTERVALO_ORDENES

                    # --- MOVIMIENTO HORIZONTAL (EJE X) ---
                    if listo_para_mover and abs(error_x) > ZONA_MUERTA:
                        if error_x > 0:
                            angulo_x -= paso_proporcional(error_x)   # El rostro está a la derecha
                        else:
                            angulo_x += paso_proporcional(error_x)   # El rostro está a la izquierda
                        movimiento = True

                    # --- MOVIMIENTO VERTICAL (EJE Y) ---
                    if listo_para_mover and abs(error_y) > ZONA_MUERTA:
                        if error_y > 0:
                            angulo_y += paso_proporcional(error_y)   # El rostro está abajo
                        else:
                            angulo_y -= paso_proporcional(error_y)   # El rostro está arriba
                        movimiento = True

                    # --- ENVÍO DE ÓRDENES A LA ESP32 ---
                    if movimiento:
                        ultima_orden = time.time()
                        angulo_x = max(PAN_MIN, min(PAN_MAX, angulo_x))
                        angulo_y = max(TILT_MIN, min(TILT_MAX, angulo_y))
                        esp32 = enviar_angulos(esp32, angulo_x, angulo_y)

                vista = cv2.resize(frame, (640, 480))
                cv2.imshow("Seguimiento de Rostros - ESP32", vista)

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

        except Exception as e:
            print(f"Error de lectura ({e}), reconectando...")
            stream = reconectar_stream(stream, IP_CAMARA)
            bytes_data = b""

except KeyboardInterrupt:
    print("\nInterrumpido por el usuario.")

# --- CIERRE LIMPIO AL SALIR ---
try:
    stream.close()
except Exception:
    pass
try:
    esp32.close()
except Exception:
    pass
cv2.destroyAllWindows()
