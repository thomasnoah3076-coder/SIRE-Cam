@echo off
setlocal
cd /d "%~dp0.."

rem Panel local SOLO para esta PC, en modo video.
rem Usalo cuando la WROOM este conectada a la otra PC (la torreta se vera desconectada).
set "CAMARA_URL=http://192.168.1.19:81/stream"
set "SIN_TORRETA=1"

echo.
echo   Panel local: http://127.0.0.1:5001
echo   Camara:      %CAMARA_URL%
echo   Torreta:     deshabilitada (modo solo video)
echo.
python panel_local\app.py
pause
