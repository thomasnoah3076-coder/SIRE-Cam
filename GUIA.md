# Guía desde cero: SIRE-Cam

Montaje y puesta en marcha del reconocimiento facial con torreta pan/tilt,
cámara ESP32-CAM y panel web local. Todos los datos biométricos se quedan en tu
ordenador: el panel solo escucha en `127.0.0.1:5000` y no usa internet ni CDN.

## Qué vas a montar

```
   iPhone (hotspot 2.4 GHz) .......... ESP32-CAM (vídeo por WiFi)
                                             |
                                       5 V / 2 A
                                             |
   Portátil ──USB──> ESP32 WROOM ──PWM──> Servo PAN (GPIO18)
       |                  |           └──> Servo TILT (GPIO19)
       └── panel web 127.0.0.1:5000
```

- La **torreta** va por USB al portátil (puerto serie, 115200 baudios).
- La **cámara** solo necesita alimentación: el vídeo llega por WiFi.
- El **panel** abre el stream, detecta caras con YuNet, identifica con SFace y
  mueve la torreta para mantener centrada a la persona elegida.

## 1. Material

| Pieza | Detalle |
|---|---|
| ESP32-CAM | AI-Thinker, con cámara OV2640/OV3660 y PSRAM |
| ESP32 WROOM-32D | Placa de desarrollo para los servos |
| 2 servos | SG90 o MG90S (pan y tilt) |
| Soporte pan/tilt | Con abrazaderas para los servos |
| Fuente 5 V | 2 A mínimo; mejor 3 A y condensador de 470–1000 µF |
| Programador USB-serie | FTDI FT232R, CH340 o CP2102 (la ESP32-CAM no lleva USB) |
| Cables | Jumper macho-hembra y USB corto y firme |
| iPhone | Punto de acceso personal con "Máxima compatibilidad" |

No alimentes los servos desde el pin `3V3` de la ESP32. El GND debe ser común
entre fuente, placas y servos.

## 2. Cableado

### Torreta

| Señal | ESP32 WROOM |
|---|---|
| Servo PAN | GPIO18 |
| Servo TILT | GPIO19 |
| VCC servos | 5 V de la fuente |
| GND servos | GND común |

Límites de seguridad del firmware y del panel: **PAN 10–170°**, **TILT 20–160°**.
Nunca fuerces los servos más allá de su recorrido mecánico.

### Cámara

| Pin ESP32-CAM | Conexión |
|---|---|
| `5V` | Fuente 5 V / 2 A |
| `GND` | GND común |
| `U0R` / `U0T` | TX / RX del programador (cruzados) |
| `GPIO0` | A GND **solo durante la grabación** |

Para grabar: une `GPIO0` a GND, pulsa RESET, graba, retira el puente y vuelve a
pulsar RESET. Si alimentas la cámara con una fuente externa, usa el programador
solo para TX, RX y GND; no conectes dos alimentaciones a la vez.

## 3. Software base

Requisitos: Linux, Python 3.10 o posterior, y `arduino-cli` (o Arduino IDE 2.x).

```bash
git clone git@github.com:thomasnoah3076-coder/SIRE-Cam.git
cd SIRE-Cam

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Los modelos `modelos/face_detection_yunet_2023mar.onnx` y
`modelos/face_recognition_sface_2021dec.onnx` ya están en el repositorio.

### arduino-cli

```bash
curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | sh
arduino-cli config init
arduino-cli core update-index
arduino-cli core install esp32:esp32
```

Comprueba que aparece la placa de la cámara:

```bash
arduino-cli board listall | grep -i 'AI Thinker ESP32-CAM'
```

La librería `ESP32Servo` ya está incluida en `firmware/turret/libraries/`; el
script de compilación la usa automáticamente.

## 4. Grabar la torreta

Con la ESP32 de los servos conectada por USB (normalmente `/dev/ttyUSB0`):

```bash
./firmware/compilar.sh torreta --subir --puerto /dev/ttyUSB0
```

El script copia el sketch a una carpeta temporal con el nombre correcto, porque
Arduino exige que la carpeta se llame igual que el `.ino`.

Prueba el cableado y el sentido de giro **sin cámara**:

```bash
python3 scripts/probar_torreta.py
```

Centra en 90/90, barre pan y tilt, y abre un modo interactivo con `w/a/s/d`,
`c`, `i`, `120,60` y `q`. Si un eje gira al revés, invierte el montaje del servo
o el signo del paso en el script correspondiente.

Protocolo serie del firmware:

| Comando | Acción |
|---|---|
| `90,90\n` | Ángulos absolutos pan,tilt |
| `w` / `s` | Tilt arriba / abajo |
| `a` / `d` | Pan izquierda / derecha |
| `c` | Centrar |
| `i` | Informar posición |

## 5. Grabar la cámara

### 5.1 Preparar la red

La ESP32 solo conecta a **2.4 GHz**. En el iPhone:

1. Ajustes → Punto de acceso personal → activa **Máxima compatibilidad**.
2. Comprueba que el hotspot emite en 2.4 GHz (canal 1–11). Si el portátil ve el
   canal 149, sigue en 5 GHz y la cámara no podrá conectarse.

### 5.2 Configurar las credenciales

El sketch está en `firmware/camera/iphone/CameraWebServer/`, con la carpeta ya
nombrada como exige Arduino. Las credenciales van en un archivo aparte que Git
ignora:

```bash
cd firmware/camera/iphone/CameraWebServer
cp camera_secrets.h.example camera_secrets.h
nano camera_secrets.h
```

Escribe el SSID y la contraseña reales del hotspot:

```cpp
const char *ssid = "YOUR_WIFI_SSID";
const char *password = "YOUR_WIFI_PASSWORD";
```

`camera_secrets.h` está en `.gitignore`, así que no se sube al repositorio.
También puedes abrir `CameraWebServer.ino` directamente en Arduino IDE.

### 5.3 Compilar y grabar

Con `GPIO0` a GND y la cámara alimentada por la tarjeta programadora:

```bash
./firmware/compilar.sh camara iphone --subir --puerto /dev/ttyUSB1
```

El puerto del programador suele ser `/dev/ttyUSB1` si la torreta ocupa el
`ttyUSB0`. Después retira el puente de `GPIO0`, pulsa RESET y abre el monitor:

```bash
arduino-cli monitor -p /dev/ttyUSB1 -c baudrate=115200
```

Debe aparecer algo como:

```
WiFi conectado
IP de la camara: 172.20.10.2
Stream: http://172.20.10.2:81/stream
Camara lista.
```

Apunta la IP: en un hotspot de iPhone suele ser `172.20.10.2`, pero puede
cambiar. El panel la busca solo.

### 5.4 Si la cámara se reinicia o da 0 fps

La AI-Thinker no tiene USB: se alimenta y se graba con la tarjeta programadora.
Comprueba que su selector esté en **5 V** y que el pin `5V` llegue al pin `5V`
de la cámara, no solo TX/RX/GND. La GOOUUU S3-CAM sí tiene USB-C; su
diagnóstico está en el apartado 5.5.

Los errores `sccb-ng ... fail`, `ov3660: set_sensor_pll FAILED`,
`Camera init failed with error 0x20002`, `frame buffer malloc failed` o
`RTCWDT_RTC_RESET` casi siempre son de alimentación o del flex:

1. Fuente de 5 V / 2 A dedicada y cable USB corto y firme.
2. Condensador de 470–1000 µF entre 5 V y GND junto a la placa.
3. Reasienta el flex de la cámara y comprueba que entra hasta el fondo.
4. Placa **AI Thinker ESP32-CAM** y partición **Huge APP**.
5. Para antena externa hay que mover la resistencia de 0 Ω al conector IPEX;
   por software no se cambia.
6. Aleja la cámara de los servos y de la fuente de los servos: los picos de
   corriente reinician la placa.

Si aparece `frame buffer malloc failed`, la PSRAM no recibe suficiente tensión:
revisa el selector 5 V/3.3 V del programador antes de cambiar el firmware.

### 5.5 GOOUUU ESP32-S3-CAM (N16R8)

Esta placa sustituye a la AI-Thinker cuando se quiere más resolución y PSRAM
de 8 MB. Tiene dos USB-C: **TTL** (CH340/CH343) y **OTG** (USB nativo). Usa
uno solo a la vez; para grabar, el **TTL**.

- Módulo: ESP32-S3-WROOM-1 **N16R8** (16 MB flash, 8 MB PSRAM OPI).
- Sensor: **OV3660** (el sketch también acepta OV2640/OV5640).
- Modelo de cámara en `board_config.h`: `CAMERA_MODEL_ESP32S3_EYE`.
- FQBN en `firmware/camera/s3_goouuu/fqbn.txt`:
  `esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=huge_app`.
- Red: **iPhone de Santiago** (2.4 GHz, "Máxima compatibilidad").

Para grabar:

1. Conecta el USB-C **TTL** al portátil.
2. Mantén **BOOT**, pulsa **RST** y suelta **BOOT**.
3. Ejecuta:

   ```bash
   ./firmware/compilar.sh camara s3_goouuu --subir --puerto /dev/ttyUSB1
   ```

   Si la torreta ocupa `ttyUSB0`, la cámara suele quedar en `ttyUSB1`. Si
   aparece como `ttyACM0`, usa ese puerto.
4. Abre el monitor a **115200** y copia la IP del mensaje
   `Stream: http://<CAMERA_IP>:81/stream`.
5. Arranca el panel con esa URL:

   ```bash
   CAMARA_URL=http://<CAMERA_IP>:81/stream ./iniciar.sh
   ```

La variante `s3_goouuu_local` es la misma placa configurada para `MOLINAABRIL`
(la otra PC). No mezcles los `camera_secrets.h`.

## 6. Arrancar el panel

```bash
./iniciar.sh
```

El script busca la cámara en la red actual probando `/capture` en cada host y
arranca el panel. Abre <http://127.0.0.1:5000>. Si la cámara aún no está, el
panel arranca igualmente y se reconecta solo cuando aparezca.

También puedes fijar la URL a mano:

```bash
CAMARA_URL=http://172.20.10.2:81/stream ./iniciar.sh
```

o arrancar directamente:

```bash
source .venv/bin/activate
cp web/config.example.json web/config.json   # solo la primera vez
python3 web/app.py
```

El panel funciona con la torreta desconectada (modo solo vídeo) y reintenta el
puerto serie cada 5 segundos.

## 7. Registrar rostros

1. En **U3 · Memoria de rostros**, elige un zócalo libre y pulsa **REGISTRAR**.
2. Mira a la cámara con buena luz, sin taparte la cara y con **una sola cara**
   en el encuadre. Se toman 25 capturas con progreso en vivo.
3. Repite para cada persona (hasta 5). Los embeddings se guardan en
   `rostros/<nombre>.npy` y las miniaturas en `rostros/muestras/`.
4. Pulsa **SEGUIR** en la persona que quieras seguir: la torreta pasa a **AUTO**.
5. **BORRAR** elimina el registro y la miniatura, con confirmación.

Los `.npy` son compatibles con `scripts/registrar_rostro.py` y `scripts/reconocer_rostro.py`, en
ambos sentidos.

## 8. Modos y ajustes

| Elemento | Comportamiento |
|---|---|
| AUTO | Sigue a la persona seleccionada; si no hay selección, no se mueve |
| MANUAL | Cruceta, flechas del teclado y deslizadores PAN/TILT |
| PARO | Detiene el movimiento y desactiva AUTO |
| PAN / TILT | 10–170° / 20–160°, siempre saturados |
| Zona muerta | 35 px alrededor del centro |
| Suavizado | EMA con `ALFA_SUAVIZADO=0.15` |
| Adquisición | Confirma tras `VISTOS_MIN=3` detecciones |
| Velocidad | Máximo `PASO_MAX=0.5°` por ciclo (unos 10°/s) |
| Identidad | Similitud ≥ 0.55, o ≥ 0.45 con 0.10 de margen sobre la siguiente |

La similitud es coseno calculado con NumPy; **no** se usa
`cv2.FaceRecognizerSF.match()`. YuNet se ejecuta en cada fotograma y SFace solo
al aparecer una cara y después cada 6 fotogramas; entre medias la identidad se
mantiene por proximidad de cajas y tolera fallos aislados de detección.

El seguimiento rechaza saltos compatibles con un cambio de identidad
(`SALTO_MAX=45 px`, `CONFIRMAR_SALTO=3`, `RADIO_CANDIDATO=24 px`), así que un
cambio brusco de persona no arrastra la torreta.

## 9. Pruebas

```bash
python3 -m unittest discover -s tests -v
```

Deben pasar todas las pruebas del filtro, del límite de velocidad y de la
reconexión del puerto serie. Para una prueba real sin abrir el panel:

```bash
CAMARA_URL=http://<ip>:81/stream python3 scripts/seg_ros.py
```

## 10. Lista para la presentación

1. Carga el iPhone y deja el hotspot encendido con **Máxima compatibilidad**.
2. Conecta el portátil solo al hotspot (no a la WiFi de casa).
3. Alimenta la cámara y espera a que el monitor serie muestre su IP.
4. Conecta la torreta por USB y comprueba que responde a `i`.
5. Arranca `./iniciar.sh` y abre <http://127.0.0.1:5000>.
6. Verifica vídeo, FPS y que la torreta figura como conectada.
7. Registra o comprueba la persona de la demo y pulsa **SEGUIR**.
8. Haz una prueba de ±8° y confirma que corrige en el sentido correcto.
9. Deja el panel en **MANUAL**, 90/90 y sin selección antes de empezar.
10. Evita que el iPhone bloquee el hotspot por inactividad.

## 11. Problemas frecuentes

| Síntoma | Causa / solución |
|---|---|
| `Permission denied: /dev/ttyUSB0` | Añade tu usuario a `dialout` y vuelve a iniciar sesión |
| `No module named cv2` | Activa `.venv` e instala `requirements.txt` |
| Los servos no se mueven | Puerto equivocado o firmware que no acepta `PAN,TILT` |
| La cámara no conecta | Red de 5 GHz, clave incorrecta o falta "Máxima compatibilidad" |
| La cámara no aparece en la red | Está en otra WiFi, sin antena o reiniciándose por falta de corriente |
| `Camera init failed with error 0x...` | Placa mal elegida, flex flojo o alimentación insuficiente |
| Reinicios al mover los servos | Fuente corta, falta GND común o falta condensador |
| Vídeo a tirones | Baja resolución en el sketch (QVGA) y acerca el router/iPhone |
| "Address already in use" | Otro proceso escucha en 5000; termina ese PID concreto |
| La torreta nunca conecta | Otro programa tiene el puerto (monitor serie del IDE) |
| Identidad inestable | Una sola cara, buena luz y sin taparte; vuelve a registrar |
| El panel no abre | Es solo local: usa `http://127.0.0.1:5000`, no la IP del portátil |

## 12. Privacidad y repositorio

- Fotos, embeddings (`rostros/*.npy`), `web/config.json`, `panel_local/config.json`,
  credenciales y copias de firmware están excluidos por `.gitignore`.
- `camera_secrets.h` también está excluido: es el sitio para tus credenciales
  reales. El repositorio solo guarda `camera_secrets.h.example`.
- `backups/` está excluido completo: contiene binarios y capturas locales.
- Antes de cada commit, revisa `git status --short` y no subas datos
  biométricos ni claves.
- El panel no se expone a la red: escucha únicamente en `127.0.0.1`.

## 13. Mapa del proyecto

| Ruta | Contenido |
|---|---|
| `firmware/turret/esp32/` | Firmware de los servos |
| `firmware/camera/default/` | Sketch base de la ESP32-CAM (placeholders) |
| `firmware/camera/iphone/CameraWebServer/` | Sketch listo para Arduino IDE (hotspot de iPhone) |
| `firmware/camera/iphone/CameraWebServer/camera_secrets.h.example` | Plantilla de credenciales |
| `firmware/camera/s3_goouuu/CameraWebServer/` | GOOUUU ESP32-S3-CAM N16R8 (hotspot de iPhone) |
| `firmware/camera/s3_goouuu_local/CameraWebServer/` | Variante S3 para la red MOLINAABRIL |
| `firmware/camera/sam/`, `sihsas/` | Otras variantes de red |
| `firmware/compilar.sh` | Compila y graba sin pelear con los nombres de carpeta |
| `modelos/` | YuNet y SFace |
| `web/` | Panel Flask, cámara, visión y torreta |
| `panel_local/` | Copia del panel para la otra PC (puerto 5001) |
| `backups/` | Copias locales de firmware y capturas (ignoradas por Git) |
| `web/detectar_camara.py` | Busca la cámara en la red local |
| `iniciar.sh` | Arranque del panel con detección de cámara |
| `rostros/` | Registros locales (no versionados) |
| `tests/` | Pruebas del suavizado y del límite de velocidad |
| `scripts/seg_ros.py`, `scripts/seguir_figura_linea.py` | Scripts de escritorio originales |
