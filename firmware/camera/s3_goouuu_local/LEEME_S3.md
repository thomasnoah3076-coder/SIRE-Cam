# Cámara GOOUUU ESP32-S3-CAM (N16R8) para MOLINAABRIL

Variante independiente para la **ESP32-S3-CAM** en la otra PC. No modifica
`firmware/camera/iphone/` ni la variante del hotspot de iPhone.

## Placa

- GOOUUU ESP32-S3-CAM
- Módulo ESP32-S3-WROOM-1 **N16R8**
- 16 MB flash, 8 MB PSRAM **OPI**
- Cámara DVP: **OV3660** (detectado en la placa probada); el sketch también
  soporta OV2640/OV5640.
- Puertos USB-C: **TTL** (CH340/CH343, USB-serial) y **OTG** (USB nativo)

## Configuración usada

- Modelo de cámara: `CAMERA_MODEL_ESP32S3_EYE`
- FQBN de compilación (en `fqbn.txt`):

```text
esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=huge_app
```

- WiFi: **MOLINAABRIL** (la otra PC). La variante `s3_goouuu` es la misma
  placa configurada para `iPhone de Santiago`.
- Sensor probado: **OV3660**.
- Ajustes de imagen al arrancar: brillo 2, saturación 0, ganancia AWB 1,
  AEC2 1, nivel AE 1, balance de blancos soleado. Se pueden cambiar desde
  la web de la cámara.

## Estructura

La carpeta ya se llama `CameraWebServer/`, igual que el `.ino`, así que
Arduino IDE la abre sin moverla. Las credenciales reales van en
`CameraWebServer/camera_secrets.h`, ignorado por Git.

## Grabar

### Con el repositorio (Linux)

```bash
./firmware/compilar.sh camara s3_goouuu_local --subir --puerto /dev/ttyUSB1
```

### Con Arduino IDE

1. Abrir `CameraWebServer/CameraWebServer.ino`.
2. Placa: **ESP32S3 Dev Module**.
3. Flash Size: **16MB (128Mb)**.
4. PSRAM: **OPI PSRAM**.
5. Partition Scheme: **Huge APP (3MB No OTA/1MB SPIFFS)**.
6. Puerto: el del USB-C **TTL** (CH340/CH343).
7. Modo descarga: mantener **BOOT**, pulsar **RST**, soltar **BOOT**.

## Alimentación

- Usar un solo USB-C a la vez (TTL **o** OTG), no ambos.
- No conectar USB y una fuente externa de 5 V al mismo tiempo.
- La cámara va conectada al conector DVP de la placa; revisar que el flex
  quede bien asentado.
