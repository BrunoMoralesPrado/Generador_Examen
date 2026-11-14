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
from backend.services.pdf_service import (
    format_math_for_document,
    load_image_bytes,
    split_stem_and_items,
    stem_parts,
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


def _set_cell_left_border(cell, hex_color: str, sz: str = "24") -> None:
    """Agrega un borde izquierdo de color (estilo nota de apoyo) a una celda de Word."""
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), sz)
    left.set(qn("w:space"), "0")
    left.set(qn("w:color"), hex_color.lstrip("#"))
    borders.append(left)
    tc_pr.append(borders)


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
        main_lines, sub_items = stem_parts(q)
        p_q = doc.add_paragraph()
        p_q.paragraph_format.space_before = Pt(7)
        p_q.paragraph_format.space_after = Pt(2)
        p_q.paragraph_format.keep_with_next = True

        stem_txt = "\n".join(main_lines) if main_lines else format_math_for_document(q.stem)
        r_num = p_q.add_run(f"{q.number}. {stem_txt} ")
        r_num.bold = True
        r_num.font.size = Pt(10.5)

        r_top = p_q.add_run(f"[{q.topic}]")
        r_top.font.size = Pt(8.5)
        r_top.font.color.rgb = RGBColor(100, 116, 139)

        # Ecuación matemática destacada y centrada
        equation = getattr(q, "equation_latex", None)
        if equation and str(equation).strip():
            eq_tbl = doc.add_table(rows=1, cols=1)
            eq_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            eq_cell = eq_tbl.rows[0].cells[0]
            eq_cell.width = Cm(14.0)
            _set_cell_background(eq_cell, "F8FAFC")
            p_eq = eq_cell.paragraphs[0]
            p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_eq.paragraph_format.space_before = Pt(3)
            p_eq.paragraph_format.space_after = Pt(3)
            r_eq = p_eq.add_run(format_math_for_document(str(equation).strip()))
            r_eq.font.size = Pt(11.5)
            r_eq.font.color.rgb = RGBColor(15, 23, 42)

        # Imagen o diagrama (Base64 en memoria)
        img_data = load_image_bytes(getattr(q, "image_base64", None) or "")
        if img_data:
            raw_bytes, px_w, px_h = img_data
            try:
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_before = Pt(3)
                p_img.paragraph_format.space_after = Pt(3)
                p_img.paragraph_format.keep_with_next = True
                max_w_in, max_h_in = 3.8, 2.2
                if px_w > 0 and px_h > 0 and (px_h / px_w) * max_w_in > max_h_in:
                    p_img.add_run().add_picture(io.BytesIO(raw_bytes), height=Inches(max_h_in))
                else:
                    p_img.add_run().add_picture(io.BytesIO(raw_bytes), width=Inches(max_w_in))
            except Exception:
                pass

        # Nota / texto complementario / pie de figura
        caption = getattr(q, "image_caption", None)
        if caption and str(caption).strip():
            note_tbl = doc.add_table(rows=1, cols=1)
            note_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            note_cell = note_tbl.rows[0].cells[0]
            note_cell.width = Cm(16.8)
            _set_cell_background(note_cell, "F1F5F9")
            _set_cell_left_border(note_cell, "009CDE")
            p_note = note_cell.paragraphs[0]
            p_note.paragraph_format.space_before = Pt(2)
            p_note.paragraph_format.space_after = Pt(2)
            r_note = p_note.add_run(format_math_for_document(str(caption).strip()))
            r_note.font.size = Pt(9.5)
            r_note.font.color.rgb = RGBColor(51, 65, 85)

        if q.type == QuestionType.MULTIPLE_CHOICE:
            for opt in q.options:
                p_opt = doc.add_paragraph()
                p_opt.paragraph_format.left_indent = Cm(0.6)
                p_opt.paragraph_format.space_before = Pt(1)
                p_opt.paragraph_format.space_after = Pt(1)
                r_let = p_opt.add_run(f"{opt.letter.lower()}) ")
                r_let.bold = True
                p_opt.add_run(format_math_for_document(opt.text))

        elif q.type == QuestionType.TRUE_FALSE:
            p_tf = doc.add_paragraph()
            p_tf.paragraph_format.left_indent = Cm(0.6)
            p_tf.paragraph_format.space_before = Pt(2)
            p_tf.paragraph_format.space_after = Pt(2)
            p_tf.add_run("(     ) Verdadero          (     ) Falso")

        else:
            # Pregunta Abierta: primero cada inciso (a, b, c) en su propio renglón con sangría
            for label, body in sub_items:
                p_sub = doc.add_paragraph()
                p_sub.paragraph_format.left_indent = Cm(1.1)
                p_sub.paragraph_format.first_line_indent = Cm(-0.5) if label else Cm(0)
                p_sub.paragraph_format.space_before = Pt(1.5)
                p_sub.paragraph_format.space_after = Pt(1.5)
                p_sub.paragraph_format.keep_with_next = True
                if label:
                    r_lbl = p_sub.add_run(f"{label} ")
                    r_lbl.bold = True
                p_sub.add_run(body)

            # Debajo, los renglones punteados editables para responder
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