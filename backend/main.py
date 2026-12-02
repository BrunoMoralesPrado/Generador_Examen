"""
 Punto de Entrada Principal del Backend FastAPI.
Sistema Web Generador de Exámenes Multi-Versión y Gestión de Reactivos BUAP.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.models.schemas import (
    CustomTemplateConfig,
    GenerateExamsRequest,
    ParseFileResponse,
    QuestionType,
    StudyMaterialTextRequest,
)
from backend.services.buap_assets import (
    get_buap_shield_data_uri,
    get_buap_shield_raw_data_uri,
    get_sample_bank_filename,
    get_sample_question_bank,
    get_subject_sample_catalog,
)
from backend.services.export_service import build_export_payload
from backend.services.parser_service import (
    generate_template_file,
    parse_file_bytes,
)
from backend.services.pdf_service import WEASYPRINT_AVAILABLE
from backend.services import study_generator_service as _study_service
from backend.services.study_generator_service import (
    extract_study_text,
    generate_questions_from_study_material,
)

UNREADABLE_PDF_MSG: str = getattr(
    _study_service,
    "UNREADABLE_PDF_MSG",
    "El PDF no contiene texto legible; se necesita lectura visual (OCR).",
)


class _FallbackNeedsOCRRequiredError(Exception):
    """Fallback defensivo si el servicio aún no define NeedsOCRRequiredError."""

    def __init__(self, message: str = "", page_count: int = 0) -> None:
        super().__init__(message)
        self.page_count = page_count


NeedsOCRRequiredError = getattr(
    _study_service, "NeedsOCRRequiredError", _FallbackNeedsOCRRequiredError
)


def _fallback_pdf_page_count(file_bytes: bytes) -> int:
    try:
        import io

        from pypdf import PdfReader  # type: ignore

        return len(PdfReader(io.BytesIO(file_bytes)).pages)
    except Exception:
        return 0


get_pdf_page_count = getattr(_study_service, "get_pdf_page_count", _fallback_pdf_page_count)

SUPPORTED_STUDY_EXTENSIONS = (
    ".pdf", ".pptx", ".ppsx", ".odp", ".docx", ".odt", ".rtf", ".txt", ".md", ".html", ".htm",
)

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


@app.get("/api/sample-banks")
def list_sample_banks() -> List[Dict[str, object]]:
    """Retorna el catálogo de bancos de ejemplo disponibles por materia universitaria/escolar."""
    return get_subject_sample_catalog()


@app.get("/api/sample-bank", response_model=ParseFileResponse)
def get_sample_bank(subject: str = "computacion") -> ParseFileResponse:
    """Retorna el banco de preguntas de demostración para la materia seleccionada."""
    try:
        questions = get_sample_question_bank(subject)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        filename=get_sample_bank_filename(subject),
        total_questions=len(questions),
        topics=topics,
        type_counts=type_counts,
        questions=questions,
        warnings=[],
    )


@app.get("/api/templates/download/{fmt}")
def download_official_template(
    fmt: str,
    mc_count: Optional[int] = None,
    tf_count: Optional[int] = None,
    open_count: Optional[int] = None,
    include_sub_items: bool = True,
    subject: Optional[str] = None,
) -> StreamingResponse:
    """Descarga una plantilla oficial o personalizada a la medida (.xlsx, .csv, .docx o .txt) generada en RAM."""
    if fmt.lower() not in ("xlsx", "csv", "docx", "txt"):
        raise HTTPException(
            status_code=400,
            detail="Formato de plantilla inválido. Use 'xlsx', 'csv', 'docx' o 'txt'.",
        )
    buf, filename, media_type = generate_template_file(
        fmt,
        mc_count=mc_count,
        tf_count=tf_count,
        open_count=open_count,
        include_sub_items=include_sub_items,
        subject=subject,
    )
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Filename": filename,
    }
    return StreamingResponse(buf, media_type=media_type, headers=headers)


@app.post("/api/templates/custom")
def download_custom_template_post(cfg: CustomTemplateConfig) -> StreamingResponse:
    """Descarga una plantilla Word/Excel configurada a la medida mediante POST."""
    buf, filename, media_type = generate_template_file(
        cfg.fmt,
        mc_count=cfg.mc_count,
        tf_count=cfg.tf_count,
        open_count=cfg.open_count,
        include_sub_items=cfg.include_sub_items,
        subject=cfg.subject,
    )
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


@app.post("/api/generate-from-document", response_model=ParseFileResponse)
async def generate_from_document_endpoint(
    file: Optional[UploadFile] = File(default=None),
    text: str = Form(default=""),
    mc_count: int = Form(default=5),
    tf_count: int = Form(default=3),
    open_count: int = Form(default=2),
    include_sub_items: bool = Form(default=True),
    focus: str = Form(default="mixto"),
) -> ParseFileResponse:
    """
    Extrae el texto de un documento de estudio (.pdf, .docx, .txt, .md) y/o texto pegado,
    y genera automáticamente preguntas de opción múltiple, verdadero/falso y abiertas con sus respuestas.
    """
    extracted_parts: List[str] = []
    source_filename = "Apuntes_Estudio.txt"
    raw_bytes: bytes = b""
    is_pdf = False
    ocr_reason: Optional[str] = None
    ocr_page_count = 0
    pasted_text = (text or "").strip()

    if file is not None and (file.filename or "").strip():
        source_filename = file.filename or "documento.pdf"
        lower_name = source_filename.lower()
        is_pdf = lower_name.endswith(".pdf")
        if not lower_name.endswith(SUPPORTED_STUDY_EXTENSIONS):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Formato no compatible. Usa .pdf, .pptx, .ppsx, .odp, .docx, .odt, "
                    ".rtf, .txt, .md, .html o .htm."
                ),
            )
        try:
            raw_bytes = await file.read()
            if raw_bytes:
                doc_text = await run_in_threadpool(extract_study_text, raw_bytes, source_filename)
                if doc_text and doc_text.strip():
                    extracted_parts.append(doc_text.strip())
        except NeedsOCRRequiredError as exc:
            ocr_reason = str(exc) or UNREADABLE_PDF_MSG
            ocr_page_count = int(getattr(exc, "page_count", 0) or 0)
        except ValueError as exc:
            if is_pdf and str(exc) == UNREADABLE_PDF_MSG:
                ocr_reason = UNREADABLE_PDF_MSG
            else:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=f"No se pudo leer el documento '{source_filename}': {exc}",
            ) from exc

    # PDF sin capa de texto (o con texto insuficiente) y sin texto pegado: pedir OCR en el navegador.
    if ocr_reason is None and is_pdf and not extracted_parts and not pasted_text and raw_bytes:
        ocr_reason = UNREADABLE_PDF_MSG

    def _needs_ocr_response(reason: str) -> ParseFileResponse:
        pages = ocr_page_count
        if not pages and raw_bytes:
            try:
                pages = int(get_pdf_page_count(raw_bytes) or 0)
            except Exception:
                pages = 0
        return ParseFileResponse(
            filename=source_filename,
            total_questions=0,
            topics={},
            type_counts={"multiple_choice": 0, "true_false": 0, "open_question": 0},
            questions=[],
            warnings=[reason],
            needs_ocr=True,
            page_count=pages,
            ocr_reason=reason,
        )

    if ocr_reason is not None and not pasted_text:
        return _needs_ocr_response(ocr_reason)

    if pasted_text:
        extracted_parts.append(pasted_text)

    combined_text = "\n\n".join(extracted_parts).strip()
    if len(combined_text) < 20:
        if is_pdf and raw_bytes:
            return _needs_ocr_response(ocr_reason or UNREADABLE_PDF_MSG)
        raise HTTPException(
            status_code=400,
            detail="Sube un documento (.pdf, .pptx, .docx, .txt, etc.) o escribe un texto con contenido suficiente (mínimo 20 caracteres) para generar las preguntas.",
        )

    try:
        return await run_in_threadpool(
            generate_questions_from_study_material,
            text=combined_text,
            filename=source_filename,
            mc_count=max(0, min(30, int(mc_count))),
            tf_count=max(0, min(30, int(tf_count))),
            open_count=max(0, min(30, int(open_count))),
            include_sub_items=bool(include_sub_items),
            focus=focus or "mixto",
        )
    except NeedsOCRRequiredError as exc:
        return _needs_ocr_response(str(exc) or UNREADABLE_PDF_MSG)
    except ValueError as exc:
        if is_pdf and not pasted_text and str(exc) == UNREADABLE_PDF_MSG:
            return _needs_ocr_response(UNREADABLE_PDF_MSG)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al generar preguntas desde el material de estudio: {exc}",
        ) from exc


@app.post("/api/generate-from-text", response_model=ParseFileResponse)
def generate_from_text_endpoint(payload: StudyMaterialTextRequest) -> ParseFileResponse:
    """
    Genera automáticamente preguntas y respuestas desde un bloque JSON de texto o apuntes de clase.
    """
    cleaned_text = (payload.text or "").strip()
    if len(cleaned_text) < 20:
        raise HTTPException(
            status_code=400,
            detail="Escribe un texto con contenido suficiente (mínimo 20 caracteres) para generar las preguntas.",
        )
    try:
        return generate_questions_from_study_material(
            text=cleaned_text,
            filename=payload.title or "Apuntes de clase",
            mc_count=payload.mc_count,
            tf_count=payload.tf_count,
            open_count=payload.open_count,
            include_sub_items=payload.include_sub_items,
            focus=payload.focus or "mixto",
        )
    except ValueError as exc:
        if isinstance(exc, NeedsOCRRequiredError) or str(exc) == UNREADABLE_PDF_MSG:
            raise HTTPException(
                status_code=400,
                detail=(
                    "No se encontraron suficientes oraciones legibles en el texto recibido. "
                    "Intenta leer más páginas, cambiar el idioma de lectura o pegar un fragmento más completo."
                ),
            ) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al generar preguntas desde el texto: {exc}",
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


ASSETS_DIR = ROOT_DIR / "backend" / "assets"
FAVICON_CACHE_HEADERS = {"Cache-Control": "public, max-age=86400"}


@app.get("/favicon.svg", include_in_schema=False)
def serve_favicon_svg():
    svg_path = ASSETS_DIR / "logo_buap.svg"
    if svg_path.exists():
        return FileResponse(svg_path, media_type="image/svg+xml", headers=FAVICON_CACHE_HEADERS)
    return Response(status_code=204, headers=FAVICON_CACHE_HEADERS)


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon_ico():
    png_path = ASSETS_DIR / "logo_buap.png"
    if png_path.exists():
        return FileResponse(png_path, media_type="image/png", headers=FAVICON_CACHE_HEADERS)
    svg_path = ASSETS_DIR / "logo_buap.svg"
    if svg_path.exists():
        return FileResponse(svg_path, media_type="image/svg+xml", headers=FAVICON_CACHE_HEADERS)
    return Response(status_code=204, headers=FAVICON_CACHE_HEADERS)


# Servir el catálogo de maquetas interactivas de ayuda (? Cómo se usa)
@app.get("/help_guide_assets.js")
def serve_help_guide_assets():
    no_cache_headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    src_assets = FRONTEND_SRC_DIR / "help_guide_assets.js"
    if src_assets.exists():
        return FileResponse(
            src_assets,
            media_type="application/javascript",
            headers=no_cache_headers,
        )
    dist_assets = FRONTEND_DIST_DIR / "help_guide_assets.js"
    if dist_assets.exists():
        return FileResponse(
            dist_assets,
            media_type="application/javascript",
            headers=no_cache_headers,
        )
    return Response(
        content="window.BUAP_HELP_GUIDES = window.BUAP_HELP_GUIDES || {};\n",
        media_type="application/javascript",
        headers=no_cache_headers,
    )


# Servir la interfaz SPA de Vue 3 + Tailwind CSS directamente desde FastAPI para ejecución en 1 clic
@app.get("/", response_class=HTMLResponse)
def serve_spa_index():
    no_cache_headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    src_index = FRONTEND_SRC_DIR / "index.html"
    if src_index.exists():
        return FileResponse(src_index, headers=no_cache_headers)
    dist_index = FRONTEND_DIST_DIR / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index, headers=no_cache_headers)
    return HTMLResponse(
        "<h1>Backend Generador de Exámenes BUAP Activo</h1><p>Visite <a href='/docs'>/docs</a></p>",
        headers=no_cache_headers,
    )

