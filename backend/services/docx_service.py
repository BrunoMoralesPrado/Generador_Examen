"""
Servicio de Generación Programática de Archivos Word (.docx) en Memoria RAM (io.BytesIO).
Construye encabezados institucionales BUAP, Personalizados y Minimalistas,
reactivos tipografiados y renglones punteados para preguntas abiertas.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
from typing import List

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

from backend.models.schemas import ExamConfig, QuestionType
from backend.services.buap_assets import (
    BUAP_CELESTE_RGB,
    BUAP_NAVY_RGB,
    decode_base64_image,
    get_buap_shield_png_bytes,
)
from backend.services.randomizer import ExamCase


def _set_cell_background(cell, hex_color: str) -> None:
    """Aplica color de fondo hexadecimal (ej. '003B5C') a una celda de tabla en python-docx."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.lstrip("#"))
    tc_pr.append(shd)


def render_exam_docx_bytes(case: ExamCase, config: ExamConfig) -> bytes:
    """
    Construye un documento Word (.docx) editable en memoria RAM (bytes)
    para el caso de examen especificado.
    """
    doc = Document()
    header = config.header_data

    # Configurar márgenes de página tamaño Carta
    for section in doc.sections:
        section.page_width = Cm(21.59)
        section.page_height = Cm(27.94)
        section.top_margin = Cm(1.6)
        section.bottom_margin = Cm(1.6)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)

    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Arial"
    style_normal.font.size = Pt(10.5)

    # --- ENCABEZADO SEGÚN PLANTILLA ---
    if config.template_mode == "buap":
        tbl = doc.add_table(rows=2, cols=3)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        # Fila 0: Escudo + Datos BUAP + Folio
        c_logo, c_title, c_folio = tbl.rows[0].cells
        c_logo.width = Cm(2.2)
        c_title.width = Cm(12.3)
        c_folio.width = Cm(3.5)

        _set_cell_background(c_logo, "003B5C")
        _set_cell_background(c_title, "003B5C")
        _set_cell_background(c_folio, "009CDE")

        p_logo = c_logo.paragraphs[0]
        p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run_logo = p_logo.add_run()
        run_logo.add_picture(io.BytesIO(get_buap_shield_png_bytes()), width=Cm(1.45))

        p_title = c_title.paragraphs[0]
        r_inst = p_title.add_run("BENEMÉRITA UNIVERSIDAD AUTÓNOMA DE PUEBLA\n")
        r_inst.bold = True
        r_inst.font.size = Pt(11)
        r_inst.font.color.rgb = RGBColor(255, 255, 255)

        r_fac = p_title.add_run(f"{header.faculty}\n")
        r_fac.font.size = Pt(9.5)
        r_fac.font.color.rgb = RGBColor(224, 242, 254)

        r_sub = p_title.add_run(f"{header.subject} — {header.exam_title}")
        r_sub.bold = True
        r_sub.font.size = Pt(10)
        r_sub.font.color.rgb = RGBColor(255, 255, 255)

        p_folio = c_folio.paragraphs[0]
        p_folio.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_fc = p_folio.add_run(f"{case.case_code}\n")
        r_fc.bold = True
        r_fc.font.size = Pt(10.5)
        r_fc.font.color.rgb = RGBColor(255, 255, 255)
        r_fv = p_folio.add_run(case.version_label)
        r_fv.font.size = Pt(9)
        r_fv.font.color.rgb = RGBColor(255, 255, 255)

        # Fila 1: Metadatos del docente, fecha y puntaje
        m0, m1, m2 = tbl.rows[1].cells
        _set_cell_background(m0, "F8FAFC")
        _set_cell_background(m1, "F8FAFC")
        _set_cell_background(m2, "F8FAFC")

        m0.paragraphs[0].add_run(f"Docente: {header.professor}").font.size = Pt(9)
        m1.paragraphs[0].add_run(f"Periodo: {header.period}").font.size = Pt(9)
        m2.paragraphs[0].add_run(f"Valor: {header.total_score}").font.size = Pt(9)

        for row in tbl.rows:
            for cell in row.cells:
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

        p_student = doc.add_paragraph()
        p_student.paragraph_format.space_before = Pt(6)
        p_student.paragraph_format.space_after = Pt(4)
        r_st = p_student.add_run(
            "Nombre del Alumno(a): __________________________________________   "
            "Matrícula: __________________   Calif.: ________"
        )
        r_st.bold = True
        r_st.font.size = Pt(9.5)

        if header.instructions:
            p_inst = doc.add_paragraph()
            p_inst.paragraph_format.space_after = Pt(8)
            r_il = p_inst.add_run("Instrucciones Generales: ")
            r_il.bold = True
            r_il.font.size = Pt(9)
            r_il.font.color.rgb = RGBColor(*BUAP_NAVY_RGB)
            r_it = p_inst.add_run(header.instructions)
            r_it.font.size = Pt(9)

    elif config.template_mode == "custom":
        tbl = doc.add_table(rows=1, cols=3 if header.logo_base64 else 2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        cells = tbl.rows[0].cells
        idx_offset = 0
        if header.logo_base64:
            try:
                img_bytes = decode_base64_image(header.logo_base64)
                p_lg = cells[0].paragraphs[0]
                p_lg.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_lg.add_run().add_picture(io.BytesIO(img_bytes), width=Cm(1.5))
                idx_offset = 1
            except Exception:
                idx_offset = 1

        p_info = cells[idx_offset].paragraphs[0]
        r1 = p_info.add_run(f"{header.institution}\n")
        r1.bold = True
        r1.font.size = Pt(11)
        p_info.add_run(f"{header.department or header.faculty}\n").font.size = Pt(9.5)
        r2 = p_info.add_run(f"{header.subject} ({header.exam_title})")
        r2.bold = True

        p_right = cells[-1].paragraphs[0]
        p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r_case = p_right.add_run(f"{case.case_code} - {case.version_label}\n")
        r_case.bold = True
        p_right.add_run(f"{header.period}\nValor: {header.total_score}").font.size = Pt(9)

        p_meta = doc.add_paragraph()
        p_meta.paragraph_format.space_before = Pt(6)
        p_meta.add_run(
            f"Docente: {header.professor}\n"
            "Alumno(a): _____________________________________________   Matrícula: ____________________"
        ).font.size = Pt(9.5)
        if header.instructions:
            p_inst = doc.add_paragraph()
            r_it = p_inst.add_run(f"Instrucciones: {header.instructions}")
            r_it.italic = True
            r_it.font.size = Pt(9)

    else:
        # Modo Minimalista ("none")
        p_top = doc.add_paragraph()
        r_title = p_top.add_run(
            f"{header.subject} — {header.exam_title} ({header.period})   |   {case.case_code} ({case.version_label})"
        )
        r_title.bold = True
        r_title.font.size = Pt(11)

        p_st = doc.add_paragraph(
            "Nombre: ____________________________________________  Matrícula: _________________  Fecha: ____________"
        )
        p_st.runs[0].font.size = Pt(9.5)
        if header.instructions:
            p_in = doc.add_paragraph(f"Instrucciones: {header.instructions}")
            p_in.runs[0].italic = True
            p_in.runs[0].font.size = Pt(8.5)

    # --- REACTIVOS DEL EXAMEN ---
    for q in case.questions:
        p_q = doc.add_paragraph()
        p_q.paragraph_format.space_before = Pt(7)
        p_q.paragraph_format.space_after = Pt(2)
        p_q.paragraph_format.keep_with_next = True

        r_num = p_q.add_run(f"{q.number}. {q.stem} ")
        r_num.bold = True
        r_num.font.size = Pt(10.5)

        r_top = p_q.add_run(f"[{q.topic}]")
        r_top.font.size = Pt(8.5)
        r_top.font.color.rgb = RGBColor(100, 116, 139)

        if q.type == QuestionType.MULTIPLE_CHOICE:
            for opt in q.options:
                p_opt = doc.add_paragraph()
                p_opt.paragraph_format.left_indent = Cm(0.6)
                p_opt.paragraph_format.space_before = Pt(1)
                p_opt.paragraph_format.space_after = Pt(1)
                r_let = p_opt.add_run(f"{opt.letter.lower()}) ")
                r_let.bold = True
                p_opt.add_run(opt.text)

        elif q.type == QuestionType.TRUE_FALSE:
            p_tf = doc.add_paragraph()
            p_tf.paragraph_format.left_indent = Cm(0.6)
            p_tf.paragraph_format.space_before = Pt(2)
            p_tf.paragraph_format.space_after = Pt(2)
            p_tf.add_run("(     ) Verdadero          (     ) Falso")

        else:
            # Pregunta Abierta: Renglones punteados editables
            for _ in range(q.open_lines):
                p_line = doc.add_paragraph()
                p_line.paragraph_format.left_indent = Cm(0.6)
                p_line.paragraph_format.space_before = Pt(4)
                p_line.paragraph_format.space_after = Pt(2)
                r_dots = p_line.add_run("." * 108)
                r_dots.font.color.rgb = RGBColor(148, 163, 184)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

