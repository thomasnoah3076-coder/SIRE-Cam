#!/usr/bin/env python3
"""Busca la ESP32-CAM en la red local y devuelve su URL de stream.

Prueba el endpoint /capture de cada host de la subred y comprueba que la
respuesta sea un JPEG. Es rápido en redes pequeñas (hotspot /28) y aceptable
en una /24. Si no encuentra nada, avisa por stderr y sale con error para no
arrancar el panel apuntando a una IP vieja.
"""
import concurrent.futures
import ipaddress
import subprocess
import sys
import urllib.request

TIMEOUT = 0.8
MAX_HILOS = 64


def red_local():
    """CIDR de la interfaz con la ruta por defecto, p. ej. 172.20.10.5/28."""
    try:
        salida = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show"], text=True)
    except Exception:
        return "192.168.101.0/24"
    for linea in salida.splitlines():
        partes = linea.split()
        if "inet" not in partes:
            continue
        if partes[1] == "lo":
            continue
        indice = partes.index("inet")
        return partes[indice + 1]
    return "192.168.101.0/24"


def es_camara(ip):
    try:
        with urllib.request.urlopen(f"http://{ip}/capture", timeout=TIMEOUT) as r:
            if r.status != 200:
                return None
            tipo = r.headers.get("Content-Type", "")
            if not tipo.startswith("image/jpeg"):
                return None
            if r.read(2) != b"\xff\xd8":
                return None
            return ip
    except Exception:
        return None


def main():
    try:
        red = ipaddress.ip_network(red_local(), strict=False)
    except ValueError:
        print("No se pudo leer la red local.", file=sys.stderr)
        sys.exit(1)
    if red.num_addresses > 512:
        red = ipaddress.ip_network(f"{red.network_address}/24", strict=False)

    hosts = [str(h) for h in red.hosts()]
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_HILOS) as ex:
        for ip in ex.map(es_camara, hosts):
            if ip:
                print(f"http://{ip}:81/stream")
                return
    print("ESP32-CAM no encontrada en la red.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
    sys.exit(0)
