@echo off
setlocal
cd /d "%~dp0.."

rem Panel local SOLO para esta PC. No modifica web/ ni la configuracion de la otra PC.
set "CAMARA_URL=http://192.168.1.19:81/stream"
rem Torreta habilitada: la WROOM esta conectada por USB a esta PC (COM3).
rem Si la WROOM se la llevas a la otra PC, usa iniciar_local_sin_torreta.bat.
set "SIN_TORRETA=0"

echo.
echo   Panel local: http://127.0.0.1:5001
echo   Camara:      %CAMARA_URL%
echo   Torreta:     %SIN_TORRETA% (1 = deshabilitada)
echo.
python panel_local\app.py
pause
