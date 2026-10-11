@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Installation de l'environnement...
  py -3.13 -m venv .venv || exit /b 1
  .venv\Scripts\python -m pip install -r requirements.txt || exit /b 1
)
start "" .venv\Scripts\pythonw.exe -m rloverlay %*
