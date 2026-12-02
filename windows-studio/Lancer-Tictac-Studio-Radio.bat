@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Tictac Studio Radio

REM Préférer la copie installée (remplace les anciennes versions dispersées)
set "INST=%LOCALAPPDATA%\TICTAC-Studio\Tictac-Studio-Radio.exe"
if exist "%INST%" (
  start "" "%INST%"
  exit /b 0
)
if exist "%~dp0Tictac-Studio-Radio.exe" (
  start "" "%~dp0Tictac-Studio-Radio.exe"
  exit /b 0
)
if exist "%~dp0dist\Tictac-Studio-Radio.exe" (
  start "" "%~dp0dist\Tictac-Studio-Radio.exe"
  exit /b 0
)
echo Construction de Tictac Studio Radio...
python -m pip install -r requirements.txt -q
python -m PyInstaller --noconfirm Tictac-Studio-Radio.spec
copy /Y "dist\Tictac-Studio-Radio.exe" "Tictac-Studio-Radio.exe" >nul
copy /Y "Tictac-Studio-Radio.exe" "%LOCALAPPDATA%\TICTAC-Studio\Tictac-Studio-Radio.exe" >nul 2>&1
start "" "%~dp0Tictac-Studio-Radio.exe"
