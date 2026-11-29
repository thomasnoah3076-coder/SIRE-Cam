# Torreta ESP32 + ESP32-CAM

Proyecto de torreta pan/tilt controlada por una ESP32 WROOM-32D, con
seguimiento visual mediante una ESP32-CAM (AI-Thinker) que transmite por WiFi.

Guía completa desde cero (material, cableado, firmware y presentación):
[GUIA.md](GUIA.md).

## Requisitos

- Python 3.10 o posterior y las dependencias de `requirements.txt`.
- Arduino IDE o `arduino-cli` con el core ESP32 instalado para cargar firmware.
- Una ESP32-CAM y una ESP32 para los servos; la cámara usa WiFi de 2.4 GHz.
- Linux: el usuario debe tener acceso al puerto serie (por ejemplo, pertenecer
  al grupo `dialout`).

Los datos de registro facial, la configuración local, los entornos virtuales,
las credenciales WiFi y las copias de firmware locales están excluidos del
repositorio. Configura los sketches con tu red antes de flashearlos.

## Contenido

| Ruta | Descripción |
|---|---|
| `firmware/turret/esp32/` | Firmware de los servos (pan GPIO18, tilt GPIO19) |
| `firmware/turret/libraries/ESP32Servo/` | Librería ESP32Servo incluida |
| `firmware/camera/default/` | Sketch base para ESP32-CAM AI-Thinker |
| `firmware/camera/iphone/CameraWebServer/` | Variante para hotspot de iPhone, lista para Arduino IDE |
| `firmware/camera/s3_goouuu/CameraWebServer/` | GOOUUU ESP32-S3-CAM N16R8 para el hotspot de iPhone |
| `firmware/camera/s3_goouuu_local/CameraWebServer/` | Variante S3 para la red MOLINAABRIL (otra PC) |
| `firmware/camera/sam/` | Variante alternativa de cámara |
| `firmware/camera/sihsas/` | Variante con diagnóstico WiFi |
| `firmware/compilar.sh` | Compila y graba los sketches (copia temporal con el nombre correcto) |
| `modelos/` | Modelos YuNet y SFace requeridos por visión |
| `rostros/` | Directorio local de registros; fotos y embeddings no se versionan |
| `scripts/` | Scripts de escritorio: prueba de torreta, rostros y seguimiento de figuras |
| `scripts/seg_ros.py` | Seguimiento de rostros |
| `scripts/seguir_figura_linea.py` | Seguimiento de triángulo / cuadrado / círculo |
| `scripts/probar_torreta.py` | Prueba de cableado: centra, barre y permite mover a mano |
| `scripts/torreta_serial.py` | Módulo común: busca la torreta y solo acepta el puerto que responde `Posicion actual` |
| `scripts/deteccion_figuras.py` | Detección de figuras dibujadas a mano (usado por `scripts/seguir_figura_linea.py`) |
| `web/` | Panel web local: rostros + vídeo + torreta (`python3 web/app.py` → <http://127.0.0.1:5000>) |
| `panel_local/` | Copia del panel para la otra PC (puerto 5001, solo vídeo por defecto) |
| `web/detectar_camara.py` | Busca la ESP32-CAM en la red actual |
| `iniciar.sh` | Arranca el panel detectando la cámara |
| `tests/` | Pruebas unitarias de seguimiento y control |

## 1. Preparar Python

Desde la raíz del repositorio, crea el entorno virtual e instala las dependencias:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Comprueba que OpenCV abre ventanas:

```bash
python3 -c "import cv2; print(cv2.__version__)"
```

### Permiso del puerto USB

Tu usuario debe pertenecer al grupo `dialout`:

```bash
sudo usermod -aG dialout $USER
```

Después **cierra sesión y vuelve a entrar** (o reinicia). Para ver el puerto:

```bash
python3 -m serial.tools.list_ports -v
```

Normalmente será `/dev/ttyUSB0` (CP2102/CH340) o `/dev/ttyACM0`.

## 2. Flashear la ESP32 de los servos

1. Arduino IDE 2.x con el core **ESP32 3.x** instalado.
2. Copia `firmware/turret/libraries/ESP32Servo` a `~/Arduino/libraries/`
   (o instala *ESP32Servo* desde el Library Manager).
3. Abre `firmware/turret/esp32/torreta_ESP32.ino`.
4. Placa: **ESP32 Dev Module**. Puerto: el que aparezca.
5. Sube el sketch.

Protocolo Serial (115200 baudios):

| Comando | Acción |
|---|---|
| `90,90\n` | Ángulos absolutos pan,tilt |
| `w` / `s` | Inclinar arriba / abajo |
| `a` / `d` | Girar izquierda / derecha |
| `c` | Centrar |
| `i` | Informar posición actual |

## 3. Flashear la cámara

### 3.1 ESP32-CAM AI-Thinker

1. Entra en `firmware/camera/iphone/CameraWebServer/`.
2. Copia `camera_secrets.h.example` a `camera_secrets.h` y escribe ahí el SSID
   y la contraseña de tu red. El archivo real está ignorado por Git.
3. Abre `CameraWebServer.ino`; la carpeta ya se llama igual que el sketch.
4. Placa: **AI Thinker ESP32-CAM**.
5. Partition Scheme: **Huge APP (3MB No OTA/1MB SPIFFS)**.
6. Sube el sketch **sin** la ESP32 de los servos conectada (para no confundir puertos).
7. Abre el monitor Serie a **115200** y espera:

```
WiFi conectado
IP de la cámara: <CAMERA_IP>
Stream: http://<CAMERA_IP>:81/stream
```

> El ESP32 solo conecta a **2.4 GHz**. En el hotspot del iPhone activa
> **"Máxima compatibilidad"**. La IP cambia según el hotspot: cópiala del monitor Serie.

> Atajo con `arduino-cli`: tras crear `camera_secrets.h`, ejecuta
> `./firmware/compilar.sh camara iphone --subir --puerto /dev/ttyUSB1`.
> Al grabar, `GPIO0` debe estar unido a GND; retíralo y pulsa RESET al terminar.

> La ESP32-CAM no tiene USB. Se alimenta y se graba con la tarjeta
> programadora: `5V` y `GND` a la cámara, más `TX`/`RX` cruzados para grabar.
> Comprueba que el selector de la programadora esté en **5 V**, no en 3.3 V.

### 3.2 GOOUUU ESP32-S3-CAM (N16R8)

La placa tiene dos USB-C: **TTL** (CH340/CH343) y **OTG** (USB nativo). Usa uno
solo a la vez. Para grabar y ver el monitor serie, usa el **TTL**.

1. Entra en `firmware/camera/s3_goouuu/`.
2. Copia `CameraWebServer/camera_secrets.h.example` a
   `CameraWebServer/camera_secrets.h` y escribe el SSID y la contraseña.
3. Conecta el USB-C **TTL** al portátil.
4. Mantén **BOOT**, pulsa **RST** y suelta **BOOT** para entrar en modo descarga.
5. Compila y graba:

   ```bash
   ./firmware/compilar.sh camara s3_goouuu --subir --puerto /dev/ttyUSB1
   ```

   El FQBN se lee de `firmware/camera/s3_goouuu/fqbn.txt`:
   `esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=huge_app`.
6. Abre el monitor a **115200** y espera la IP:
   `Stream: http://<CAMERA_IP>:81/stream`.
7. Arranca el panel:

   ```bash
   CAMARA_URL=http://<CAMERA_IP>:81/stream ./iniciar.sh
   ```

> La variante `s3_goouuu_local` es la misma placa configurada para la red
> `MOLINAABRIL` de la otra PC. No la uses en este portátil salvo que cambies
> `camera_secrets.h`.

## 4. Ejecutar los scripts

Indica la dirección de la cámara mediante una variable de entorno:

```bash
export CAMARA_URL="http://<CAMERA_IP>:81/stream"
export PUERTO_ESP32="/dev/ttyUSB0"   # opcional, si la autodetección falla

python3 scripts/seg_ros.py
# o
python3 scripts/seguir_figura_linea.py
```

- `scripts/seg_ros.py`: detecta rostros y mantiene la cara centrada. `q` para salir.
- `scripts/seguir_figura_linea.py`: `1` triángulo, `2` cuadrado, `3` círculo, `q` salir.

Ajuste del seguimiento (al inicio de cada script):

| Parámetro | Valor | Efecto |
|---|---|---|
| `ZONA_MUERTA` | 30 px | Margen alrededor del centro donde no se mueve (evita temblores) |
| `GANANCIA` | 0.03 °/px | Más alto = reacciona más rápido, pero puede oscilar |
| `PASO_MAX` | 3° | Tope de grados por orden |
| `INTERVALO_ORDENES` | 0.1 s | Tiempo mínimo entre órdenes a los servos |

Los scripts procesan siempre la imagen más reciente del stream (descartan las
atrasadas) y, si hay varios rostros, siguen el más grande.

Si los servos giran al revés, invierte el signo del paso en el eje correspondiente
(los servos pueden estar montados en espejo). Con el montaje actual el sentido
es correcto.

### Detección de figuras (`scripts/deteccion_figuras.py`)

Diseñada para dibujos a mano (lápiz o marcador) sobre papel, aunque tengan
esquinas sin cerrar, varias pasadas o renglones:

1. Umbral adaptativo para separar la tinta del papel.
2. Agrupa trazos cercanos y toma su envolvente convexa (cierra los huecos).
3. Valida que sea un contorno dibujado: tinta en casi todo el perímetro,
   interior sin tinta, e interior de papel uniforme y tan claro como el papel
   que lo rodea (descarta manos y caras, y funciona aunque haya una ventana).
4. Clasifica: 3 vértices = triángulo (también con una punta achatada),
   4 vértices con esquinas de 55°–125° = cuadrado, contorno redondo = círculo.

Resultados medidos con la cámara real:

| Figura | Detección (seguimiento en vivo) | Falsos positivos (108 imágenes grabadas) |
|---|---|---|
| Triángulo | 89 % | 0 % |
| Cuadrado | 92 % | 0 % |
| Círculo | 84 % | 0 % |

Consejos: la figura debe verse **completa** (si sale cortada por el borde no se
detecta), a 40–60 cm, y mejor con trazo grueso. Los umbrales están en
`PARAMS` al inicio del módulo. En la ventana, la figura buscada se marca en
verde y las demás figuras detectadas en gris.

Conexión para el sistema completo: la **torreta por USB** al portátil (órdenes
Serial) y la **cámara solo con alimentación** del buck de 5 V (el video va por WiFi).

## 5. Probar la torreta antes de usar la cámara

Este script no necesita la ESP32-CAM. Sirve para validar cableado, fuente y
sentido de giro de los servos:

```bash
source .venv/bin/activate
python3 scripts/probar_torreta.py
```

Qué hace:

1. Comprueba que el firmware responde al comando `i` (si no, avisa de que hay
   que volver a flashear `torreta_ESP32.ino`).
2. Centra la torreta en 90,90.
3. Barrido horizontal 90→150→30→90 y vertical 90→130→50→90.
4. Abre un modo interactivo: `w/a/s/d`, `c`, `i`, `120,60` o `q`.

Opciones útiles:

```bash
python3 scripts/probar_torreta.py --puerto /dev/ttyUSB0
python3 scripts/probar_torreta.py --paso 20 --espera 0.4
python3 scripts/probar_torreta.py --sin-barrido          # solo modo interactivo
python3 scripts/probar_torreta.py --sin-interactivo      # solo el barrido
```

## 6. Alimentación

```
Fuente 12 V ──> Buck 5 V / 3 A ──┬──> Servos SG90/MG90S (5 V)
                                 ├──> ESP32-CAM (pin 5V)
                                 └──> ESP32 WROOM (pin 5V / VIN)
GND fuente ──── GND buck ────────┴──> GND de todas las placas (GND común)
```

- Comprueba la tensión real del cargador: muchos portátiles dan **19 V**, no 12 V.
  El buck debe aceptar esa entrada o se dañará.
- **Nunca** alimentes los servos desde el pin `3V3` del ESP32.
- El GND debe ser común entre buck, ESP32 y cámara.
- Añade un condensador de 470–1000 µF en la línea de 5 V junto a los servos.
- Con SG90/MG90S, 3 A es suficiente; con MG996R no lo sería.
- No alimentes la ESP32-CAM desde el programador de 3.3 V: usa el pin 5V.

## 7. Antena externa (importante)

La placa AI-Thinker trae antena de PCB. Para usar la antena externa hay que
**mover la resistencia de 0 Ω** del pad de antena integrada al conector IPEX.
Por software no se puede cambiar. Si no se movió, la antena externa no funciona.

## 8. Problemas frecuentes

| Síntoma | Causa / solución |
|---|---|
| `Permission denied: /dev/ttyUSB0` | Falta el grupo `dialout` (cerrar sesión tras añadirlo) |
| `No module named cv2` | Activar el venv e instalar `requirements.txt` |
| Los servos no se mueven | Puerto equivocado o firmware antiguo (debe aceptar `PAN,TILT`) |
| La cámara no conecta | Red de 5 GHz, clave incorrecta o falta "Máxima compatibilidad" |
| `Camera init failed with error 0x...` | Placa mal seleccionada o cámara mal conectada |
| Reinicios al mover servos | Fuente insuficiente, falta GND común o falta condensador |
| El video va a tirones | Baja la resolución en el sketch (QVGA ya está puesto) |
| `cv2.imshow` no abre ventana | Ejecutar dentro de la sesión gráfica (no por SSH sin X) |

## 9. Panel web local

Interfaz completa del proyecto en el navegador: gestor de rostros, vídeo en
vivo anotado y control de la torreta (AUTO/MANUAL/PARO) en una sola página.

### Arranque

```bash
cd SIRE-Cam
./iniciar.sh
```

El script busca la cámara en la red actual y arranca el panel. Abre
<http://127.0.0.1:5000> (solo local, nunca expuesto a la red).

Alternativa manual:

```bash
source .venv/bin/activate
cp web/config.example.json web/config.json
python3 web/app.py
```

Si la IP de la cámara cambió:

```bash
CAMARA_URL=http://<ip-de-la-camara>:81/stream python3 web/app.py
```

### Qué incluye

- **U3 · Memoria de rostros**: 5 zócalos. REGISTRAR toma 25 capturas desde la
  cámara (con progreso en vivo y CANCELAR seguro); SEGUIR elige a quién sigue
  la torreta y activa el modo AUTO (se guarda localmente en `web/config.json`); BORRAR
  elimina registro y miniatura (modal de confirmación). Compatible con los
  `.npy` de `scripts/registrar_rostro.py` / `scripts/reconocer_rostro.py`, en ambos sentidos.
- **J1 · Vídeo**: stream MJPEG anotado con cajas, nombres, similitud y
  retícula. Indicador CONECTANDO/RECONECTANDO/SIN SEÑAL y contador de FPS.
- **U2 · Torreta**: interruptor AUTO/MANUAL, cruceta (también con las flechas
  del teclado), deslizadores PAN 10-170° / TILT 20-160° (ángulos siempre
  saturados), movimiento AUTO suavizado y botón PARADA.
- **R1/R2 · Terminal y telemetría**: registro de eventos con hora y
  medidores (FPS, latencias de detección/reconocimiento, caras, modo).

### Funcionamiento interno

- Un único hilo dueño de la cámara (reconexión automática; usa el último JPEG
  del búfer para evitar retraso) y un único hilo dueño del puerto serie (con
  verificación vía `scripts/torreta_serial.py` y límite de envío de 10 órdenes/s).
- YuNet en cada fotograma (~2 ms) y SFace solo al aparecer una cara y luego
  cada 6 fotogramas; entre medias la identidad se mantiene por proximidad de
  cajas y sobrevive a fallos aislados de detección (memoria de ~10 fotogramas).
  No se usa `FaceRecognizerSF.match()` (crashea en OpenCV 4.14): la similitud
  coseno se calcula con NumPy. Se acepta el nombre con similitud ≥ 0.55, o
  ≥ 0.45 si además saca 0.10 de margen a la siguiente persona (medido con las
  personas reales del proyecto). El embedding se calcula con la fila completa
  de YuNet: `alignCrop` necesita los 5 landmarks reales de la cara.
- Con la torreta desconectada la web funciona igualmente en modo solo vídeo y
  lo indica ("TORRETA: DESCONECTADA"); reintenta la conexión cada 5 s.
- El seguimiento AUTO filtra el centro de la cara, confirma la adquisición y
  rechaza saltos de posición compatibles con cambio de identidad; la velocidad
  queda limitada a 10°/s para evitar sacudidas.
- Nombres saneados (letras/números/`-`/`_`, máx. 24): se rechazan rutas tipo
  `../`. Escritura atómica al registrar (temporal + `os.replace`).

### Pruebas

```bash
python3 -m unittest discover -s tests -v
```

### Problemas de la web

| Síntoma | Solución |
|---|---|
| "Address already in use" al arrancar | Identifica el PID que escucha en 5000 y termina ese proceso concreto |
| Vídeo negro, estado RECONECTANDO | La cámara se reinició sola; espera, reconecta |
| La torreta nunca conecta | ¿Otro programa tiene el puerto? (monitor Serie del IDE) |
| No abre el navegador | Solo `127.0.0.1`: usa `http://127.0.0.1:5000` |
| Registro pausado sin motivo | Necesita EXACTAMENTE una cara visible y con buena luz |
