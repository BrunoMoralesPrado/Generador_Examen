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
from backend.services.buap_assets import (
    get_buap_shield_data_uri,
    get_sample_question_bank,
    get_subject_sample_catalog,
)
from backend.services.parser_service import extract_sub_items_from_text, parse_file_bytes
from backend.services.pdf_service import format_math_for_document, split_stem_and_items, stem_parts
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


def test_subject_sample_catalog_and_all_subject_banks():
    """
    Punto 2: Verifica el catálogo de materias (/api/sample-banks) y los bancos de ejemplo
    por materia (/api/sample-bank?subject=...) para computacion, matematicas, quimica, fisica y espanol.
    """
    catalog = get_subject_sample_catalog()
    subject_ids = {item["id"] for item in catalog}
    expected_subjects = {"computacion", "matematicas", "quimica", "fisica", "espanol"}
    assert expected_subjects.issubset(subject_ids)

    resp_cat = client.get("/api/sample-banks")
    assert resp_cat.status_code == 200
    cat_json = resp_cat.json()
    assert len(cat_json) >= 5
    for entry in cat_json:
        assert {"id", "name", "subject", "faculty", "question_count", "description"}.issubset(entry.keys())

    # Verificar carga individual de cada materia vía API
    expected_counts = {
        "computacion": 18,
        "matematicas": 12,
        "quimica": 12,
        "fisica": 12,
        "espanol": 12,
    }
    for subj, expected_len in expected_counts.items():
        resp_s = client.get(f"/api/sample-bank?subject={subj}")
        assert resp_s.status_code == 200
        payload = resp_s.json()
        assert payload["total_questions"] == expected_len
        questions = payload["questions"]
        assert len(questions) == expected_len
        # Todas las materias deben incluir preguntas abiertas con sub_items a), b), c)
        open_qs = [q for q in questions if q["type"] == "open_question"]
        assert len(open_qs) >= 2
        assert all(len(q["sub_items"]) >= 3 for q in open_qs)

    # Verificar en Física la pregunta de diagramas de bloques con a) Reduce, b) Saca la función, c) Redibújalo
    fis_bank = get_sample_question_bank("fisica")
    control_open = [q for q in fis_bank if q.id == "q-fis-12"]
    assert len(control_open) == 1
    assert len(control_open[0].sub_items) == 3
    assert "Reduce" in control_open[0].sub_items[0]
    assert "función de transferencia" in control_open[0].sub_items[1]
    assert "Redibújalo" in control_open[0].sub_items[2]
    assert control_open[0].equation_latex is not None

    # Verificar en Español la lectura de apoyo en image_caption
    esp_bank = get_sample_question_bank("espanol")
    assert any(q.image_caption and "Lectura:" in q.image_caption for q in esp_bank)

    # Materia inexistente debe responder HTTP 400
    resp_invalid = client.get("/api/sample-bank?subject=astrologia_avanzada")
    assert resp_invalid.status_code == 400


def test_custom_template_generation_and_roundtrip_parsing_docx_and_xlsx():
    """
    Puntos 4, 5 y 6: Verifica el generador de plantillas a medida en Word (.docx con tabla estructurada)
    y Excel (.xlsx), tanto por GET como por POST, y comprueba que al subir la plantilla generada
    a /api/parse-file se recuperan exactamente los tipos, temas e incisos a), b), c).
    """
    # 1. Plantilla Word (.docx) personalizada vía GET
    resp_docx = client.get(
        "/api/templates/download/docx",
        params={
            "mc_count": 3,
            "tf_count": 2,
            "open_count": 2,
            "include_sub_items": True,
            "subject": "Ingeniería de Control",
        },
    )
    assert resp_docx.status_code == 200
    assert resp_docx.content.startswith(b"PK")

    # Inspeccionar estructura de la tabla de Word generada
    doc = Document(io.BytesIO(resp_docx.content))
    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert len(table.rows) == 1 + 7  # 1 encabezado + 7 reactivos (3 MC + 2 TF + 2 Abiertas)

    # Subir el mismo .docx a /api/parse-file y verificar round-trip
    parsed_docx = client.post(
        "/api/parse-file",
        files={
            "file": (
                "Plantilla_Control.docx",
                resp_docx.content,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert parsed_docx.status_code == 200
    data_docx = parsed_docx.json()
    assert data_docx["total_questions"] == 7
    assert data_docx["type_counts"]["multiple_choice"] == 3
    assert data_docx["type_counts"]["true_false"] == 2
    assert data_docx["type_counts"]["open_question"] == 2
    assert data_docx["topics"] == {"Ingeniería de Control": 7}
    open_parsed = [q for q in data_docx["questions"] if q["type"] == "open_question"]
    assert len(open_parsed) == 2
    for oq in open_parsed:
        assert len(oq["sub_items"]) >= 3
        assert oq["sub_items"][0].startswith("a)")
        assert oq["sub_items"][1].startswith("b)")
        assert oq["sub_items"][2].startswith("c)")

    # 2. Plantilla Excel (.xlsx) personalizada vía POST /api/templates/custom
    resp_xlsx = client.post(
        "/api/templates/custom",
        json={
            "fmt": "xlsx",
            "mc_count": 4,
            "tf_count": 1,
            "open_count": 2,
            "include_sub_items": True,
            "subject": "Química Analítica",
        },
    )
    assert resp_xlsx.status_code == 200
    assert resp_xlsx.content.startswith(b"PK")

    parsed_xlsx = client.post(
        "/api/parse-file",
        files={
            "file": (
                "Plantilla_Quimica.xlsx",
                resp_xlsx.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert parsed_xlsx.status_code == 200
    data_xlsx = parsed_xlsx.json()
    assert data_xlsx["total_questions"] == 7
    assert data_xlsx["type_counts"]["multiple_choice"] == 4
    assert data_xlsx["type_counts"]["true_false"] == 1
    assert data_xlsx["type_counts"]["open_question"] == 2
    assert data_xlsx["topics"] == {"Química Analítica": 7}
    open_xlsx = [q for q in data_xlsx["questions"] if q["type"] == "open_question"]
    assert all(len(oq["sub_items"]) >= 3 for oq in open_xlsx)


def test_docx_table_parser_resilient_to_multiline_cells_and_open_sub_items():
    """
    Puntos 4 y 5: Verifica que la tabla estructurada de Word soporte saltos de línea (Enter)
    dentro de las celdas sin desconfigurarse, y que separe incisos a), b), c) en preguntas
    abiertas tanto desde la columna de incisos como desde el propio enunciado.
    """
    doc = Document()
    headers = [
        "#",
        "Tema",
        "Tipo",
        "Pregunta / Enunciado",
        "Incisos o Sub-preguntas (A, B, C...)",
        "Respuesta / Guía",
        "Puntos",
    ]
    tbl = doc.add_table(rows=1, cols=len(headers))
    for i, h in enumerate(headers):
        tbl.rows[0].cells[i].text = h

    # Fila 1: Opción múltiple con varios saltos de línea (Enter) dentro del enunciado
    r1 = tbl.add_row().cells
    r1[0].text = "1"
    r1[1].text = "Sistemas de Control"
    r1[2].text = "Opción Múltiple"
    r1[3].text = (
        "Considere un sistema en lazo cerrado con retroalimentación unitaria.\n"
        "Si la ganancia directa es G(s) = K / (s + 2),\n"
        "¿cuál es el polo en lazo cerrado?"
    )
    r1[4].text = "a) s = -2\nb) s = -(2 + K)\nc) s = K\nd) s = 0"
    r1[5].text = "B"
    r1[6].text = "2"

    # Fila 2: Pregunta abierta con sub_items explícitos en la celda de incisos
    r2 = tbl.add_row().cells
    r2[0].text = "2"
    r2[1].text = "Sistemas de Control"
    r2[2].text = "Abierta"
    r2[3].text = "Dado el diagrama de bloques mostrado en el pizarrón:\nResuelva ordenadamente cada inciso."
    r2[4].text = (
        "a) Reduce el diagrama de bloques paso a paso\n"
        "b) Saca la función de transferencia C(s)/R(s)\n"
        "c) Redibújalo en su forma canónica"
    )
    r2[5].text = "Reducción en serie y lazo de realimentación negativa."
    r2[6].text = "5"

    # Fila 3: Pregunta abierta donde el profesor escribió a), b), c) corridos en el enunciado
    r3 = tbl.add_row().cells
    r3[0].text = "3"
    r3[1].text = "Álgebra Lineal"
    r3[2].text = "Abierta"
    r3[3].text = (
        "Dada la matriz A de 2x2: "
        "a) Calcula su determinante. "
        "b) Obtén sus valores propios. "
        "c) Comprueba la traza."
    )
    r3[4].text = ""
    r3[5].text = "det(A), polinomio característico y suma de eigenvalores."
    r3[6].text = "3"

    buf = io.BytesIO()
    doc.save(buf)

    parsed = parse_file_bytes(buf.getvalue(), "examen_multilinea.docx")
    assert parsed.total_questions == 3

    q1, q2, q3 = parsed.questions
    assert q1.type == QuestionType.MULTIPLE_CHOICE
    assert "G(s) = K / (s + 2)" in q1.stem
    assert q1.correct_answer == "B"
    assert q1.points == 2.0

    assert q2.type == QuestionType.OPEN_QUESTION
    assert len(q2.sub_items) == 3
    assert q2.sub_items[0].startswith("a) Reduce el diagrama")
    assert q2.sub_items[1].startswith("b) Saca la función")
    assert q2.sub_items[2].startswith("c) Redibújalo")
    assert q2.points == 5.0

    assert q3.type == QuestionType.OPEN_QUESTION
    assert "Dada la matriz A de 2x2:" in q3.stem
    assert len(q3.sub_items) == 3
    assert q3.sub_items[0] == "a) Calcula su determinante."
    assert q3.sub_items[1] == "b) Obtén sus valores propios."
    assert q3.sub_items[2] == "c) Comprueba la traza."


def test_math_formatter_and_stem_parts_splitting():
    """
    Puntos 3 y 5: Verifica que format_math_for_document traduzca comandos LaTeX a notación
    matemática Unicode limpia y que split_stem_and_items / stem_parts separe los incisos a), b), c).
    """
    assert format_math_for_document(r"\frac{Y(s)}{X(s)}") == "(Y(s)) / (X(s))"
    assert format_math_for_document(r"\sqrt{x^{2} + y^{2}}") == "√(x² + y²)"
    assert format_math_for_document(r"2 H_2 + O_2 \rightarrow 2 H_2O") == "2 H₂ + O₂ → 2 H₂O"
    assert format_math_for_document(r"$\alpha + \beta \leq \pi \pm \Delta$") == "α + β ≤ π ± Δ"
    assert format_math_for_document(r"\int_{0}^{\infty} x^{3} dx") == "∫₀^∞ x³ dx"

    # Verificar extracción de sub_items inline en parser y en exportador
    clean_stem, subs = extract_sub_items_from_text(
        "Resuelve el circuito: a) Calcula la corriente total b) Obtén el voltaje en R1 c) Dibuja el fasor"
    )
    assert clean_stem == "Resuelve el circuito:"
    assert subs == [
        "a) Calcula la corriente total",
        "b) Obtén el voltaje en R1",
        "c) Dibuja el fasor",
    ]

    q_open = QuestionItem(
        id="q-open-test",
        topic="Control",
        type=QuestionType.OPEN_QUESTION,
        stem="Para el sistema con función de transferencia:",
        sub_items=[
            r"a) Reduce el bloque \frac{G_1}{1 + G_1 H}",
            "b) Obtén los polos",
            "c) Redibújalo",
        ],
    )
    main_lines, items = stem_parts(q_open)
    assert main_lines == ["Para el sistema con función de transferencia:"]
    assert len(items) == 3
    assert items[0] == ("a)", "Reduce el bloque (G₁) / (1 + G₁ H)")
    assert items[1] == ("b)", "Obtén los polos")
    assert items[2] == ("c)", "Redibújalo")


def test_export_pdf_and_docx_with_images_equations_captions_and_sub_items():
    """
    Puntos 3 y 5: Verifica de extremo a extremo que un banco con imágenes en Base64,
    texto complementario (image_caption), ecuaciones (equation_latex) y preguntas abiertas
    con incisos (sub_items: a), b), c)) se propague en el randomizer y se exporte sin errores
    tanto en PDF como en Word (.docx) y en el paquete .ZIP con Hoja Maestra.
    """
    sample_img_uri = get_buap_shield_data_uri()
    rich_bank = [
        QuestionItem(
            id="q-rich-mc",
            topic="Sistemas de Control",
            type=QuestionType.MULTIPLE_CHOICE,
            stem=r"¿Cuál es la ganancia estática del sistema \frac{10}{s + 5}?",
            options=["K = 2", "K = 5", "K = 10", "K = 0.5"],
            correct_answer="A",
            equation_latex=r"G(s) = \frac{10}{s + 5}",
            image_base64=sample_img_uri,
            image_caption="Figura 1. Diagrama del bloque de primer orden.",
        ),
        QuestionItem(
            id="q-rich-open",
            topic="Sistemas de Control",
            type=QuestionType.OPEN_QUESTION,
            stem="Observa el diagrama de bloques adjunto y resuelve cada inciso:",
            sub_items=[
                "a) Reduce el diagrama de bloques.",
                r"b) Saca la función de transferencia T(s) = \frac{Y(s)}{R(s)}.",
                "c) Redibújalo en su forma equivalente.",
            ],
            correct_answer=r"T(s) = \frac{G_1 G_2}{1 + G_1 G_2 H}",
            open_lines=5,
            points=3.0,
            equation_latex=r"T(s) = \frac{G_1(s) G_2(s)}{1 + G_1(s) G_2(s) H(s)}",
            image_base64=sample_img_uri,
            image_caption="Nota: Considere retroalimentación negativa en el sumador principal.",
        ),
    ]

    cfg_single = ExamConfig(
        num_versions=1,
        shuffle_questions=False,
        shuffle_options=False,
        export_formats=["pdf"],
        include_master_key=False,
        template_mode="buap",
    )

    # Verificar propagación en el motor combinatorio
    cases = generate_exam_cases(rich_bank, cfg_single)
    assert len(cases) == 1
    rq_mc, rq_open = cases[0].questions
    assert rq_mc.image_base64 == sample_img_uri
    assert rq_mc.image_caption == "Figura 1. Diagrama del bloque de primer orden."
    assert rq_mc.equation_latex == r"G(s) = \frac{10}{s + 5}"
    assert len(rq_open.sub_items) == 3

    # 1. Exportar a PDF directo
    resp_pdf = client.post(
        "/api/generate-exams",
        json=GenerateExamsRequest(config=cfg_single, questions=rich_bank).model_dump(),
    )
    assert resp_pdf.status_code == 200
    assert resp_pdf.content.startswith(b"%PDF")
    assert len(resp_pdf.content) > 2000

    # 2. Exportar a Word (.docx) directo e inspeccionar su contenido interno
    cfg_docx = cfg_single.model_copy(update={"export_formats": ["docx"]})
    resp_docx = client.post(
        "/api/generate-exams",
        json=GenerateExamsRequest(config=cfg_docx, questions=rich_bank).model_dump(),
    )
    assert resp_docx.status_code == 200
    assert resp_docx.content.startswith(b"PK")

    doc_out = Document(io.BytesIO(resp_docx.content))
    all_paragraphs_text = "\n".join(p.text for p in doc_out.paragraphs if p.text)
    all_tables_text = "\n".join(
        cell.text for tbl in doc_out.tables for row in tbl.rows for cell in row.cells if cell.text
    )

    # Verificar que los incisos a), b), c) estén en párrafos independientes en Word
    assert "a) Reduce el diagrama de bloques." in all_paragraphs_text
    assert "b) Saca la función de transferencia T(s) = (Y(s)) / (R(s))." in all_paragraphs_text
    assert "c) Redibújalo en su forma equivalente." in all_paragraphs_text

    # Verificar que las ecuaciones formateadas y los pies de figura estén en tablas destacadas
    assert "G(s) = (10) / (s + 5)" in all_tables_text
    assert "Figura 1. Diagrama del bloque de primer orden." in all_tables_text
    assert "Nota: Considere retroalimentación negativa" in all_tables_text

    # Verificar que las imágenes se hayan incrustado en el documento Word (escudo + 2 figuras)
    assert len(doc_out.inline_shapes) >= 3

    # 3. Exportar paquete .ZIP con Hoja Maestra de Respuestas
    cfg_zip = cfg_single.model_copy(
        update={"num_versions": 2, "export_formats": ["pdf", "docx"], "include_master_key": True}
    )
    resp_zip = client.post(
        "/api/generate-exams",
        json=GenerateExamsRequest(config=cfg_zip, questions=rich_bank).model_dump(),
    )
    assert resp_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp_zip.content), "r") as zf:
        assert "00_Clave_Maestra_Respuestas.pdf" in zf.namelist()
        master_pdf_bytes = zf.read("00_Clave_Maestra_Respuestas.pdf")
        assert master_pdf_bytes.startswith(b"%PDF")


def test_frontend_spa_contract_all_8_points():
    """
    Puntos 1 al 8: Verifica que el endpoint raíz '/' sirva la aplicación web y que contenga
    los elementos clave del contrato entre frontend y backend para los 8 puntos del documento.
    """
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text

    # Punto 1: Límite máximo de 30 versiones en la UI
    assert "MAX_VERSIONS = 30" in html

    # Punto 2 y 7 (actualizado con Obs. 3, 7, 8): 1 solo examen de muestra integral ('muestra'), vaciar preguntas e inicio limpio
    assert "loadSampleBank('muestra')" in html
    assert "/api/sample-bank?subject=" in html
    assert "buap_exam_generator_state_v4" in html
    assert "clearQuestionsOnly" in html
    assert "startFromScratch" in html
    assert "Vaciar preguntas" in html
    assert "Nuevo desde cero" in html

    # Punto 3: Imágenes, notas complementarias y editor de ecuaciones
    assert "equation_latex" in html
    assert "image_base64" in html
    assert "image_caption" in html
    assert "renderMath" in html

    # Puntos 4 y 6: Configurador de plantilla a medida en Word y Excel
    assert "Crear plantilla a mi medida" in html
    assert "templateModal" in html
    assert "include_sub_items" in html

    # Punto 5: Preguntas abiertas con incisos a), b), c)
    assert "sub_items" in html
    assert "Separar a), b), c) del enunciado" in html

    # Punto 8: Biblioteca 'Mis exámenes guardados'
    assert "buap_saved_exams_library_v1" in html
    assert "Mis exámenes guardados" in html
    assert "Guardar este examen en mi biblioteca" in html


def test_generate_questions_from_study_documents_pdf_docx_txt_and_json():
    """
    Módulo Generador desde Documentos de Estudio (PDF, Word, TXT y Texto):
    Valida la extracción de texto y generación automática de reactivos con respuestas
    en los endpoints POST /api/generate-from-document y POST /api/generate-from-text.
    Verifica exactitud de conteos (mc_count, tf_count, open_count), 4 opciones y letra
    correcta para opción múltiple, Verdadero/Falso para V/F, e incisos a), b), c) con
    guía de calificación para preguntas abiertas.
    """
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    academic_text = (
        "Arquitectura de Computadoras y Jerarquía de Memoria\n\n"
        "La memoria caché es una memoria de acceso ultrarrápido situada entre el procesador "
        "y la memoria principal para acelerar transferencias de datos.\n"
        "La memoria virtual es un mecanismo del sistema operativo que combina memoria RAM "
        "y almacenamiento secundario para simular mayor espacio de direccionamiento.\n"
        "La unidad aritmético lógica es el componente del procesador encargado de realizar "
        "operaciones matemáticas elementales y comparaciones lógicas.\n"
        "El principio de localidad temporal indica que una posición de memoria referenciada "
        "recientemente tiende a ser consultada nuevamente en un futuro próximo.\n"
        "El principio de localidad espacial establece que las posiciones de memoria contiguas "
        "a una referencia reciente tienen alta probabilidad de ser accedidas pronto.\n"
        "El bus de control transporta señales de sincronización y comandos entre la CPU, "
        "la memoria y los dispositivos periféricos de entrada y salida.\n"
        "El ciclo de instrucción consiste en las fases sucesivas de búsqueda, decodificación, "
        "ejecución y almacenamiento de resultados en registros.\n"
    )

    # 1. Probar POST /api/generate-from-text con JSON
    payload_json = {
        "text": academic_text,
        "title": "Arquitectura de Computadoras",
        "mc_count": 3,
        "tf_count": 2,
        "open_count": 2,
        "include_sub_items": True,
        "focus": "mixto",
    }
    resp_text = client.post("/api/generate-from-text", json=payload_json)
    assert resp_text.status_code == 200, resp_text.text
    data_txt = resp_text.json()

    assert data_txt["total_questions"] == 7
    assert data_txt["type_counts"]["multiple_choice"] == 3
    assert data_txt["type_counts"]["true_false"] == 2
    assert data_txt["type_counts"]["open_question"] == 2

    # Validar estructura y respuestas en las preguntas generadas
    mc_questions = [q for q in data_txt["questions"] if q["type"] == "multiple_choice"]
    tf_questions = [q for q in data_txt["questions"] if q["type"] == "true_false"]
    open_questions = [q for q in data_txt["questions"] if q["type"] == "open_question"]

    assert len(mc_questions) == 3
    for q in mc_questions:
        assert len(q["options"]) == 4
        assert q["correct_answer"] in ("A", "B", "C", "D")
        assert len(q["stem"]) > 10

    assert len(tf_questions) == 2
    for q in tf_questions:
        assert q["options"] == ["Verdadero", "Falso"]
        assert q["correct_answer"] in ("Verdadero", "Falso")
        assert len(q["stem"]) > 10

    assert len(open_questions) == 2
    for q in open_questions:
        assert len(q["sub_items"]) == 3
        assert q["sub_items"][0].startswith("a)")
        assert q["sub_items"][1].startswith("b)")
        assert q["sub_items"][2].startswith("c)")
        assert len(q["correct_answer"]) > 10
        assert "Guía de calificación" in q["correct_answer"] or len(q["correct_answer"]) >= 20

    # 2. Probar POST /api/generate-from-document con documento Word (.docx)
    doc = Document()
    doc.add_heading("Arquitectura de Computadoras y Jerarquía de Memoria", level=1)
    for line in academic_text.strip().split("\n"):
        if line.strip():
            doc.add_paragraph(line.strip())
    docx_stream = io.BytesIO()
    doc.save(docx_stream)

    resp_docx = client.post(
        "/api/generate-from-document",
        data={
            "mc_count": "2",
            "tf_count": "3",
            "open_count": "1",
            "include_sub_items": "true",
            "focus": "conceptos",
        },
        files={
            "file": (
                "apuntes_arquitectura.docx",
                docx_stream.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp_docx.status_code == 200, resp_docx.text
    data_docx = resp_docx.json()
    assert data_docx["total_questions"] == 6
    assert data_docx["type_counts"]["multiple_choice"] == 2
    assert data_docx["type_counts"]["true_false"] == 3
    assert data_docx["type_counts"]["open_question"] == 1

    # 3. Probar POST /api/generate-from-document con documento PDF (.pdf)
    pdf_stream = io.BytesIO()
    c = canvas.Canvas(pdf_stream, pagesize=letter)
    y_pos = 750
    for line in academic_text.strip().split("\n"):
        if line.strip():
            c.drawString(72, y_pos, line.strip())
            y_pos -= 22
    c.save()

    resp_pdf = client.post(
        "/api/generate-from-document",
        data={
            "mc_count": "4",
            "tf_count": "1",
            "open_count": "2",
            "include_sub_items": "true",
            "focus": "aplicacion",
        },
        files={
            "file": (
                "apuntes_arquitectura.pdf",
                pdf_stream.getvalue(),
                "application/pdf",
            )
        },
    )
    assert resp_pdf.status_code == 200, resp_pdf.text
    data_pdf = resp_pdf.json()
    assert data_pdf["total_questions"] == 7
    assert data_pdf["type_counts"]["multiple_choice"] == 4
    assert data_pdf["type_counts"]["true_false"] == 1
    assert data_pdf["type_counts"]["open_question"] == 2

    # 4. Validar rechazo con código 400 o 422 cuando el texto es insuficiente o vacío
    resp_empty_doc = client.post(
        "/api/generate-from-document",
        data={"text": "muy corto"},
    )
    assert resp_empty_doc.status_code == 400

    resp_empty_text = client.post(
        "/api/generate-from-text",
        json={"text": "corto", "mc_count": 2, "tf_count": 1, "open_count": 1},
    )
    assert resp_empty_text.status_code in (400, 422)


def test_help_guide_assets_and_frontend_interactive_elements():
    """
    Módulo Centro de Ayuda Humana y Maquetas Interactivas:
    Verifica que el endpoint /help_guide_assets.js sirva correctamente las 7 guías
    ilustradas y que frontend/index.html contenga los botones '?', el modal de ayuda,
    el resaltado interactivo en pantalla y el generador desde documentos.
    """
    # 1. Verificar endpoint /help_guide_assets.js
    resp_assets = client.get("/help_guide_assets.js")
    assert resp_assets.status_code == 200
    assert "application/javascript" in resp_assets.headers.get("content-type", "")
    js_text = resp_assets.text
    assert "BUAP_HELP_GUIDES" in js_text

    # Validar presencia de las 7 guías con su estructura de maqueta
    expected_guide_ids = [
        "quick_overview",
        "upload_and_templates",
        "study_doc_generator",
        "question_editor_and_math",
        "versions_and_shuffle",
        "design_and_export",
        "saved_library_and_rail",
    ]
    for gid in expected_guide_ids:
        assert gid in js_text

    assert "mockupHtml" in js_text
    assert "targetSelector" in js_text
    assert "tip" in js_text

    # 2. Verificar integración en frontend/index.html (limpieza visual sin botones '?' ni modal de tutorial)
    resp_ui = client.get("/")
    assert resp_ui.status_code == 200
    html = resp_ui.text

    assert "btnHowToUse" not in html
    assert "¿Cómo se usa?" not in html
    assert 'id="helpGuideModal"' not in html

    # Generador desde documentos de estudio
    assert "studyDocModal" in html
    assert "btnOpenStudyGenerator" in html
    assert "/api/generate-from-document" in html
    assert "studyForm" in html


def test_code_review_threadpool_offloading_in_main(monkeypatch):
    """
    Code Review Punto 1:
    Verifica que generate_from_document_endpoint ejecute extract_study_text y
    generate_questions_from_study_material fuera del event loop usando run_in_threadpool.
    """
    from backend import main as main_module
    from backend.services.study_generator_service import (
        extract_study_text,
        generate_questions_from_study_material,
    )
    from starlette.concurrency import run_in_threadpool as original_run_in_threadpool

    called_functions = []

    async def tracking_run_in_threadpool(func, *args, **kwargs):
        called_functions.append(func)
        return await original_run_in_threadpool(func, *args, **kwargs)

    monkeypatch.setattr(main_module, "run_in_threadpool", tracking_run_in_threadpool)

    doc_content = (
        "La memoria principal almacena programas y datos activos para el procesador.\n"
        "La memoria caché acelera la transferencia de información hacia la unidad central.\n"
        "El bus del sistema comunica los componentes de la arquitectura de Von Neumann.\n"
    ).encode("utf-8")

    resp = client.post(
        "/api/generate-from-document",
        data={"mc_count": "1", "tf_count": "1", "open_count": "0"},
        files={"file": ("apuntes.txt", doc_content, "text/plain")},
    )
    assert resp.status_code == 200, resp.text
    assert extract_study_text in called_functions
    assert generate_questions_from_study_material in called_functions


def test_code_review_pdf_fallback_decompression_limit():
    """
    Code Review Punto 2.A:
    Verifica que _extract_pdf_fallback aplique descompresión acotada con zlib.decompressobj()
    y salte streams que excedan MAX_PDF_STREAM_BYTES (evitando bombas de descompresión).
    """
    import zlib
    from backend.services.study_generator_service import (
        MAX_PDF_STREAM_BYTES,
        _extract_pdf_fallback,
    )

    # 1. Un stream normal que cabe dentro del límite se extrae correctamente
    valid_text_stream = b"BT /F1 12 Tf (Contenido Valido Extraido) Tj ET"
    valid_compressed = zlib.compress(valid_text_stream)
    valid_pdf_data = b"%PDF-1.4\nstream\n" + valid_compressed + b"\nendstream\n%%EOF"
    extracted_valid = _extract_pdf_fallback(valid_pdf_data)
    assert "Contenido Valido Extraido" in extracted_valid

    # 2. Un stream malicioso que al descomprimirse supera MAX_PDF_STREAM_BYTES se descarta
    oversized_raw = b"BT (BOMBA_DE_MEMORIA) Tj ET\n" * ((MAX_PDF_STREAM_BYTES // 20) + 1000)
    assert len(oversized_raw) > MAX_PDF_STREAM_BYTES
    oversized_compressed = zlib.compress(oversized_raw)

    malicious_pdf_data = (
        b"%PDF-1.4\n"
        b"stream\n" + oversized_compressed + b"\nendstream\n"
        b"stream\n" + valid_compressed + b"\nendstream\n"
        b"%%EOF"
    )
    extracted = _extract_pdf_fallback(malicious_pdf_data)
    assert "BOMBA_DE_MEMORIA" not in extracted
    assert "Contenido Valido Extraido" in extracted


def test_code_review_heading_vs_numbered_notes_segmentation():
    """
    Code Review Punto 2.B:
    Verifica que _looks_like_heading y _segment distingan encabezados numerados
    (p. ej. '1.1 Arquitectura del Computador') de oraciones numeradas
    ('1. El procesador ejecuta instrucciones...'), preservando las notas para _build_facts.
    """
    from backend.services.study_generator_service import (
        _build_facts,
        _looks_like_heading,
        _segment,
    )

    # 1. Encabezados reales reconocidos
    h1 = _looks_like_heading("1. Arquitectura de Computadoras", "")
    h2 = _looks_like_heading("1.1 Jerarquía de Memoria", "")
    assert h1 == "Arquitectura de Computadoras"
    assert h2 == "Jerarquía de Memoria"

    # 2. Oración numerada explicativa -> NO debe clasificarse como encabezado
    sent_numbered = "1. El procesador ejecuta las instrucciones de la memoria principal mediante ciclos secuenciales."
    assert _looks_like_heading(sent_numbered, "") is None

    # 3. En _segment, las oraciones numeradas deben preservarse sin el prefijo '1.'
    raw_notes = (
        "Unidad 1: Sistemas Digitales\n"
        "1. El procesador ejecuta las instrucciones de la memoria principal mediante ciclos secuenciales.\n"
        "2. La memoria caché reduce la latencia de acceso a los datos más utilizados por el procesador.\n"
        "3. El bus de control transporta las señales de temporización y estado de los dispositivos.\n"
    )
    sections = _segment(raw_notes, fallback_topic="Sistemas")
    all_sents = [s for sec in sections for s in sec["sentences"]]
    assert len(all_sents) == 3
    assert not any(s.startswith("1.") or s.startswith("2.") or s.startswith("3.") for s in all_sents)
    assert any("procesador ejecuta las instrucciones" in s for s in all_sents)

    # 4. _build_facts debe extraer hechos a partir de esas notas numeradas
    facts = _build_facts(sections)
    assert len(facts) >= 2
    assert any(
        "procesador" in str(f.get("concept", "")).lower()
        or "procesador" in str(f.get("sentence", "")).lower()
        for f in facts
    )


def test_code_review_statement_false_contradiction_and_fallback():
    """
    Code Review Punto 2.C:
    Verifica que _statement_false construya falsedad únicamente mediante transformación de contradicción
    (_negate) sin cruzar conceptos o predicados entre oraciones, y que cuando no haya contradicción
    posible (None), _heuristic_questions mantenga la afirmación verdadera con 'Verdadero'.
    """
    from backend.services.study_generator_service import (
        _heuristic_questions,
        _negate,
        _statement_false,
    )

    # 1. Contradicción limpia con _negate
    fact_negatable = {
        "kind": "def",
        "concept": "La memoria RAM",
        "verb": "es",
        "pred": "un tipo de almacenamiento volátil y rápido.",
        "sentence": "La memoria RAM es un tipo de almacenamiento volátil y rápido.",
        "topic": "Memorias",
    }
    false_stmt = _statement_false(fact_negatable)
    assert false_stmt is not None
    assert "no es" in false_stmt
    assert "memoria ram" in false_stmt.lower()

    # 2. Si no es negable o no se puede establecer contradicción, _statement_false devuelve None
    fact_non_negatable = {
        "kind": "sentence",
        "concept": "Cálculo",
        "verb": None,
        "pred": None,
        "sentence": "Simulaciones cuánticas avanzadas.",
        "topic": "Cálculo",
    }
    assert _statement_false(fact_non_negatable) is None

    # 3. En _heuristic_questions, si false_stmt es None, mantiene tf_answer='Verdadero'
    text_custom = (
        "Tema: Topología de Redes\n"
        "La topología en estrella conecta todos los nodos hacia un conmutador central.\n"
        "La topología en anillo transmite información unidireccionalmente mediante un testigo lógico.\n"
        "La topología en malla proporciona redundancia múltiple de rutas de comunicación física.\n"
    )
    questions, _ = _heuristic_questions(
        text_custom, "redes.txt", mc=1, tf=2, op=0, sub=False, focus="mixto"
    )
    tf_qs = [q for q in questions if q.type == QuestionType.TRUE_FALSE]
    assert len(tf_qs) == 2
    for q in tf_qs:
        assert q.correct_answer in ("Verdadero", "Falso")
        if q.correct_answer == "Falso":
            assert "no " in q.stem.lower()


def test_code_review_focus_keywords_aplicacion_mapping():
    """
    Code Review Punto 2.D:
    Verifica que _FOCUS_KEYWORDS resuelva focus='aplicacion' (singular) y focus='aplicaciones' (plural)
    hacia las palabras clave correspondientes y priorice reactivos aplicados en _order_facts.
    """
    from backend.services.study_generator_service import _FOCUS_KEYWORDS, _order_facts

    assert "aplicacion" in _FOCUS_KEYWORDS
    assert "aplicaciones" in _FOCUS_KEYWORDS

    pattern = _FOCUS_KEYWORDS["aplicacion"]
    assert pattern.search("Este algoritmo se aplica en sistemas de procesamiento de imágenes.")
    assert pattern.search("Un ejemplo práctico es el protocolo de enrutamiento OSPF.")
    assert pattern.search("La memoria caché permite optimizar el tiempo de ejecución.")

    facts = [
        {
            "topic": "Algoritmos",
            "sentence": "La complejidad temporal de ordenamiento por inserción es de orden cuadrático.",
            "concept": "Complejidad",
            "kind": "sentence",
            "score": 1.0,
        },
        {
            "topic": "Algoritmos",
            "sentence": "Este algoritmo se aplica en sistemas embebidos porque utiliza un espacio de memoria mínimo.",
            "concept": "Algoritmo",
            "kind": "sentence",
            "score": 1.0,
        },
    ]

    ordered_singular = _order_facts([dict(f) for f in facts], focus="aplicacion")
    assert "se aplica" in ordered_singular[0]["sentence"]

    ordered_plural = _order_facts([dict(f) for f in facts], focus="aplicaciones")
    assert "se aplica" in ordered_plural[0]["sentence"]


def test_code_review_mc_stems_and_pick_distractors_isolation():
    """
    Code Review Punto 2.E:
    Verifica que los stems no-definición pregunten específicamente por «{concept}»
    y que _pick_distractors excluya oraciones que también mencionen el concepto objetivo.
    """
    from backend.services.study_generator_service import _mc_stems, _pick_distractors

    # 1. Stems no-definición deben incluir explícitamente «{concept}»
    stems_sentence = _mc_stems("Redes", "VLAN", kind="sentence")
    for s in stems_sentence:
        assert "«VLAN»" in s

    # 2. _pick_distractors debe excluir candidatos que compartan o mencionen el concepto objetivo
    f_target = {
        "topic": "Redes",
        "concept": "VLAN",
        "sentence": "La VLAN segmenta lógicamente las redes locales en dominios de difusión independientes.",
        "kind": "def",
        "canon": "es",
        "pred": "una red de área local virtual que segmenta dominios de difusión.",
        "only_pred": True,
    }
    facts_pool = [
        f_target,
        {
            "topic": "Redes",
            "concept": "Enrutador",
            "sentence": "El enrutador interconecta subredes y examina direcciones IP de destino.",
            "kind": "def",
            "canon": "es",
            "pred": "un dispositivo que interconecta diferentes redes lógicas.",
            "only_pred": True,
        },
        {
            "topic": "Redes",
            "concept": "VLAN Trunking",
            "sentence": "El enlace troncal de VLAN transporta tráfico etiquetado bajo el estándar 802.1Q.",
            "kind": "def",
            "canon": "es",
            "pred": "un enlace físico que transporta múltiples redes virtuales.",
            "only_pred": True,
        },
        {
            "topic": "Redes",
            "concept": "Switch L2",
            "sentence": "El conmutador conmuta tramas basándose en tablas de direcciones MAC físicas.",
            "kind": "def",
            "canon": "es",
            "pred": "un equipo de capa de enlace que aprende direcciones MAC.",
            "only_pred": True,
        },
    ]

    distractors, _ = _pick_distractors(
        f_target,
        facts_pool,
        correct="una red de área local virtual que segmenta dominios de difusión.",
        k=2,
    )
    for d in distractors:
        assert "vlan" not in d.lower()


def test_code_review_call_ai_pollinations_privacy_guard(monkeypatch):
    """
    Code Review Punto 2.F:
    Verifica que _call_ai nunca envíe apuntes a pollinations por defecto,
    ni como fallback tras fallo de proveedores con API key, exigiendo opt-in explícito
    (STUDY_ALLOW_POLLINATIONS=1) y ausencia de otro proveedor configurado.
    """
    import httpx
    from backend.services.study_generator_service import _call_ai

    posted_urls = []

    def mock_post(url, **kwargs):
        posted_urls.append(str(url))
        raise httpx.RequestError("Mock network failure")

    monkeypatch.setattr(httpx, "post", mock_post)

    # 1. Por defecto: sin llaves y sin STUDY_ALLOW_POLLINATIONS -> NO debe intentar pollinations
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("STUDY_ALLOW_POLLINATIONS", raising=False)

    res = _call_ai("Prompt con apuntes confidenciales")
    assert res is None
    assert len(posted_urls) == 0

    # 2. Con proveedor configurado (GEMINI_API_KEY) pero que falla: NO debe hacer fallback a pollinations
    monkeypatch.setenv("GEMINI_API_KEY", "dummy_key")
    monkeypatch.delenv("STUDY_ALLOW_POLLINATIONS", raising=False)
    posted_urls.clear()

    res = _call_ai("Prompt confidencial")
    assert res is None
    assert len(posted_urls) == 1
    assert "generativelanguage.googleapis.com" in posted_urls[0]
    assert "pollinations" not in posted_urls[0]

    # 3. Solo con opt-in explícito STUDY_ALLOW_POLLINATIONS=1 Y sin otras llaves se contacta pollinations
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("STUDY_ALLOW_POLLINATIONS", "1")
    posted_urls.clear()

    res = _call_ai("Prompt")
    assert res is None
    assert len(posted_urls) == 1
    assert "pollinations.ai" in posted_urls[0]


def test_code_review_parse_ai_questions_strict_options_validation():
    """
    Code Review Punto 2.G:
    Verifica que _parse_ai_questions valide estrictamente raw_opts = it.get('options')
    (exigiendo isinstance list de longitud 4 con 4 strings no vacíos) antes de normalizar.
    """
    import json
    from backend.services.study_generator_service import _parse_ai_questions

    invalid_cases = [
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": None, "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": "Opcion A, B, C, D", "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": ["A", "B", "C"], "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": ["A", "B", "C", "D", "E"], "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": ["A", "", "C", "D"], "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": ["A", None, "C", "D"], "correct_answer": "A"},
        {"type": "multiple_choice", "stem": "¿Qué es la memoria?", "options": ["A", 42, "C", "D"], "correct_answer": "A"},
    ]

    for it in invalid_cases:
        raw_json = json.dumps({"questions": [it]})
        parsed = _parse_ai_questions(raw_json, mc=1, tf=0, op=0, sub=False, default_topic="Test")
        assert len(parsed) == 0, f"Debe descartar caso inválido: {it}"

    valid_item = {
        "type": "multiple_choice",
        "stem": "¿Cuál es la función del registro de instrucción?",
        "options": [
            "Almacenar la instrucción en ejecución",
            "Controlar la ALU",
            "Guardar direcciones de memoria",
            "Temporizar el reloj",
        ],
        "correct_answer": "A",
    }
    raw_valid = json.dumps({"questions": [valid_item]})
    parsed_valid = _parse_ai_questions(raw_valid, mc=1, tf=0, op=0, sub=False, default_topic="Test")
    assert len(parsed_valid) == 1
    assert parsed_valid[0].correct_answer == "A"
    assert len(parsed_valid[0].options) == 4


def test_code_review_frontend_guards_in_index_html():
    """
    Code Review Punto 3:
    Verifica que frontend/index.html posea la guardia `isGeneratingStudy.value`
    en startFromScratch, loadFromLibrary, uploadAndParseFile y locateInScreen.
    """
    from pathlib import Path

    index_path = Path("frontend/index.html")
    assert index_path.exists(), "frontend/index.html debe existir"
    content = index_path.read_text(encoding="utf-8")

    targets = [
        "startFromScratch",
        "loadFromLibrary",
        "uploadAndParseFile",
        "locateInScreen",
    ]

    for func_name in targets:
        idx = content.find(f"const {func_name} =")
        assert idx != -1, f"Función {func_name} no encontrada en index.html"
        block = content[idx : idx + 300]
        assert "isGeneratingStudy.value" in block, f"Guardia isGeneratingStudy ausente en {func_name}"
        assert "return" in block, f"Retorno temprano ausente en {func_name}"


def test_obs1_corrupted_pdf_fonts_operators_and_unreadable_rejection():
    """
    Observación 1: Verifica que el extractor y generador desde documentos filtre operadores PDF
    (0 Td, Tj, TJ, Tf, ET, BT), símbolos basura (,. & + . "), texto cifrado por desplazamiento
    ($PDGRU ORUHV LULGLDQD) y caracteres de reemplazo (■, \ufffd), sin generar preguntas sobre
    «0 Td» ni meter basura en los incisos, y que lance un error claro cuando el documento sea ilegible.
    """
    import zlib
    import pytest
    from backend.services.study_generator_service import (
        _is_valid_concept,
        _is_valid_spanish_sentence,
        extract_study_text,
        generate_questions_from_study_material,
    )

    # 1. Validadores léxicos unitarios
    assert not _is_valid_spanish_sentence("0 Td (Texto) Tj ET BT /F1 12 Tf")
    assert not _is_valid_spanish_sentence("$PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO")
    assert not _is_valid_spanish_sentence('La fuente corrupta produce ■■■ y \ufffd\ufffd en el párrafo.')
    assert not _is_valid_spanish_sentence(',. & + . " / % $ # @ ! * ~ ^')
    assert _is_valid_spanish_sentence(
        "La memoria caché almacena datos de uso frecuente para acelerar el acceso del procesador."
    )

    assert not _is_valid_concept("0 Td")
    assert not _is_valid_concept("Tj")
    assert not _is_valid_concept("$PDGRU")
    assert not _is_valid_concept("A-123")
    assert _is_valid_concept("Memoria caché")

    # 2. PDF con stream Flate que contiene operadores y texto desplazado
    raw_stream = zlib.compress(
        b'BT /F1 12 Tf 0 Td ($PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO) Tj 0 -14 Td (,. & + . " / % $) Tj ET'
    )
    corrupt_pdf = (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(raw_stream)).encode("ascii")
        + b" /Filter /FlateDecode >>\nstream\n"
        + raw_stream
        + b"\nendstream\nendobj\n%%EOF"
    )
    extracted = extract_study_text(corrupt_pdf, "corrupto.pdf")
    assert "0 Td" not in extracted
    assert "Tj" not in extracted
    assert "PDGRU" not in extracted

    # 3. Documento completamente ilegible debe lanzar ValueError claro y responder 400 en el endpoint
    corrupt_text = (
        "0 Td Tj ET BT /F1 12 Tf\n"
        "$PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO\n"
        ',. & + . " / % $ # @ ! *\n'
        "■■■■ \ufffd\ufffd\ufffd □□□ ▪▪▪\n"
    )
    with pytest.raises(ValueError) as exc_info:
        generate_questions_from_study_material(
            corrupt_text, filename="corrupto.pdf", mc_count=2, tf_count=1, open_count=1
        )
    assert "No se pudo extraer texto legible" in str(exc_info.value)

    resp_bad = client.post(
        "/api/generate-from-document",
        data={"text": corrupt_text, "mc_count": "2", "tf_count": "1", "open_count": "1"},
    )
    assert resp_bad.status_code == 400
    assert "No se pudo extraer texto legible" in resp_bad.json()["detail"]

    # 4. Documento mixto (basura PDF intercalada con oraciones válidas) debe filtrar toda la basura
    mixed_text = (
        "0 Td (Operador) Tj ET BT /F1 12 Tf\n"
        "$PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO\n"
        ',. & + . " / % $ # @ ! *\n'
        "Renglón dañado con cajas ■■ y reemplazos \ufffd que debe descartarse.\n"
        "La memoria caché es una memoria rápida situada entre el procesador y la memoria principal para acelerar accesos.\n"
        "La memoria virtual es una técnica del sistema operativo que emplea almacenamiento secundario para ampliar la memoria.\n"
        "El procesador ejecuta instrucciones mediante un ciclo continuo de búsqueda, decodificación y ejecución en la unidad.\n"
    )
    parsed = generate_questions_from_study_material(
        mixed_text, filename="apuntes_mixtos.pdf", mc_count=3, tf_count=2, open_count=1
    )
    assert parsed.total_questions == 6
    for q in parsed.questions:
        combined = " ".join([q.stem, q.correct_answer] + q.options + q.sub_items)
        for forbidden in ("0 Td", "Tj", "PDGRU", "■", "\ufffd", ",. & +"):
            assert forbidden not in combined, f"Se filtró basura '{forbidden}' en el reactivo: {combined}"


def test_obs2_paper_saving_images_in_pdf_docx_and_html_template():
    """
    Observación 2: Verifica el ahorro de papel en preguntas con imagen tanto en PDF (ReportLab)
    como en Word (.docx) y en la plantilla HTML (exam_template.html), asegurando dimensiones
    compactas y que una pregunta con imagen + incisos + renglones a mitad de página no deje
    media hoja en blanco por un KeepTogether monolítico.
    """
    from pypdf import PdfReader
    from backend.services.pdf_service import _jinja_env, render_exam_pdf_bytes
    from backend.services.docx_service import render_exam_docx_bytes

    muestra = get_sample_question_bank("muestra")
    img_q = next(q for q in muestra if q.image_base64)
    questions = [muestra[0], muestra[1], img_q, muestra[2]]
    cfg = ExamConfig(num_versions=1, shuffle_questions=False, shuffle_options=False)
    cases = generate_exam_cases(questions, cfg)

    # 1. PDF: la pregunta 3 con imagen e incisos a), b), c) debe iniciar en la página 1
    pdf_bytes = render_exam_pdf_bytes(cases[0], cfg)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    page1_text = reader.pages[0].extract_text() or ""
    assert "3. Observa el diagrama" in page1_text
    assert "a)" in page1_text

    # 2. Word (.docx): las imágenes deben respetar max_w_in <= 3.0 y max_h_in <= 1.55 pulgadas
    docx_bytes = render_exam_docx_bytes(cases[0], cfg)
    doc = Document(io.BytesIO(docx_bytes))
    assert len(doc.inline_shapes) >= 2
    for shape in doc.inline_shapes:
        assert shape.width.inches <= 3.05
        assert shape.height.inches <= 1.60

    # 3. Plantilla HTML: dimensiones compactas y reglas de salto de página y corte de palabra
    tpl = _jinja_env.get_template("exam_template.html")
    rendered_html = tpl.render(
        case=cases[0], config=cfg, header=cfg.header_data, buap_logo_uri="data:image/png;base64,"
    )
    assert "max-height: 125px" in rendered_html
    assert "max-width: 75%" in rendered_html
    assert "break-after: avoid" in rendered_html
    assert "overflow-wrap: anywhere" in rendered_html


def test_obs3_7_8_9_10_11_single_sample_bank_and_frontend_ux_cleanup():
    """
    Observaciones 3, 7, 8, 9, 10 y 11:
    - Verifica que GET /api/sample-bank?subject=muestra (y demo) devuelva el examen de muestra
      integral de 7 preguntas con todas las combinaciones posibles.
    - Verifica la limpieza visual en frontend/index.html.
    """
    for alias in ("muestra", "demo"):
        resp = client.get(f"/api/sample-bank?subject={alias}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_questions"] == 7
        qs = data["questions"]
        assert len(qs) == 7

        # 1. Opción múltiple con 4 incisos
        assert any(q["type"] == "multiple_choice" and len(q["options"]) == 4 for q in qs)
        # 2. Verdadero o falso
        assert any(q["type"] == "true_false" and q["options"] == ["Verdadero", "Falso"] for q in qs)
        # 3. Abierta simple (sin sub_items)
        assert any(q["type"] == "open_question" and not q["sub_items"] for q in qs)
        # 4. Abierta con varios incisos a), b), c)
        assert any(q["type"] == "open_question" and len(q["sub_items"]) == 3 for q in qs)
        # 5. Pregunta con ecuación matemática
        assert any(q.get("equation_latex") for q in qs)
        # 6. Pregunta con texto de apoyo / lectura breve
        assert any(q.get("image_caption") and "Lectura:" in q["image_caption"] for q in qs)
        # 7. Pregunta con imagen Base64 + incisos a), b), c)
        assert any(
            q.get("image_base64")
            and q["image_base64"].startswith("data:image/png;base64,")
            and len(q["sub_items"]) == 3
            for q in qs
        )

    resp_ui = client.get("/")
    assert resp_ui.status_code == 200
    html = resp_ui.text

    # Eliminación de eslogan, tutorial visual '?', selector lateral y vista previa en Paso 2
    assert "Varios exámenes distintos en segundos, sin errores al calificar" not in html
    assert "¿Cómo se usa?" not in html
    assert "btnHowToUse" not in html
    assert "Probar ejemplo de" not in html
    assert 'id="railSampleSelect"' not in html
    assert 'id="livePreviewStep2"' not in html
    assert "Hoja de vista previa en vivo" not in html
    assert "preg./hoja × versiones" not in html

    # Indicadores separados en el Paso 2 y botones de navegación cortos con flecha
    assert "No. de preguntas:" in html
    assert "Versiones:" in html
    assert "Paso anterior" in html
    assert "Versiones y mezcla" in html
    assert "Diseño y descarga" in html


def test_obs4_math_rendering_strips_all_latex_spacing_and_backslashes():
    """
    Observación 4: Verifica que format_math_for_document en backend y renderMath en
    frontend/index.html conviertan '\\int 2x \\, dx' en '∫ 2x dx' sin dejar ningún '\\'.
    """
    from pathlib import Path

    assert format_math_for_document(r"\int 2x \, dx") == "∫ 2x dx"
    complex_expr = r"\left( \int 2x \, dx \; + \: \mathrm{sen}(x) \quad \mathbf{v} \right) \!"
    cleaned = format_math_for_document(complex_expr)
    assert "\\" not in cleaned
    assert "∫ 2x dx" in cleaned

    html = Path("frontend/index.html").read_text(encoding="utf-8")
    assert "renderMath" in html
    assert "formatMathText" in html
    assert r".replace(/\\[,;: ]/g, ' ')" in html
    assert r".replace(/\\/g, '')" in html


def test_obs5_and_6_confirmation_modals_and_image_caption_1200_limit():
    """
    Observaciones 5, 6 y Pág. 10:
    - Verifica que updateLibraryEntry, clearQuestionsOnly, startFromScratch y deleteLibraryEntry
      pidan confirmación con askConfirm y confirmActionModal antes de sobrescribir o borrar.
    - Verifica el límite de 1200 caracteres en image_caption (truncado en QuestionItem y
      maxlength="1200" + clases de scroll/wrap en QuestionExtras).
    """
    from pathlib import Path

    long_text = "Lectura extensa: " + ("palabra " * 250)
    assert len(long_text) > 1200
    item = QuestionItem(id="q-cap", stem="Pregunta con lectura", image_caption=long_text)
    assert item.image_caption is not None
    assert len(item.image_caption) <= 1200

    html = Path("frontend/index.html").read_text(encoding="utf-8")
    assert 'id="confirmActionModal"' in html
    assert 'maxlength="1200"' in html
    assert "/ 1200 caracteres" in html
    assert "break-words [overflow-wrap:anywhere]" in html
    assert "max-h-32 overflow-y-auto pr-1" in html

    for fn in ("updateLibraryEntry", "clearQuestionsOnly", "startFromScratch", "deleteLibraryEntry"):
        idx = html.find(f"const {fn} =")
        assert idx != -1, f"No se encontró {fn}"
        snippet = html[idx : idx + 450]
        assert "askConfirm(" in snippet, f"{fn} debe invocar askConfirm antes de ejecutar la acción"


# ===========================================================================
# ETAPA 2 - VERIFICACION DE EXTRACTORES, OCR, MULTILINGUE Y FRONTEND
# ===========================================================================
_E2_GARBAGE = ("■", "�", "0 Td", " Tj", "PDGRU", "□", "▪")
_ODF_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
)


def _e2_post_document(filename: str, data: bytes, mc: int = 3, tf: int = 2, op: int = 1):
    return client.post(
        "/api/generate-from-document",
        files={"file": (filename, data, "application/octet-stream")},
        data={"mc_count": str(mc), "tf_count": str(tf), "open_count": str(op)},
    )


def _e2_question_text(q: dict) -> str:
    return " ".join([q["stem"], q["correct_answer"]] + list(q["options"]) + list(q["sub_items"]))


def _e2_assert_clean_generation(data: dict, mc: int, tf: int, op: int) -> None:
    assert data["needs_ocr"] is False
    assert data["total_questions"] == mc + tf + op
    assert data["type_counts"] == {"multiple_choice": mc, "true_false": tf, "open_question": op}
    assert len(data["questions"]) == mc + tf + op
    for q in data["questions"]:
        combined = _e2_question_text(q)
        for bad in _E2_GARBAGE:
            assert bad not in combined, f"Carácter/operador basura {bad!r} en el reactivo: {combined}"
        assert q["stem"].strip()
        assert q["correct_answer"].strip()
        if q["type"] == "multiple_choice":
            assert len(q["options"]) == 4
            assert len(set(q["options"])) == 4, "Las opciones de un reactivo deben ser distintas"
            assert q["correct_answer"] in ("A", "B", "C", "D")
        elif q["type"] == "true_false":
            assert q["correct_answer"] in q["options"]


def _e2_odf_zip(mime: str, body_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), mime)  # sin comprimir y primero (norma ODF)
        zf.writestr(
            "content.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<office:document-content {_ODF_NS} office:version="1.2">'
            f"<office:body>{body_xml}</office:body></office:document-content>",
        )
        zf.writestr(
            "META-INF/manifest.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>',
        )
    return buf.getvalue()


def _e2_build_pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Fotosíntesis"
    tf1 = s1.placeholders[1].text_frame
    tf1.text = "La fotosíntesis es el proceso mediante el cual las plantas convierten la luz solar en energía química."
    tf1.add_paragraph().text = "La clorofila es el pigmento verde que absorbe la luz en los cloroplastos de las hojas."
    s1.notes_slide.notes_text_frame.text = (
        "El estoma es la estructura que permite el intercambio de gases entre la hoja y la atmósfera."
    )

    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Respiración celular"
    tf2 = s2.placeholders[1].text_frame
    tf2.text = "La mitocondria es el orgánulo donde se produce la respiración celular aerobia."
    tf2.add_paragraph().text = "El ATP es la molécula que almacena y transporta energía dentro de la célula."

    s3 = prs.slides.add_slide(prs.slide_layouts[5])
    s3.shapes.title.text = "Comparación de procesos"
    table = s3.shapes.add_table(3, 2, Inches(1), Inches(2), Inches(6), Inches(2)).table
    for r, row in enumerate([["Proceso", "Organelo"], ["Fotosíntesis", "Cloroplasto"], ["Respiración", "Mitocondria"]]):
        for k, val in enumerate(row):
            table.cell(r, k).text = val
    s3.notes_slide.notes_text_frame.text = (
        "El ciclo de Calvin es la fase oscura de la fotosíntesis que fija el dióxido de carbono en azúcares."
    )
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _e2_build_odp() -> bytes:
    def frame(t: str) -> str:
        return f"<draw:frame><draw:text-box><text:p>{t}</text:p></draw:text-box></draw:frame>"

    def notes(t: str) -> str:
        return f"<presentation:notes>{frame(t)}</presentation:notes>"

    body = (
        "<office:presentation>"
        '<draw:page draw:name="p1">'
        + frame("Redes de computadoras")
        + "<draw:frame><draw:text-box><text:list>"
        "<text:list-item><text:p>El protocolo TCP es un protocolo orientado a conexión que garantiza la entrega ordenada de los datos.</text:p></text:list-item>"
        "<text:list-item><text:p>El protocolo UDP es un protocolo sin conexión que prioriza la velocidad sobre la confiabilidad.</text:p></text:list-item>"
        "</text:list></draw:text-box></draw:frame>"
        + notes("El enrutador es el dispositivo que reenvía paquetes entre redes distintas usando tablas de rutas.")
        + "</draw:page>"
        '<draw:page draw:name="p2">'
        + frame("Direccionamiento")
        + frame("La dirección IP es el identificador lógico que se asigna a cada interfaz conectada a una red.")
        + frame("El protocolo DNS es el servicio que traduce nombres de dominio a direcciones IP numéricas.")
        + "</draw:page>"
        '<draw:page draw:name="p3">'
        + frame("Capa de enlace")
        + frame("La dirección MAC es el identificador físico grabado en la tarjeta de red por el fabricante.")
        + notes("El conmutador es el dispositivo que reenvía tramas dentro de una misma red local mediante direcciones MAC.")
        + "</draw:page></office:presentation>"
    )
    return _e2_odf_zip("application/vnd.oasis.opendocument.presentation", body)


def test_e2_prueba1_slides_pptx_and_odp_extraction_and_generation():
    """
    Prueba 1: Presentaciones .pptx (python-pptx: 3 diapositivas, títulos, viñetas, tabla y notas
    del orador) y .odp (ZIP con content.xml) -> 200 OK, conteos exactos, sin OCR, sin basura y
    con conceptos extraídos tanto de las diapositivas como de las notas.
    """
    from backend.services.study_generator_service import extract_study_text

    # --- .pptx ---
    pptx_bytes = _e2_build_pptx()
    pptx_text = extract_study_text(pptx_bytes, "biologia.pptx")
    for expected in (
        "Fotosíntesis",  # título
        "La clorofila es el pigmento verde",  # viñeta
        "El estoma es la estructura",  # notas diapositiva 1
        "Cloroplasto",  # tabla
        "Mitocondria",  # tabla
        "El ciclo de Calvin",  # notas diapositiva 3
    ):
        assert expected in pptx_text, f"Falta {expected!r} en el texto extraído del .pptx"
    for bad in _E2_GARBAGE:
        assert bad not in pptx_text

    resp = _e2_post_document("biologia.pptx", pptx_bytes, mc=3, tf=2, op=1)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    _e2_assert_clean_generation(data, 3, 2, 1)
    all_text = " ".join(_e2_question_text(q) for q in data["questions"]).lower()
    assert any(k in all_text for k in ("fotosíntesis", "clorofila", "mitocondria", "atp")), all_text

    # Las notas del orador deben aportar conceptos evaluables
    resp_notes = _e2_post_document("biologia.pptx", pptx_bytes, mc=6, tf=0, op=0)
    assert resp_notes.status_code == 200, resp_notes.text
    notes_text = " ".join(_e2_question_text(q) for q in resp_notes.json()["questions"]).lower()
    assert "estoma" in notes_text or "calvin" in notes_text, notes_text

    # --- .odp ---
    odp_bytes = _e2_build_odp()
    odp_text = extract_study_text(odp_bytes, "redes.odp")
    for expected in (
        "Redes de computadoras",
        "El protocolo TCP es un protocolo orientado a conexión",
        "El protocolo UDP",
        "El enrutador es el dispositivo",  # notas
        "La dirección MAC",
        "El conmutador es el dispositivo",  # notas
    ):
        assert expected in odp_text, f"Falta {expected!r} en el texto extraído del .odp"
    for bad in _E2_GARBAGE:
        assert bad not in odp_text

    resp_odp = _e2_post_document("redes.odp", odp_bytes, mc=3, tf=2, op=1)
    assert resp_odp.status_code == 200, resp_odp.text
    data_odp = resp_odp.json()
    _e2_assert_clean_generation(data_odp, 3, 2, 1)
    odp_q_text = " ".join(_e2_question_text(q) for q in data_odp["questions"]).lower()
    assert any(k in odp_q_text for k in ("tcp", "udp", "enrutador", "dirección ip", "dns", "mac")), odp_q_text


def test_e2_prueba2_odt_rtf_html_extraction_and_generation():
    """Prueba 2: Extracción y generación vía /api/generate-from-document para .odt, .rtf y .html."""
    from backend.services.study_generator_service import extract_study_text

    odt_bytes = _e2_odf_zip(
        "application/vnd.oasis.opendocument.text",
        "<office:text>"
        '<text:h text:outline-level="1">Sistemas operativos</text:h>'
        "<text:p>El sistema operativo es el software que administra los recursos de hardware y ofrece servicios a los programas.</text:p>"
        "<text:p>El planificador de procesos es el componente que decide qué proceso ocupa la CPU en cada momento.</text:p>"
        "<text:p>La memoria virtual es una técnica que usa el disco para ampliar la memoria principal disponible.</text:p>"
        "<text:p>El interbloqueo es una situación en la que dos procesos esperan indefinidamente un recurso retenido por el otro.</text:p>"
        "</office:text>",
    )
    rtf_bytes = (
        r"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}\f0\fs24 "
        r"El \'e1tomo es la unidad m\'e1s peque\'f1a de un elemento qu\'edmico que conserva sus propiedades.\par "
        r"La mol\'e9cula es un conjunto de \'e1tomos unidos mediante enlaces qu\'edmicos estables.\par "
        r"El enlace covalente es la uni\'f3n en la que dos \'e1tomos comparten pares de electrones.\par "
        r"La electronegatividad es la tendencia de un \'e1tomo a atraer electrones en un enlace.\par }"
    ).encode("ascii")
    html_bytes = (
        "<!DOCTYPE html><html><head><title>Historia</title><style>.x{color:red}</style>"
        "<script>var secreto = 'no debe aparecer';</script></head><body>"
        "<h1>Revolución Industrial</h1>"
        "<p>La Revolución Industrial es el proceso de transformación económica que comenzó en Gran Bretaña en el siglo XVIII.</p>"
        "<ul><li>La máquina de vapor es el invento que permitió mecanizar la producción textil y el transporte.</li>"
        "<li>El ferrocarril es el medio de transporte que conectó los centros industriales con los puertos.</li></ul>"
        "<p>La urbanización es el desplazamiento masivo de población del campo hacia las ciudades industriales.</p>"
        "<p>El proletariado es la clase social formada por los obreros asalariados de las fábricas.</p>"
        "</body></html>"
    ).encode("utf-8")

    cases = [
        ("so.odt", odt_bytes, ["Sistemas operativos", "El planificador de procesos", "El interbloqueo"],
         ["interbloqueo", "planificador", "memoria virtual", "sistema operativo"]),
        ("quimica.rtf", rtf_bytes, ["El átomo es la unidad más pequeña", "La molécula", "electronegatividad"],
         ["átomo", "molécula", "enlace covalente", "electronegatividad"]),
        ("historia.html", html_bytes, ["Revolución Industrial", "La máquina de vapor", "El proletariado"],
         ["máquina de vapor", "ferrocarril", "urbanización", "proletariado", "revolución"]),
    ]
    for name, raw, must_contain, concepts in cases:
        text = extract_study_text(raw, name)
        for expected in must_contain:
            assert expected in text, f"{name}: falta {expected!r} en {text!r}"
        for bad in _E2_GARBAGE + ("\\rtf", "\\par", "<p>", "secreto", "color:red"):
            assert bad not in text, f"{name}: se filtró {bad!r} en el texto extraído"

        resp = _e2_post_document(name, raw, mc=3, tf=2, op=1)
        assert resp.status_code == 200, f"{name}: {resp.text}"
        data = resp.json()
        _e2_assert_clean_generation(data, 3, 2, 1)
        q_text = " ".join(_e2_question_text(q) for q in data["questions"]).lower()
        assert any(c in q_text for c in concepts), f"{name}: no se evaluaron conceptos del documento: {q_text}"


def test_e2_unpunctuated_heading_is_not_merged_into_first_concept():
    """
    Regresión (detectada en Etapa 2): un título sin punto final seguido de una definición
    («Química general» + «El átomo es ...») no debe fusionarse en el concepto evaluado
    («Química general El átomo»). Aplica a .txt y a .rtf (encabezado en negritas).
    """
    from backend.services.study_generator_service import generate_questions_from_study_material

    body = (
        "Química general\n"
        "El átomo es la unidad más pequeña de un elemento químico que conserva sus propiedades.\n"
        "La molécula es un conjunto de átomos unidos mediante enlaces químicos estables.\n"
        "El enlace covalente es la unión en la que dos átomos comparten pares de electrones.\n"
    )
    parsed = generate_questions_from_study_material(body, "quimica.txt", mc_count=3, tf_count=0, open_count=0)
    for q in parsed.questions:
        assert "general El átomo" not in q.stem, f"El título se fusionó con el concepto: {q.stem}"

    rtf = (
        r"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}\f0\fs24 {\b Qu\'edmica general}\par "
        r"El \'e1tomo es la unidad m\'e1s peque\'f1a de un elemento qu\'edmico que conserva sus propiedades.\par "
        r"La mol\'e9cula es un conjunto de \'e1tomos unidos mediante enlaces qu\'edmicos estables.\par "
        r"El enlace covalente es la uni\'f3n en la que dos \'e1tomos comparten pares de electrones.\par }"
    ).encode("ascii")
    resp = _e2_post_document("quimica.rtf", rtf, mc=3, tf=2, op=0)
    assert resp.status_code == 200, resp.text
    for q in resp.json()["questions"]:
        assert "general El átomo" not in _e2_question_text(q), f"El título se fusionó con el concepto: {q['stem']}"


def test_e2_prueba3_scanned_image_only_pdf_requests_ocr_without_400():
    """
    Prueba 3: PDF válido de 3 páginas solo con imágenes/rectángulos (sin capa de texto) ->
    200 OK, needs_ocr True, page_count 3, ocr_reason no vacío y questions == [].
    """
    import fitz  # PyMuPDF

    doc = fitz.open()
    for i in range(3):
        page = doc.new_page()
        page.draw_rect(fitz.Rect(50, 50, 300, 300), color=(0, 0, 0), fill=(0.6, 0.6, 0.6))
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 40), False)
        pix.clear_with(180 + i * 20)
        page.insert_image(fitz.Rect(320, 320, 500, 450), pixmap=pix)
    pdf_bytes = doc.tobytes()
    doc.close()

    resp = _e2_post_document("escaneado.pdf", pdf_bytes, mc=3, tf=2, op=1)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["needs_ocr"] is True
    assert data["page_count"] == 3
    assert isinstance(data["ocr_reason"], str) and data["ocr_reason"].strip()
    assert data["questions"] == []
    assert data["total_questions"] == 0
    assert data["type_counts"] == {"multiple_choice": 0, "true_false": 0, "open_question": 0}


def test_e2_prueba4_caesar_shifted_font_pdf_triggers_ocr_without_garbage():
    """
    Prueba 4: PDF con fuente corrupta / desplazamiento tipo César ($PDGRU ...) -> ninguna
    pregunta con basura; needs_ocr=True con page_count >= 1 (o un rechazo limpio 400).
    """
    import zlib

    import fitz  # PyMuPDF

    caesar_lines = [
        "$PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO GH OD XQLGDG",
        "/D PHPRULD FDFKH HV XQD PHPRULD UDSLGD VLWXDGD HQWUH HO SURFHVDGRU",
        "(O SURFHVDGRU HMHFXWD LQVWUXFFLRQHV PHGLDQWH XQ FLFOR FRQWLQXR",
        ',. & + . " / % $ # @ ! *',
    ]
    doc = fitz.open()
    for _ in range(2):
        page = doc.new_page()
        y = 72
        for line in caesar_lines * 4:
            page.insert_text((50, y), line, fontsize=10)
            y += 16
    real_text_layer_pdf = doc.tobytes()
    doc.close()

    raw_stream = zlib.compress(
        b'BT /F1 12 Tf 0 Td ($PDGRU ORUHV LULGLDQD 0DSD FRQFHSWXDO) Tj 0 -14 Td (,. & + . " / % $) Tj ET'
    )
    handmade_pdf = (
        b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(raw_stream)).encode("ascii")
        + b" /Filter /FlateDecode >>\nstream\n" + raw_stream + b"\nendstream\nendobj\n%%EOF"
    )

    for name, raw, expected_pages in (("cesar.pdf", real_text_layer_pdf, 2), ("manual.pdf", handmade_pdf, None)):
        resp = _e2_post_document(name, raw, mc=3, tf=2, op=1)
        assert resp.status_code in (200, 400), f"{name}: {resp.status_code} {resp.text}"
        if resp.status_code == 400:
            continue  # rechazo limpio
        data = resp.json()
        for q in data["questions"]:
            combined = _e2_question_text(q)
            for bad in _E2_GARBAGE + ("ORUHV", "FRQFHSWXDO", ",. & +"):
                assert bad not in combined, f"{name}: basura {bad!r} en {combined}"
        assert data["needs_ocr"] is True, f"{name}: debió solicitar OCR"
        assert data["questions"] == []
        assert data["ocr_reason"] and data["ocr_reason"].strip()
        if expected_pages is not None:
            assert data["page_count"] == expected_pages
            reason = data["ocr_reason"].lower()
            assert "fuente" in reason or "ilegible" in reason


_E2_MULTILINGUAL = {
    "es": (
        "La fotosíntesis es el proceso mediante el cual las plantas transforman la luz solar en energía química.\n"
        "La clorofila es el pigmento verde que absorbe la luz dentro de los cloroplastos.\n"
        "La mitocondria es el orgánulo donde se realiza la respiración celular de la célula.\n"
        "El ribosoma es la estructura celular que sintetiza las proteínas a partir del ARN mensajero.\n",
        {"fotosíntesis", "clorofila", "mitocondria", "ribosoma"},
    ),
    "en": (
        "Photosynthesis is the process by which plants convert sunlight into chemical energy.\n"
        "Chlorophyll is the green pigment that absorbs light inside the chloroplasts.\n"
        "The mitochondrion is the organelle where cellular respiration takes place in the cell.\n"
        "The ribosome is the cellular structure that synthesizes proteins from messenger RNA.\n",
        {"photosynthesis", "chlorophyll", "mitochondrion", "ribosome"},
    ),
    "fr": (
        "La photosynthèse est le processus par lequel les plantes transforment la lumière du soleil en énergie chimique.\n"
        "La chlorophylle est le pigment vert qui absorbe la lumière dans les chloroplastes.\n"
        "La mitochondrie est l'organite où se déroule la respiration cellulaire dans la cellule.\n"
        "Le ribosome est la structure cellulaire qui synthétise les protéines à partir de l'ARN messager.\n",
        {"photosynthèse", "chlorophylle", "mitochondrie", "ribosome"},
    ),
    "pt": (
        "A fotossíntese é o processo pelo qual as plantas transformam a luz solar em energia química.\n"
        "A clorofila é o pigmento verde que absorve a luz dentro dos cloroplastos.\n"
        "A mitocôndria é a organela onde ocorre a respiração celular da célula.\n"
        "O ribossomo é a estrutura celular que sintetiza as proteínas a partir do RNA mensageiro.\n",
        {"fotossíntese", "clorofila", "mitocôndria", "ribossomo"},
    ),
    "de": (
        "Die Photosynthese ist der Prozess, durch den Pflanzen Sonnenlicht in chemische Energie umwandeln.\n"
        "Das Chlorophyll ist der grüne Farbstoff, der das Licht in den Chloroplasten absorbiert.\n"
        "Die Mitochondrie ist das Organell, in dem die Zellatmung der Zelle stattfindet.\n"
        "Das Ribosom ist die Zellstruktur, die Proteine aus der Boten-RNA synthetisiert.\n",
        {"photosynthese", "chlorophyll", "mitochondrie", "ribosom"},
    ),
}


def test_e2_prueba5_multilingual_detection_terms_and_readable_questions():
    """
    Prueba 5: Español, Inglés, Francés, Portugués y Alemán -> detect_language correcto,
    extract_key_terms con términos reales (sin stopwords ni basura) y reactivos coherentes
    en el idioma del documento vía /api/generate-from-document.
    """
    from backend.services.study_generator_service import (
        _STOPWORDS,
        _strip_accents,
        detect_language,
        extract_key_terms,
    )

    for lang, (text, key_concepts) in _E2_MULTILINGUAL.items():
        assert detect_language(text) == lang, f"Idioma mal detectado para {lang}"
        terms = extract_key_terms(text, lang)
        assert terms, f"{lang}: extract_key_terms devolvió vacío"
        lowered = {t.lower() for t in terms}
        assert len(lowered & key_concepts) >= 3, f"{lang}: términos clave insuficientes {terms}"
        for t in terms:
            assert _strip_accents(t.lower()) not in _STOPWORDS, f"{lang}: stopword como término: {t!r}"
            for bad in _E2_GARBAGE:
                assert bad not in t

        resp = _e2_post_document(f"biologia_{lang}.txt", text.encode("utf-8"), mc=2, tf=2, op=1)
        assert resp.status_code == 200, f"{lang}: {resp.text}"
        data = resp.json()
        _e2_assert_clean_generation(data, 2, 2, 1)
        if data.get("detected_language"):
            assert data["detected_language"] == lang
        for t in data.get("detected_terms") or []:
            assert _strip_accents(t.lower()) not in _STOPWORDS
            for bad in _E2_GARBAGE:
                assert bad not in t

        q_text = " ".join(_e2_question_text(q) for q in data["questions"]).lower()
        assert sum(1 for c in key_concepts if c in q_text) >= 2, f"{lang}: reactivos poco coherentes: {q_text}"
        stems = " ".join(q["stem"] for q in data["questions"])
        assert detect_language(stems) in (lang, "auto"), f"{lang}: enunciados en otro idioma: {stems}"


def test_e2_endpoint_populates_detected_language_and_terms():
    """
    Contrato de ParseFileResponse: /api/generate-from-document debe poblar detected_language
    y detected_terms (campos declarados en schemas.py) al generar reactivos de un documento legible.
    """
    from backend.services.study_generator_service import _STOPWORDS, _strip_accents

    for lang in ("es", "en"):
        text, key_concepts = _E2_MULTILINGUAL[lang]
        resp = _e2_post_document(f"bio_{lang}.txt", text.encode("utf-8"), mc=2, tf=1, op=1)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["detected_language"] == lang, f"detected_language no poblado: {data['detected_language']!r}"
        assert data["detected_terms"], "detected_terms vacío en la respuesta del endpoint"
        assert {t.lower() for t in data["detected_terms"]} & key_concepts
        for t in data["detected_terms"]:
            assert _strip_accents(t.lower()) not in _STOPWORDS


def test_e2_prueba6_favicon_routes_and_frontend_ocr_modal_contract():
    """
    Prueba 6: /favicon.ico y /favicon.svg responden 200; frontend/index.html declara el ícono,
    el panel OCR dentro del modal de documento con su mensaje de error, rango de páginas y
    documento completo con aviso de minutos, cargadores perezosos de pdf.js/Tesseract.js y
    ya no contiene los elementos eliminados.
    """
    import re
    from pathlib import Path

    r_ico = client.get("/favicon.ico")
    assert r_ico.status_code == 200
    assert r_ico.headers["content-type"].startswith("image/")
    assert len(r_ico.content) > 0
    r_svg = client.get("/favicon.svg")
    assert r_svg.status_code == 200
    assert "svg" in r_svg.headers["content-type"]
    assert b"<svg" in r_svg.content[:4000]

    html = Path("frontend/index.html").read_text(encoding="utf-8")
    assert '<link rel="icon"' in html
    assert 'href="/favicon.svg"' in html or 'href="/favicon.ico"' in html

    modal_idx = html.find('id="studyDocModal"')
    ocr_idx = html.find('id="studyOcrPanel"')
    assert modal_idx != -1 and ocr_idx != -1
    assert ocr_idx > modal_idx, "#studyOcrPanel debe vivir dentro de #studyDocModal"
    err_idx = html.find('v-if="studyError"', modal_idx)
    assert modal_idx < err_idx < ocr_idx, "El mensaje studyError debe mostrarse dentro de #studyDocModal"
    assert "{{ studyError }}" in html[modal_idx:ocr_idx]

    ocr_panel = html[ocr_idx: ocr_idx + 12000]
    assert 'value="range"' in ocr_panel
    assert 'v-model.number="ocrForm.from"' in ocr_panel
    assert 'v-model.number="ocrForm.to"' in ocr_panel
    assert 'value="all"' in ocr_panel
    assert "documento completo" in ocr_panel.lower()
    assert "ocrEstimateLabel" in ocr_panel
    assert re.search(r"aprox\. \$\{minMin\} a \$\{maxMin\} minutos", html), "Falta el aviso de tiempo en minutos"

    assert re.search(r"(?:const|function)\s+loadPdfJs\b", html), "Falta el cargador perezoso loadPdfJs"
    assert re.search(r"(?:const|function)\s+loadTesseractJs\b", html), "Falta el cargador perezoso loadTesseractJs"

    for removed in (
        'id="livePreviewStep2"',
        'id="railSampleSelect"',
        "btnHowToUse",
        "¿Cómo se usa?",
        "Varios exámenes distintos en segundos, sin errores al calificar",
    ):
        assert removed not in html, f"Elemento eliminado reaparece: {removed!r}"
    assert not re.search(r"<button[^>]*>\s*\?\s*</button>", html), "Persisten botones '?' de ayuda"
