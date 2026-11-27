"""Localiza y abre la ESP32 de la torreta por puerto serie.

Solo acepta un puerto si la placa responde al comando "i" con
"Posicion actual: ...". Así se evita enviar ángulos por error a otra placa
(por ejemplo, al adaptador USB de la ESP32-CAM).
"""
import glob
import sys
import time

import serial
from serial.tools import list_ports

VELOCIDAD_BAUD = 115200


def listar_candidatos():
    """Puertos serie USB conectados (Linux, Windows o macOS)."""
    puertos = [p.device for p in list_ports.comports() if p.vid is not None]
    if not puertos:
        puertos = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    return puertos


def describir_puerto(dispositivo):
    for p in list_ports.comports():
        if p.device == dispositivo:
            return p.description or "sin descripción"
    return "sin descripción"


def responde_como_torreta(conexion, espera=1.5):
    """Envía "i" y comprueba que la respuesta sea la del firmware de la torreta."""
    conexion.reset_input_buffer()
    conexion.write(b"i\n")
    fin = time.time() + espera
    datos = b""
    while time.time() < fin:
        datos += conexion.read(conexion.in_waiting or 1)
        if b"Posicion actual" in datos:
            return True
    return False


def _explicar_error(puerto, error):
    print(f"No se pudo abrir {puerto}: {error}")
    mensaje = str(error).lower()
    if "permission" in mensaje or "permiso" in mensaje:
        print("  Tu usuario no tiene permiso sobre el puerto. Ejecuta:")
        print("    sudo usermod -aG dialout $USER")
        print("  y luego cierra sesión, o lanza el script con:  sg dialout -c \"...\"")
    elif "busy" in mensaje or "ocupado" in mensaje:
        print("  El puerto está ocupado: cierra el monitor Serie del IDE de Arduino.")


def abrir_torreta(puerto=None, nombre_script="script.py"):
    """Devuelve la conexión Serial con la torreta o termina el programa con un aviso claro."""
    candidatos = [puerto] if puerto else listar_candidatos()

    if not candidatos:
        print("ERROR: no hay ningún puerto USB serie conectado.")
        print("Conecta la ESP32 de la torreta por USB y comprueba con:")
        print("  python3 -m serial.tools.list_ports -v")
        sys.exit(1)

    probados = []
    for dispositivo in candidatos:
        conexion = serial.Serial()
        conexion.port = dispositivo
        conexion.baudrate = VELOCIDAD_BAUD
        conexion.timeout = 0.2
        # Líneas de control desactivadas: evita dejar otras placas en reset o en modo carga
        conexion.dtr = False
        conexion.rts = False
        try:
            conexion.open()
        except serial.SerialException as e:
            _explicar_error(dispositivo, e)
            probados.append(f"{dispositivo}: no se pudo abrir")
            continue

        # La ESP32 puede reiniciarse al abrir el puerto; esperamos a que arranque
        time.sleep(2.5)
        if responde_como_torreta(conexion):
            print(f"Torreta encontrada en {dispositivo} ({describir_puerto(dispositivo)})")
            conexion.timeout = 1
            return conexion

        conexion.close()
        probados.append(f"{dispositivo} ({describir_puerto(dispositivo)}): no responde como torreta")

    print("ERROR: no encontré la ESP32 de la torreta.")
    for linea in probados:
        print(f"  - {linea}")
    print("Comprueba que la ESP32 de la torreta esté conectada por USB al portátil")
    print("y que tenga grabado ArduinoESP32/torreta_ESP32/torreta_ESP32.ino.")
    print(f"Para forzar un puerto:  PUERTO_ESP32=/dev/ttyUSB1 python3 {nombre_script}")
    sys.exit(1)
