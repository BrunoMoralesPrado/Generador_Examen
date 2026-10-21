"""
Servicio de Generación de PDF en Memoria RAM (io.BytesIO).
Soporta renderizado HTML5/CSS3 con WeasyPrint + Jinja2 (Docker / Linux)
y motor nativo ReportLab de alta fidelidad (Windows local sin librerías GTK3).
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import List
from xml.sax.saxutils import escape as xml_escape

from jinja2 import Environment, FileSystemLoader, select_autoescape
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.models.schemas import ExamConfig, QuestionType
from backend.services.buap_assets import (
    BUAP_CELESTE_HEX,
    BUAP_NAVY_HEX,
    decode_base64_image,
    get_buap_shield_data_uri,
    get_buap_shield_png_bytes,
)
from backend.services.randomizer import ExamCase

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

# Detectar disponibilidad de WeasyPrint (requiere GTK3/Pango en el SO anfitrión)
try:
    from weasyprint import HTML as WeasyHTML  # type: ignore

    WEASYPRINT_AVAILABLE = True
except Exception:
    WeasyHTML = None
    WEASYPRINT_AVAILABLE = False


def _render_exam_reportlab(case: ExamCase, config: ExamConfig) -> bytes:
    """
    Renderizador nativo en Python puro con ReportLab que replica las 3 plantillas
    (Oficial BUAP #003B5C/#009CDE, Personalizada con Logo Base64 y Minimalista)
    en memoria RAM sin depender de binarios GTK3 externos en Windows.
    """
    buf = io.BytesIO()
    header = config.header_data
    navy = colors.HexColor(BUAP_NAVY_HEX)
    celeste = colors.HexColor(BUAP_CELESTE_HEX)
    slate_dark = colors.HexColor("#0F172A")
    slate_muted = colors.HexColor("#475569")
    slate_border = colors.HexColor("#CBD5E1")
    bg_light = colors.HexColor("#F8FAFC")

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(slate_muted)
        left_text = f"{header.subject} - {header.period}"
        right_text = f"{case.case_code} ({case.version_label}) | Pág. {doc.page}"
        canvas.drawString(1.6 * cm, 1.1 * cm, left_text)
        canvas.drawRightString(letter[0] - 1.6 * cm, 1.1 * cm, right_text)
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.4 * cm,
        bottomMargin=1.8 * cm,
        title=f"{header.subject} - {case.case_code}",
    )

    styles = getSampleStyleSheet()
    style_normal = ParagraphStyle(
        "ExamNormal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=13.5,
        textColor=slate_dark,
    )
    style_stem = ParagraphStyle(
        "ExamStem",
        parent=style_normal,
        fontName="Helvetica-Bold",
        fontSize=10.2,
        leading=14,
        spaceAfter=4,
    )
    style_option = ParagraphStyle(
        "ExamOption",
        parent=style_normal,
        leftIndent=16,
        fontSize=9.8,
        leading=13,
        spaceAfter=2,
    )
    style_small = ParagraphStyle(
        "ExamSmall",
        parent=style_normal,
        fontSize=9,
        leading=12,
    )

    story = []
    usable_width = letter[0] - 3.2 * cm

    # --- ENCABEZADO SEGÚN MODO DE PLANTILLA ---
    if config.template_mode == "buap":
        shield_img = RLImage(io.BytesIO(get_buap_shield_png_bytes()), width=1.45 * cm, height=1.45 * cm)
        title_html = (
            "<font color='#FFFFFF' size='11'><b>BENEMÉRITA UNIVERSIDAD AUTÓNOMA DE PUEBLA</b></font><br/>"
            f"<font color='#E0F2FE' size='9'>{xml_escape(header.faculty)}</font><br/>"
            f"<font color='#FFFFFF' size='10'><b>{xml_escape(header.subject)} — {xml_escape(header.exam_title)}</b></font>"
        )
        folio_html = (
            f"<para align='center'><font color='#FFFFFF' size='10'><b>{xml_escape(case.case_code)}</b></font><br/>"
            f"<font color='#E0F2FE' size='8.5'>{xml_escape(case.version_label)}</font></para>"
        )
        top_table = Table(
            [[shield_img, Paragraph(title_html, style_normal), Paragraph(folio_html, style_normal)]],
            colWidths=[1.7 * cm, usable_width - 5.1 * cm, 3.4 * cm],
        )
        top_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), navy),
                    ("BACKGROUND", (2, 0), (2, 0), celeste),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (0, 0), "CENTER"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(top_table)

        # Cintillo celeste BUAP
        celeste_bar = Table([[""]], colWidths=[usable_width], rowHeights=[4])
        celeste_bar.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), celeste),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        story.append(celeste_bar)

        meta_row = [
            Paragraph(f"<b>Docente:</b> {xml_escape(header.professor)}", style_small),
            Paragraph(f"<b>Periodo:</b> {xml_escape(header.period)}", style_small),
            Paragraph(f"<b>Valor:</b> {xml_escape(header.total_score)}", style_small),
        ]
        meta_table = Table([meta_row], colWidths=[usable_width * 0.46, usable_width * 0.30, usable_width * 0.24])
        meta_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), bg_light),
                    ("GRID", (0, 0), (-1, -1), 0.6, slate_border),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(meta_table)
        story.append(Spacer(1, 6))

        student_table = Table(
            [
                [
                    Paragraph(
                        "<b>Nombre del Alumno(a):</b> ________________________________________  "
                        "<b>Matrícula:</b> __________________  <b>Calif.:</b> ________",
                        style_small,
                    )
                ]
            ],
            colWidths=[usable_width],
        )
        student_table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, navy),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(student_table)

        if header.instructions:
            story.append(Spacer(1, 5))
            inst_table = Table(
                [[Paragraph(f"<b>Instrucciones Generales:</b> {xml_escape(header.instructions)}", style_small)]],
                colWidths=[usable_width],
            )
            inst_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                        ("LINEBEFORE", (0, 0), (0, -1), 3, celeste),
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(inst_table)

    elif config.template_mode == "custom":
        logo_flowable = ""
        if header.logo_base64:
            try:
                img_bytes = decode_base64_image(header.logo_base64)
                logo_flowable = RLImage(io.BytesIO(img_bytes), width=1.4 * cm, height=1.4 * cm)
            except Exception:
                logo_flowable = ""

        center_html = (
            f"<font size='11'><b>{xml_escape(header.institution)}</b></font><br/>"
            f"<font size='9' color='#334155'>{xml_escape(header.department or header.faculty)}</font><br/>"
            f"<font size='10'><b>{xml_escape(header.subject)} ({xml_escape(header.exam_title)})</b></font>"
        )
        right_html = (
            f"<para align='right'><b>{xml_escape(case.case_code)}</b><br/>"
            f"{xml_escape(case.version_label)}<br/>"
            f"<font size='8.5' color='#475569'>{xml_escape(header.period)}</font></para>"
        )
        if logo_flowable:
            cust_table = Table(
                [[logo_flowable, Paragraph(center_html, style_normal), Paragraph(right_html, style_small)]],
                colWidths=[1.8 * cm, usable_width - 5.2 * cm, 3.4 * cm],
            )
        else:
            cust_table = Table(
                [[Paragraph(center_html, style_normal), Paragraph(right_html, style_small)]],
                colWidths=[usable_width - 3.4 * cm, 3.4 * cm],
            )
        cust_table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#334155")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("PADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(cust_table)
        story.append(Spacer(1, 5))
        story.append(
            Paragraph(
                f"<b>Docente:</b> {xml_escape(header.professor)} &nbsp;|&nbsp; "
                f"<b>Puntaje:</b> {xml_escape(header.total_score)}<br/>"
                "<b>Alumno(a):</b> ________________________________________________  "
                "<b>ID / Matrícula:</b> ____________________",
                style_small,
            )
        )
        if header.instructions:
            story.append(Spacer(1, 4))
            story.append(Paragraph(f"<i>Instrucciones: {xml_escape(header.instructions)}</i>", style_small))

    else:
        # Modo Minimalista ("none")
        min_header = Table(
            [
                [
                    Paragraph(
                        f"<b>{xml_escape(header.subject)} — {xml_escape(header.exam_title)}</b> ({xml_escape(header.period)})",
                        style_normal,
                    ),
                    Paragraph(
                        f"<para align='right'><b>{xml_escape(case.case_code)} / {xml_escape(case.version_label)}</b></para>",
                        style_normal,
                    ),
                ]
            ],
            colWidths=[usable_width - 4.2 * cm, 4.2 * cm],
        )
        min_header.setStyle(TableStyle([("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(min_header)
        story.append(
            Paragraph(
                "Nombre: ______________________________________________  Matrícula: __________________  Fecha: ___________",
                style_small,
            )
        )
        if header.instructions:
            story.append(Spacer(1, 2))
            story.append(Paragraph(f"<i>Instrucciones: {xml_escape(header.instructions)}</i>", style_small))
        story.append(Spacer(1, 4))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.black))

    story.append(Spacer(1, 10))

    # --- LISTADO DE REACTIVOS ---
    for q in case.questions:
        q_flow = []
        stem_markup = (
            f"{q.number}. {xml_escape(q.stem)} "
            f"<font size='8' color='#64748B'>[{xml_escape(q.topic)}]</font>"
        )
        q_flow.append(Paragraph(stem_markup, style_stem))

        if q.type == QuestionType.MULTIPLE_CHOICE:
            for opt in q.options:
                opt_markup = f"<b>{opt.letter.lower()})</b> {xml_escape(opt.text)}"
                q_flow.append(Paragraph(opt_markup, style_option))
        elif q.type == QuestionType.TRUE_FALSE:
            q_flow.append(
                Paragraph(
                    "( &nbsp;&nbsp;&nbsp; ) <b>Verdadero</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "
                    "( &nbsp;&nbsp;&nbsp; ) <b>Falso</b>",
                    style_option,
                )
            )
        else:
            for _ in range(q.open_lines):
                q_flow.append(Spacer(1, 12))
                q_flow.append(
                    HRFlowable(
                        width="96%",
                        thickness=0.6,
                        color=colors.HexColor("#94A3B8"),
                        dash=(2, 2),
                    )
                )

        q_flow.append(Spacer(1, 8))
        story.append(KeepTogether(q_flow))

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buf.getvalue()


def _render_master_key_reportlab(cases: List[ExamCase], config: ExamConfig) -> bytes:
    """Genera 00_Clave_Maestra_Respuestas.pdf con ReportLab en memoria RAM."""
    buf = io.BytesIO()
    header = config.header_data
    navy = colors.HexColor(BUAP_NAVY_HEX)
    celeste = colors.HexColor(BUAP_CELESTE_HEX)

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.4 * cm,
        bottomMargin=1.5 * cm,
        title=f"Hoja Maestra de Respuestas - {header.subject}",
    )

    styles = getSampleStyleSheet()
    style_cell = ParagraphStyle(
        "KeyCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
    )
    style_banner = ParagraphStyle(
        "KeyBanner",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=colors.white,
    )

    usable_width = letter[0] - 3.0 * cm
    story = []

    banner_html = (
        "<b>HOJA MAESTRA DE RESPUESTAS (EXCLUSIVO DOCENTE)</b><br/>"
        f"<font size='9' color='#E0F2FE'>{xml_escape(header.faculty)} | {xml_escape(header.subject)} | "
        f"Docente: {xml_escape(header.professor)} | Periodo: {xml_escape(header.period)}</font>"
    )
    banner_table = Table([[Paragraph(banner_html, style_banner)]], colWidths=[usable_width])
    banner_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("LINEBELOW", (0, 0), (-1, -1), 3, celeste),
                ("PADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(banner_table)
    story.append(Spacer(1, 10))

    for case in cases:
        case_block = []
        hdr_para = Paragraph(
            f"<font color='#003B5C'><b>{xml_escape(case.case_code)} ({xml_escape(case.version_label)}) "
            f"— Total de reactivos: {len(case.questions)}</b></font>",
            style_cell,
        )
        rows = [
            [
                Paragraph("<b>#</b>", style_cell),
                Paragraph("<b>Tema</b>", style_cell),
                Paragraph("<b>Modalidad</b>", style_cell),
                Paragraph("<b>Clave</b>", style_cell),
                Paragraph("<b>Respuesta Correcta / Criterio de Evaluación</b>", style_cell),
            ]
        ]
        for q in case.questions:
            mod_label = (
                "Opción Múltiple"
                if q.type == QuestionType.MULTIPLE_CHOICE
                else ("V / F" if q.type == QuestionType.TRUE_FALSE else "Abierta")
            )
            rows.append(
                [
                    Paragraph(f"<b>{q.number}</b>", style_cell),
                    Paragraph(xml_escape(q.topic), style_cell),
                    Paragraph(mod_label, style_cell),
                    Paragraph(f"<b>{xml_escape(q.correct_key)}</b>", style_cell),
                    Paragraph(xml_escape(q.correct_text), style_cell),
                ]
            )

        tbl = Table(
            rows,
            colWidths=[1.0 * cm, 3.6 * cm, 2.5 * cm, 1.8 * cm, usable_width - 8.9 * cm],
            repeatRows=1,
        )
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        case_block.append(hdr_para)
        case_block.append(Spacer(1, 3))
        case_block.append(tbl)
        case_block.append(Spacer(1, 10))
        story.append(KeepTogether(case_block))

    doc.build(story)
    return buf.getvalue()


def render_exam_pdf_bytes(case: ExamCase, config: ExamConfig) -> bytes:
    """
    Renderiza un caso de examen a PDF en memoria RAM (bytes).
    Usa WeasyPrint + Jinja2 cuando las librerías del sistema están presentes,
    o ReportLab nativo como respaldo automático multiplataforma.
    """
    if WEASYPRINT_AVAILABLE and WeasyHTML is not None:
        try:
            template = _jinja_env.get_template("exam_template.html")
            html_str = template.render(
                case=case,
                config=config,
                header=config.header_data,
                buap_logo_uri=get_buap_shield_data_uri(),
            )
            return WeasyHTML(string=html_str).write_pdf()
        except Exception:
            pass
    return _render_exam_reportlab(case, config)


def render_master_key_pdf_bytes(cases: List[ExamCase], config: ExamConfig) -> bytes:
    """
    Renderiza la Hoja Maestra de Respuestas (00_Clave_Maestra_Respuestas.pdf) en memoria RAM.
    """
    if WEASYPRINT_AVAILABLE and WeasyHTML is not None:
        try:
            template = _jinja_env.get_template("master_key_template.html")
            html_str = template.render(
                cases=cases,
                config=config,
                header=config.header_data,
            )
            return WeasyHTML(string=html_str).write_pdf()
        except Exception:
            pass
    return _render_master_key_reportlab(cases, config)

