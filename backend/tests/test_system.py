"""
Suite Integral de Pruebas Unitarias, de Integración y de Estrés.
Valida las 5 fases del cronograma técnico del Sistema Generador de Exámenes BUAP.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import base64
import io
import zipfile

import pandas as pd
from docx import Document
from fastapi.testclient import TestClient

from backend.main import app
from backend.models.schemas import (
    ExamConfig,
    GenerateExamsRequest,
    HeaderData,
    QuestionItem,
    QuestionType,
)
from backend.services.buap_assets import get_buap_shield_data_uri, get_sample_question_bank
from backend.services.parser_service import parse_file_bytes
from backend.services.randomizer import OPTION_LETTERS, generate_exam_cases

client = TestClient(app)


def test_health_and_sample_bank_endpoints():
    """Verifica el endpoint /api/health y el banco demo /api/sample-bank."""
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    data_h = r_health.json()
    assert data_h["status"] == "ok"
    assert "Bruno Morales Prado" in data_h["authors"]
    assert "Carlos Zárate Castillo" in data_h["authors"]

    r_sample = client.get("/api/sample-bank")
    assert r_sample.status_code == 200
    data_s = r_sample.json()
    assert data_s["total_questions"] == 18
    assert len(data_s["topics"]) == 3


def test_parser_tabular_xlsx_and_csv_autodetection():
    """
    Sección 5.A y 6: Valida lectura de .xlsx y .csv, asignación automática de 'Tema General'
    cuando se omite el tema, y autodetección de Opción Múltiple, Verdadero/Falso y Abierta.
    """
    rows = [
        {
            "Pregunta": "¿Qué protocolo resuelve IP a MAC?",
            "Opcion A": "DNS",
            "Opcion B": "ARP",
            "Opcion C": "ICMP",
            "Opcion D": "DHCP",
            "Respuesta Correcta": "B",
            "Tema": "Redes",
        },
        {
            "Pregunta": "TCP es un protocolo orientado a conexión.",
            "Opcion A": "Verdadero",
            "Opcion B": "Falso",
            "Opcion C": "",
            "Opcion D": "",
            "Respuesta Correcta": "Verdadero",
            "Tema": "Redes",
        },
        {
            "Pregunta": "Explique el concepto de memoria virtual paginada.",
            "Opcion A": "",
            "Opcion B": "",
            "Opcion C": "",
            "Opcion D": "",
            "Respuesta Correcta": "Debe explicar marcos, páginas y tabla de páginas.",
            "Tema": "",  # Omitido -> Debe agruparse en "Tema General"
        },
    ]
    df = pd.DataFrame(rows)

    # Probar con .xlsx
    xlsx_buf = io.BytesIO()
    with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
    res_xlsx = parse_file_bytes(xlsx_buf.getvalue(), "banco_prueba.xlsx")
    assert res_xlsx.total_questions == 3
    assert res_xlsx.questions[0].type == QuestionType.MULTIPLE_CHOICE
    assert res_xlsx.questions[0].correct_answer == "B"
    assert res_xlsx.questions[1].type == QuestionType.TRUE_FALSE
    assert res_xlsx.questions[1].correct_answer == "Verdadero"
    assert res_xlsx.questions[2].type == QuestionType.OPEN_QUESTION
    assert res_xlsx.questions[2].topic == "Tema General"

    # Probar con .csv vía endpoint /api/parse-file
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    resp = client.post(
        "/api/parse-file",
        files={"file": ("banco_prueba.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 200
    json_csv = resp.json()
    assert json_csv["total_questions"] == 3
    assert json_csv["topics"]["Redes"] == 2
    assert json_csv["topics"]["Tema General"] == 1


def test_parser_structured_txt_and_docx_regex():
    """
    Sección 5.B: Valida el analizador léxico Regex para archivos .txt y .docx
    con agrupadores [Tema: ...], incisos con asterisco (*b)) y guía abierta (R:).
    """
    sample_txt = """
[Tema: Sistemas Operativos]
1. ¿Cuál estructura almacena los atributos de un proceso?
a) Inodo
*b) PCB (Process Control Block)
c) TLB
d) FAT

2) Un semáforo binario solo puede tomar valores 0 y 1.
*a) Verdadero
b) Falso

[Tema: Bases de Datos]
3. Explique las propiedades ACID de una transacción.
R: Atomicidad, Consistencia, Aislamiento y Durabilidad.
""".strip()

    # Probar .txt
    res_txt = parse_file_bytes(sample_txt.encode("utf-8"), "reactivos.txt")
    assert res_txt.total_questions == 3
    assert res_txt.questions[0].topic == "Sistemas Operativos"
    assert res_txt.questions[0].type == QuestionType.MULTIPLE_CHOICE
    assert res_txt.questions[0].correct_answer == "B"
    assert res_txt.questions[1].type == QuestionType.TRUE_FALSE
    assert res_txt.questions[1].correct_answer == "Verdadero"
    assert res_txt.questions[2].topic == "Bases de Datos"
    assert res_txt.questions[2].type == QuestionType.OPEN_QUESTION
    assert "Atomicidad" in res_txt.questions[2].correct_answer

    # Probar .docx
    doc = Document()
    for line in sample_txt.splitlines():
        doc.add_paragraph(line)
    docx_buf = io.BytesIO()
    doc.save(docx_buf)

    resp_docx = client.post(
        "/api/parse-file",
        files={
            "file": (
                "reactivos.docx",
                docx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp_docx.status_code == 200
    assert resp_docx.json()["total_questions"] == 3


def test_combinatorial_randomizer_and_master_key_remapping():
    """
    Sección 7: Verifica muestreo estratificado por tema, permutación de orden
    y re-mapeo exacto de la respuesta correcta tras mezclar incisos.
    """
    bank = get_sample_question_bank()
    # Mapear cada id original al texto exacto de su respuesta correcta
    expected_correct_text_by_id = {}
    for q in bank:
        if q.type == QuestionType.MULTIPLE_CHOICE:
            idx = OPTION_LETTERS.index(q.correct_answer)
            expected_correct_text_by_id[q.id] = q.options[idx]

    cfg = ExamConfig(
        num_versions=10,
        shuffle_questions=True,
        shuffle_options=True,
        questions_per_topic={
            "Sistemas Operativos": 3,
            "Arquitectura de Computadoras": 2,
            "Redes de Computadoras": 2,
        },
        random_seed=42,
    )

    cases = generate_exam_cases(bank, cfg)
    assert len(cases) == 10

    for case in cases:
        assert len(case.questions) == 7  # 3 + 2 + 2
        for rq in case.questions:
            if rq.type == QuestionType.MULTIPLE_CHOICE:
                # Verificar que la letra registrada en correct_key apunte al inciso con el texto correcto original
                chosen_opts = [o for o in rq.options if o.letter == rq.correct_key]
                assert len(chosen_opts) == 1
                assert chosen_opts[0].is_correct is True
                assert chosen_opts[0].text == expected_correct_text_by_id[rq.original_id]


def test_smart_export_direct_vs_zip_and_templates():
    """
    Sección 9 y 10: Verifica la regla de decisión automática:
      - 1 versión + 1 formato + sin Hoja Maestra -> Descarga directa (.pdf o .docx)
      - Múltiples versiones o ambos formatos o con Hoja Maestra -> Paquete_Examenes_BUAP.zip
    """
    bank = get_sample_question_bank()[:6]

    # 1. Descarga Directa PDF (Plantilla Oficial BUAP)
    req_direct_pdf = GenerateExamsRequest(
        config=ExamConfig(
            num_versions=1,
            export_formats=["pdf"],
            include_master_key=False,
            template_mode="buap",
        ),
        questions=bank,
    )
    resp_pdf = client.post("/api/generate-exams", json=req_direct_pdf.model_dump())
    assert resp_pdf.status_code == 200
    assert resp_pdf.headers["content-type"] == "application/pdf"
    assert resp_pdf.headers["X-Export-Filename"] == "Examen_Generado.pdf"
    assert resp_pdf.content.startswith(b"%PDF")

    # 2. Descarga Directa DOCX (Plantilla Personalizada con Logo Base64)
    req_direct_docx = GenerateExamsRequest(
        config=ExamConfig(
            num_versions=1,
            export_formats=["docx"],
            include_master_key=False,
            template_mode="custom",
            header_data=HeaderData(logo_base64=get_buap_shield_data_uri()),
        ),
        questions=bank,
    )
    resp_docx = client.post("/api/generate-exams", json=req_direct_docx.model_dump())
    assert resp_docx.status_code == 200
    assert resp_docx.headers["X-Export-Filename"] == "Examen_Generado.docx"
    assert resp_docx.content.startswith(b"PK")

    # 3. Empaquetado Automático .ZIP (4 versiones, PDF + DOCX + Hoja Maestra)
    req_zip = GenerateExamsRequest(
        config=ExamConfig(
            num_versions=4,
            export_formats=["pdf", "docx"],
            include_master_key=True,
            template_mode="buap",
        ),
        questions=bank,
    )
    resp_zip = client.post("/api/generate-exams", json=req_zip.model_dump())
    assert resp_zip.status_code == 200
    assert resp_zip.headers["X-Export-Filename"] == "Paquete_Examenes_BUAP.zip"

    with zipfile.ZipFile(io.BytesIO(resp_zip.content), "r") as zf:
        names = zf.namelist()
        assert "00_Clave_Maestra_Respuestas.pdf" in names
        pdf_files = [n for n in names if n.startswith("Examenes_PDF/") and n.endswith(".pdf")]
        docx_files = [n for n in names if n.startswith("Examenes_Word/") and n.endswith(".docx")]
        assert len(pdf_files) == 4
        assert len(docx_files) == 4


def test_stress_50_plus_versions_in_ram():
    """
    Fase 5 del Cronograma (Sección 12): Prueba de estrés generando un lote de 55 versiones
    en memoria RAM con modo minimalista y Hoja Maestra de Respuestas.
    """
    bank = get_sample_question_bank()
    req_stress = GenerateExamsRequest(
        config=ExamConfig(
            num_versions=55,
            shuffle_questions=True,
            shuffle_options=True,
            questions_per_topic={
                "Sistemas Operativos": 3,
                "Arquitectura de Computadoras": 3,
                "Redes de Computadoras": 3,
            },
            template_mode="none",
            export_formats=["pdf"],
            include_master_key=True,
        ),
        questions=bank,
    )
    resp = client.post("/api/generate-exams", json=req_stress.model_dump())
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
        names = zf.namelist()
        assert "00_Clave_Maestra_Respuestas.pdf" in names
        pdf_files = [n for n in names if n.startswith("Examenes_PDF/")]
        assert len(pdf_files) == 55

