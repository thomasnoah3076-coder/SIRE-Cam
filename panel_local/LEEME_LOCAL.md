# Panel local para esta PC

Copia independiente de `web/` para ver la **ESP32-S3-CAM** desde **esta** PC.
No modifica `web/`, `firmware/` ni nada configurado para la otra PC.

## Arrancar

Doble clic en `panel_local\iniciar_local.bat`, o desde la raíz:

```powershell
python panel_local\app.py
```

Abre: <http://127.0.0.1:5001>

## Cámara

- Modelo: GOOUUU ESP32-S3-CAM N16R8 (sensor OV3660)
- IP actual: `192.168.1.19`
- Stream: `http://192.168.1.19:81/stream`
- Red: `MOLINAABRIL` (2,4 GHz)

Si la IP de la cámara cambia, edita `CAMARA_URL` en `iniciar_local.bat`,
`iniciar_local_sin_torreta.bat` o en `app.py`
(o arranca con `CAMARA_URL=http://NUEVA_IP:81/stream`).

## Torreta

Mientras la **S3 esté conectada por USB** (ocupa COM3 para la cámara), la
WROOM no puede usar ese puerto. Arranca el panel en modo **solo vídeo** con
`panel_local\iniciar_local_sin_torreta.bat` (`SIN_TORRETA=1`).

Cuando reconectes la WROOM por USB, cierra el panel y arranca
`panel_local\iniciar_local.bat` para habilitar la torreta (`SIN_TORRETA=0`).
El panel detecta la WROOM automáticamente; si hay dos CH340, prueba el puerto
correcto.

Si te llevas la WROOM a la otra PC, arranca el panel en modo solo vídeo con:

```powershell
panel_local\iniciar_local_sin_torreta.bat
```

También puedes hacerlo manualmente:

```powershell
set SIN_TORRETA=1
python panel_local\app.py
```

Regla de alimentación: la WROOM va por **USB** y el buck 5 V queda desconectado
de su pin 5 V/VIN. El GND del buck/servos debe seguir unido al GND de la WROOM.

## Dependencias

Instaladas a nivel de usuario en Python 3.14:

- flask 3.1.3
- opencv-python-headless 4.14.0
- numpy 2.5.5
- pyserial 3.5

## Respaldos de la cámara

- `backups\esp32cam_MOLINAABRIL_merged.bin` (firmware actual)
- `backups\esp32cam_iphone_merged.bin` (firmware original de la otra PC)
- `backups\esp32cam_704bca169380_original.bin` (copia original)
