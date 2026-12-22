@echo off
setlocal
set "KICAD_CONFIG_HOME=%~dp0..\KiCad\settings"
set "KICAD_EXE=%~dp0..\KiCad\10.0\bin\kicad.exe"
set "PROJECT=%~dp0examples\esp32s3_uart\esp32s3_uart.kicad_pro"
if not exist "%KICAD_EXE%" exit /b 1
if not exist "%PROJECT%" exit /b 1
start "" "%KICAD_EXE%" "%PROJECT%"
