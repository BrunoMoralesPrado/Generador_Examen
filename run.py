"""
Script de Arranque Unificado Multiplataforma (Windows / macOS / Linux).
Sistema Web Generador de Exámenes Multi-Versión y Gestión de Reactivos BUAP.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP

Uso:
    python run.py
"""
from __future__ import annotations

import shutil
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

ROOT_DIR = Path(__file__).resolve().parent
DIST_INDEX = ROOT_DIR / "frontend" / "dist" / "index.html"
SRC_INDEX = ROOT_DIR / "frontend" / "index.html"

if DIST_INDEX.exists() and not SRC_INDEX.exists():
    shutil.copyfile(DIST_INDEX, SRC_INDEX)


def _open_browser_delayed(url: str) -> None:
    time.sleep(1.5)
    try:
        webbrowser.open(url)
    except Exception:
        pass


if __name__ == "__main__":
    host = "127.0.0.1"
    port = 8000
    url = f"http://localhost:{port}"
    print("=" * 72)
    print("  SISTEMA WEB GENERADOR DE EXÁMENES MULTI-VERSIÓN - BUAP")
    print("  Desarrollado por: Bruno Morales Prado & Carlos Zárate Castillo")
    print("=" * 72)
    print(f"  -> Interfaz Web (Vue 3 + Tailwind): {url}")
    print(f"  -> Documentación Swagger OpenAPI:   {url}/docs")
    print("=" * 72)

    threading.Thread(target=_open_browser_delayed, args=(url,), daemon=True).start()
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port, reload=False)

