@echo off
cd /d "%~dp0"
if not exist .venv (
    echo Criando ambiente virtual...
    python -m venv .venv
    call .venv\Scripts\activate.bat
    echo Instalando dependencias (pode demorar na primeira vez)...
    pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)
start "" http://localhost:8000
python run.py
pause
