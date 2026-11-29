#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prueba de la torreta ESP32 (pan / tilt).

Hace tres cosas:
  1. Comprueba que el firmware nuevo responde al comando "i".
  2. Centra la torreta y hace un barrido suave en horizontal y vertical.
  3. Abre un modo interactivo para moverla manualmente.

Uso:
    python3 probar_torreta.py
    python3 probar_torreta.py --puerto /dev/ttyUSB0
    python3 probar_torreta.py --sin-barrido --sin-interactivo
"""

import argparse
import sys
import time

from torreta_serial import abrir_torreta

# Deben coincidir con torreta_ESP32.ino
PAN_MIN, PAN_MAX = 10, 170
TILT_MIN, TILT_MAX = 20, 160


# ---------------------------------------------------------------------------
# Utilidades de comunicación
# ---------------------------------------------------------------------------
def leer_respuesta(esp32, timeout=1.0):
    """Lee todo lo que la ESP32 envíe durante 'timeout' segundos."""
    fin = time.time() + timeout
    datos = b""
    while time.time() < fin:
        if esp32.in_waiting:
            datos += esp32.read(esp32.in_waiting)
            fin = time.time() + 0.2   # espera un poco tras el último byte
        else:
            time.sleep(0.02)
    return datos.decode("utf-8", errors="replace").strip()


def enviar(esp32, comando):
    esp32.write(f"{comando}\n".encode("utf-8"))


def mover(esp32, pan, tilt, espera):
    pan = max(PAN_MIN, min(PAN_MAX, pan))
    tilt = max(TILT_MIN, min(TILT_MAX, tilt))
    enviar(esp32, f"{pan},{tilt}")
    print(f"  -> pan={pan:3d}  tilt={tilt:3d}")
    time.sleep(espera)


def comprobar_firmware(esp32):
    """Pregunta la posición actual para verificar el protocolo."""
    banner = leer_respuesta(esp32, 0.6)
    if "Torreta" in banner:
        print("La placa arrancó correctamente.")

    esp32.reset_input_buffer()
    enviar(esp32, "i")
    respuesta = leer_respuesta(esp32, 1.5)

    if "Posicion actual" in respuesta:
        print(f"Firmware OK -> {respuesta.splitlines()[-1]}")
        return True

    print("AVISO: la ESP32 no respondió al comando 'i'.")
    print("       Puede que tengas el firmware antiguo (solo W/A/S/D).")
    print("       Vuelve a flashear ArduinoESP32/torreta_ESP32/torreta_ESP32.ino")
    return False


# ---------------------------------------------------------------------------
# Pruebas
# ---------------------------------------------------------------------------
def tramo(inicio, fin, paso):
    """Lista de ángulos desde 'inicio' hasta 'fin', incluyendo el final."""
    if inicio <= fin:
        valores = list(range(inicio, fin + 1, paso))
    else:
        valores = list(range(inicio, fin - 1, -paso))
    if valores[-1] != fin:
        valores.append(fin)
    return valores


def barrido(esp32, paso, espera):
    """Barrido suave dentro de los límites de seguridad."""
    print("\n[1/3] Centrando la torreta...")
    mover(esp32, 90, 90, espera)

    print("\n[2/3] Barrido horizontal...")
    for pan in tramo(90, 150, paso) + tramo(150 - paso, 30, paso):
        mover(esp32, pan, 90, espera)
    mover(esp32, 90, 90, espera)

    print("\n[3/3] Barrido vertical...")
    for tilt in tramo(90, 130, paso) + tramo(130 - paso, 50, paso):
        mover(esp32, 90, tilt, espera)
    mover(esp32, 90, 90, espera)

    print("\nBarrido terminado. La torreta quedó centrada en 90,90.")


def modo_interactivo(esp32):
    """Permite mover la torreta a mano por consola."""
    print("\nModo interactivo. Comandos:")
    print("  w / s        inclinar arriba / abajo")
    print("  a / d        girar izquierda / derecha")
    print("  c            centrar")
    print("  120,60       ir a un ángulo absoluto (pan,tilt)")
    print("  i            mostrar posición actual")
    print("  q            salir")
    print()

    while True:
        try:
            comando = input("torreta> ").strip()
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            print()
            break

        if not comando:
            continue
        if comando.lower() in ("q", "salir", "exit"):
            break

        enviar(esp32, comando)

        # Tras cualquier movimiento pedimos la posición real
        if comando.lower() != "i":
            time.sleep(0.15)
            enviar(esp32, "i")

        respuesta = leer_respuesta(esp32, 0.7)
        if respuesta:
            print(respuesta)


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Prueba de la torreta ESP32 (pan/tilt).")
    parser.add_argument("-p", "--puerto", help="Puerto serie, ej. /dev/ttyUSB0")
    parser.add_argument("--paso", type=int, default=10,
                        help="Grados por paso del barrido (2-45, por defecto 10)")
    parser.add_argument("--espera", type=float, default=0.6,
                        help="Segundos entre pasos (por defecto 0.6)")
    parser.add_argument("--sin-barrido", action="store_true",
                        help="No hacer el barrido inicial")
    parser.add_argument("--sin-interactivo", action="store_true",
                        help="Salir al terminar el barrido")
    args = parser.parse_args()

    if not 2 <= args.paso <= 45:
        print("ERROR: --paso debe estar entre 2 y 45 grados.")
        sys.exit(1)
    if args.espera < 0.1:
        print("ERROR: --espera debe ser al menos 0.1 segundos.")
        sys.exit(1)

    esp32 = abrir_torreta(args.puerto, "probar_torreta.py")

    try:
        comprobar_firmware(esp32)

        if not args.sin_barrido:
            print("\nVas a ver movimiento en la torreta. Ctrl+C para detener.")
            barrido(esp32, args.paso, args.espera)

        if not args.sin_interactivo:
            modo_interactivo(esp32)

    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario.")

    finally:
        # Dejar la torreta centrada antes de cerrar
        try:
            enviar(esp32, "90,90")
            time.sleep(0.3)
        except Exception:
            pass
        esp32.close()
        print("Puerto cerrado. Torreta centrada.")


if __name__ == "__main__":
    main()
