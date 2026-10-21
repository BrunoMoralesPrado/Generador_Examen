@echo off
chcp 65001 >nul
title Sistema Generador de Examenes Multi-Version BUAP (Bruno Morales Prado y Carlos Zarate Castillo)

echo ============================================================================
echo   SISTEMA WEB GENERADOR DE EXAMENES MULTI-VERSION - BUAP
echo   Autores: Bruno Morales Prado y Carlos Zarate Castillo
echo ============================================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python no esta instalado o no se encuentra en el PATH.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creando entorno virtual local (.venv)...
    python -m venv .venv
)

echo [2/3] Verificando dependencias de Python...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt -q

echo [3/3] Iniciando servidor en http://localhost:8000 ...
".venv\Scripts\python.exe" run.py
pause

