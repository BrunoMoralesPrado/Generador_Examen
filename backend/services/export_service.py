"""
Servicio de Empaquetado y Lógica de Exportación Inteligente en Memoria RAM (Sección 10 del PDF).
Decide automáticamente entre Descarga Directa (Archivo Único) o Paquete .ZIP en RAM.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
import zipfile
from typing import Tuple

from backend.models.schemas import GenerateExamsRequest
from backend.services.docx_service import render_exam_docx_bytes
from backend.services.pdf_service import render_exam_pdf_bytes, render_master_key_pdf_bytes
from backend.services.randomizer import generate_exam_cases


def build_export_payload(request: GenerateExamsRequest) -> Tuple[io.BytesIO, str, str]:
    """
    Sección 10: Lógica de Exportación Inteligente (Archivo Único vs. Paquete .ZIP).
      - Descarga Directa (Sin comprimir): Si num_versions == 1, 1 solo formato de salida
        (solo 'pdf' o solo 'docx') y include_master_key == False.
        Retorna Examen_Generado.pdf o Examen_Generado.docx.
      - Empaquetado Automático en .ZIP: En cualquier otro caso, construye en memoria RAM
        Paquete_Examenes_BUAP.zip con subcarpetas limpias:
          /Examenes_PDF/
          /Examenes_Word/
          00_Clave_Maestra_Respuestas.pdf
    """
    config = request.config
    cases = generate_exam_cases(request.questions, config)

    formats = list(dict.fromkeys(config.export_formats))  # preserva orden sin duplicados
    is_single_direct = (
        config.num_versions == 1
        and len(formats) == 1
        and not config.include_master_key
    )

    if is_single_direct:
        single_case = cases[0]
        fmt = formats[0]
        if fmt == "pdf":
            pdf_bytes = render_exam_pdf_bytes(single_case, config)
            buf = io.BytesIO(pdf_bytes)
            buf.seek(0)
            return buf, "Examen_Generado.pdf", "application/pdf"
        else:
            docx_bytes = render_exam_docx_bytes(single_case, config)
            buf = io.BytesIO(docx_bytes)
            buf.seek(0)
            return (
                buf,
                "Examen_Generado.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )

    # Construcción de Paquete_Examenes_BUAP.zip completamente en RAM
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        if "pdf" in formats:
            for case in cases:
                pdf_data = render_exam_pdf_bytes(case, config)
                zf.writestr(f"Examenes_PDF/{case.filename_stem}.pdf", pdf_data)

        if "docx" in formats:
            for case in cases:
                docx_data = render_exam_docx_bytes(case, config)
                zf.writestr(f"Examenes_Word/{case.filename_stem}.docx", docx_data)

        if config.include_master_key:
            master_pdf = render_master_key_pdf_bytes(cases, config)
            zf.writestr("00_Clave_Maestra_Respuestas.pdf", master_pdf)

    zip_buffer.seek(0)
    return zip_buffer, "Paquete_Examenes_BUAP.zip", "application/zip"

