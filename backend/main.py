"""
 Punto de Entrada Principal del Backend FastAPI.
Sistema Web Generador de Exámenes Multi-Versión y Gestión de Reactivos BUAP.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.models.schemas import (
    GenerateExamsRequest,
    ParseFileResponse,
    QuestionType,
)
from backend.services.buap_assets import (
    get_buap_shield_data_uri,
    get_buap_shield_raw_data_uri,
    get_sample_question_bank,
)
from backend.services.export_service import build_export_payload
from backend.services.parser_service import (
    generate_template_file,
    parse_file_bytes,
)
from backend.services.pdf_service import WEASYPRINT_AVAILABLE

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"
FRONTEND_SRC_DIR = ROOT_DIR / "frontend"

app = FastAPI(
    title="Sistema Generador de Exámenes Multi-Versión BUAP",
    description=(
        "API Stateless para ingesta multi-formato (.xlsx, .csv, .docx, .txt), "
        "autodetección de reactivos, motor combinatorio anti-copia y exportación "
        "en memoria RAM a PDF, Word (.docx) y Paquete .ZIP con Hoja Maestra. "
        "Desarrollado por Bruno Morales Prado y Carlos Zárate Castillo (BUAP)."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Export-Filename", "X-Export-Mode"],
)


@app.get("/api/health")
def health_check() -> Dict[str, object]:
    """Verifica el estado operativo del servidor Stateless y motores documentales."""
    return {
        "status": "ok",
        "architecture": "Stateless Zero-Server-Persistence (RAM io.BytesIO + localStorage)",
        "authors": [
            "Bruno Morales Prado",
            "Carlos Zárate Castillo",
        ],
        "institution": "Benemérita Universidad Autónoma de Puebla (BUAP)",
        "pdf_engine": "WeasyPrint + Jinja2" if WEASYPRINT_AVAILABLE else "ReportLab Native + Jinja2 (Multiplatform)",
        "buap_logo_uri": get_buap_shield_data_uri(),
        "buap_logo_raw_uri": get_buap_shield_raw_data_uri(),
    }


@app.get("/api/sample-bank", response_model=ParseFileResponse)
def get_sample_bank() -> ParseFileResponse:
    """Retorna el banco de preguntas de demostración BUAP (18 reactivos en 3 temas)."""
    questions = get_sample_question_bank()
    topics: Dict[str, int] = {}
    type_counts: Dict[str, int] = {
        QuestionType.MULTIPLE_CHOICE.value: 0,
        QuestionType.TRUE_FALSE.value: 0,
        QuestionType.OPEN_QUESTION.value: 0,
    }
    for q in questions:
        topics[q.topic] = topics.get(q.topic, 0) + 1
        type_counts[q.type.value] = type_counts.get(q.type.value, 0) + 1

    return ParseFileResponse(
        filename="Banco_Demo_FCC_BUAP.xlsx",
        total_questions=len(questions),
        topics=topics,
        type_counts=type_counts,
        questions=questions,
        warnings=[],
    )


@app.get("/api/templates/download/{fmt}")
def download_official_template(fmt: str) -> StreamingResponse:
    """Descarga una plantilla oficial de ejemplo (.xlsx, .csv, .docx o .txt) generada en RAM."""
    if fmt.lower() not in ("xlsx", "csv", "docx", "txt"):
        raise HTTPException(
            status_code=400,
            detail="Formato de plantilla inválido. Use 'xlsx', 'csv', 'docx' o 'txt'.",
        )
    buf, filename, media_type = generate_template_file(fmt)
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Filename": filename,
    }
    return StreamingResponse(buf, media_type=media_type, headers=headers)


@app.post("/api/parse-file", response_model=ParseFileResponse)
async def parse_uploaded_file(file: UploadFile = File(...)) -> ParseFileResponse:
    """
    Sección 5 y 6: Lee un archivo subido (.xlsx, .csv, .docx, .txt) en memoria RAM,
    normaliza los reactivos al contrato JSON y autodetecta su modalidad y temas.
    """
    filename = file.filename or "archivo.txt"
    try:
        content = await file.read()
        return parse_file_bytes(content, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"No se pudo procesar el archivo '{filename}': {exc}",
        ) from exc


@app.post("/api/generate-exams")
def generate_exams_endpoint(payload: GenerateExamsRequest) -> StreamingResponse:
    """
    Sección 7, 9 y 10: Ejecuta el motor combinatorio y exporta en memoria RAM:
      - Archivo único directo (.pdf o .docx) cuando es 1 versión, 1 formato y sin Hoja Maestra.
      - Paquete comprimido Paquete_Examenes_BUAP.zip en cualquier otro caso.
    """
    try:
        stream_buf, filename, media_type = build_export_payload(payload)
        export_mode = "zip" if filename.endswith(".zip") else "direct"
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Filename": filename,
            "X-Export-Mode": export_mode,
        }
        return StreamingResponse(stream_buf, media_type=media_type, headers=headers)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al generar los documentos en memoria: {exc}",
        ) from exc


# Servir la interfaz SPA de Vue 3 + Tailwind CSS directamente desde FastAPI para ejecución en 1 clic
@app.get("/", response_class=HTMLResponse)
def serve_spa_index():
    dist_index = FRONTEND_DIST_DIR / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    src_index = FRONTEND_SRC_DIR / "index.html"
    if src_index.exists():
        return FileResponse(src_index)
    return HTMLResponse(
        "<h1>Backend Generador de Exámenes BUAP Activo</h1><p>Visite <a href='/docs'>/docs</a></p>"
    )

