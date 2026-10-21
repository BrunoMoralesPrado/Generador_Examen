"""
Motor de Lectura Multi-Formato (Parser Tabular y Regex) y Autodetección de Reactivos.
Implementa las Secciones 5 y 6 de la Especificación Técnica BUAP.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
import re
import unicodedata
import uuid
from typing import Dict, List, Optional, Tuple

import pandas as pd
from docx import Document

from backend.models.schemas import ParseFileResponse, QuestionItem, QuestionType
from backend.services.buap_assets import get_sample_question_bank

# Expresiones regulares compiladas para el analizador léxico (.docx / .txt)
RE_TOPIC = re.compile(r"^\s*\[\s*(?:tema|t[oó]pico|categor[ií]a)\s*:\s*(.+?)\s*\]\s*$", re.IGNORECASE)
RE_STEM = re.compile(r"^\s*(\d+)\s*[\.\)\-]\s*(.+)$")
RE_OPTION = re.compile(r"^\s*(\*?)\s*([a-eA-E])\s*[\.\)]\s*(\*?)\s*(.+)$")
RE_ANSWER_GUIDE = re.compile(r"^\s*(?:R|Respuesta(?:\s+Correcta)?|Clave|Gu[ií]a)\s*:\s*(.+)$", re.IGNORECASE)

TRUE_SYNONYMS = {"v", "verdadero", "true", "cierto", "1", "si", "sí"}
FALSE_SYNONYMS = {"f", "falso", "false", "0", "no"}


def _strip_accents(text: str) -> str:
    """Elimina tildes y normaliza a minúsculas para comparar nombres de columnas."""
    normalized = unicodedata.normalize("NFD", str(text).strip().lower())
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def _clean_cell(val: object) -> str:
    """Convierte una celda de pandas a cadena limpia, ignorando NaN/None."""
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return ""
    text = str(val).strip()
    if text.lower() in ("nan", "none", "null"):
        return ""
    return text


def detect_and_normalize_question(
    q_id: str,
    stem: str,
    raw_options: List[str],
    raw_correct: str,
    topic: str = "Tema General",
) -> QuestionItem:
    """
    Sección 6: Autodetección de Tipos de Reactivos.
    Deduce automáticamente si una pregunta es:
      - Opción Múltiple (2 a 5 incisos)
      - Verdadero / Falso
      - Pregunta Abierta (con generación de renglones de escritura)
    """
    clean_options = [opt.strip() for opt in raw_options if opt and opt.strip()]
    clean_correct = (raw_correct or "").strip()
    clean_topic = (topic or "").strip() or "Tema General"

    # Caso 1: Sin incisos -> Revisar si la respuesta indica explícitamente Verdadero/Falso o si es Pregunta Abierta
    if len(clean_options) == 0:
        norm_ans = _strip_accents(clean_correct)
        if norm_ans in TRUE_SYNONYMS or norm_ans in FALSE_SYNONYMS:
            canonical_tf = "Verdadero" if norm_ans in TRUE_SYNONYMS else "Falso"
            return QuestionItem(
                id=q_id,
                topic=clean_topic,
                type=QuestionType.TRUE_FALSE,
                stem=stem.strip(),
                options=["Verdadero", "Falso"],
                correct_answer=canonical_tf,
                open_lines=4,
            )
        # Pregunta Abierta
        return QuestionItem(
            id=q_id,
            topic=clean_topic,
            type=QuestionType.OPEN_QUESTION,
            stem=stem.strip(),
            options=[],
            correct_answer=clean_correct or "Criterio abierto a evaluación del docente.",
            open_lines=4,
        )

    # Caso 2: Tiene exactamente 2 incisos y son variantes de Verdadero / Falso
    if len(clean_options) == 2:
        opt0 = _strip_accents(clean_options[0])
        opt1 = _strip_accents(clean_options[1])
        if (opt0 in TRUE_SYNONYMS and opt1 in FALSE_SYNONYMS) or (
            opt0 in FALSE_SYNONYMS and opt1 in TRUE_SYNONYMS
        ):
            norm_ans = _strip_accents(clean_correct)
            if norm_ans in ("a", "opcion a", "inciso a"):
                is_true = opt0 in TRUE_SYNONYMS
            elif norm_ans in ("b", "opcion b", "inciso b"):
                is_true = opt1 in TRUE_SYNONYMS
            elif norm_ans in FALSE_SYNONYMS:
                is_true = False
            else:
                is_true = True

            return QuestionItem(
                id=q_id,
                topic=clean_topic,
                type=QuestionType.TRUE_FALSE,
                stem=stem.strip(),
                options=["Verdadero", "Falso"],
                correct_answer="Verdadero" if is_true else "Falso",
                open_lines=4,
            )

    # Caso 3: Opción Múltiple (2 a 5 incisos)
    bounded_options = clean_options[:5]
    letters = ["A", "B", "C", "D", "E"][: len(bounded_options)]
    resolved_letter = "A"

    if clean_correct:
        upper_c = clean_correct.strip().upper()
        # Si es "A", "B)", "OPCIÓN C", etc.
        m_letter = re.match(r"^(?:OPCI[OÓ]N\s+|INCISO\s+)?([A-E])[\.\)]?$", upper_c, re.IGNORECASE)
        if m_letter and m_letter.group(1).upper() in letters:
            resolved_letter = m_letter.group(1).upper()
        else:
            # Comparar contra el texto exacto o parcial de los incisos
            norm_target = _strip_accents(clean_correct)
            for idx, opt_text in enumerate(bounded_options):
                if _strip_accents(opt_text) == norm_target:
                    resolved_letter = letters[idx]
                    break

    return QuestionItem(
        id=q_id,
        topic=clean_topic,
        type=QuestionType.MULTIPLE_CHOICE,
        stem=stem.strip(),
        options=bounded_options,
        correct_answer=resolved_letter,
        open_lines=4,
    )


def parse_tabular_bytes(file_bytes: bytes, filename: str) -> Tuple[List[QuestionItem], List[str]]:
    """
    Sección 5.A: Analizador para formatos tabulares (.xlsx y .csv).
    Columnas esperadas:
      - Pregunta (Obligatorio)
      - Opcion A a Opcion D / E
      - Respuesta Correcta
      - Tema (Opcional -> "Tema General")
    """
    warnings: List[str] = []
    lower_name = filename.lower()
    buf = io.BytesIO(file_bytes)

    if lower_name.endswith(".xlsx") or lower_name.endswith(".xls"):
        df = pd.read_excel(buf, engine="openpyxl")
    elif lower_name.endswith(".csv"):
        try:
            df = pd.read_csv(buf, encoding="utf-8-sig")
        except UnicodeDecodeError:
            buf.seek(0)
            df = pd.read_csv(buf, encoding="latin-1")
    else:
        raise ValueError(f"Extensión tabular no soportada: {filename}")

    if df.empty:
        raise ValueError("El archivo tabular está vacío o no contiene filas de datos.")

    # Mapear columnas de forma flexible
    col_map: Dict[str, str] = {}
    option_cols: List[Tuple[str, str]] = []

    for orig_col in df.columns:
        norm = _strip_accents(str(orig_col))
        if norm in ("pregunta", "enunciado", "reactivo", "question", "stem"):
            col_map["stem"] = orig_col
        elif norm in (
            "respuesta correcta",
            "respuesta",
            "clave",
            "correcta",
            "correct_answer",
            "correct",
            "guia",
        ):
            col_map["correct"] = orig_col
        elif norm in ("tema", "topico", "categoria", "unidad", "bloque", "topic"):
            col_map["topic"] = orig_col
        else:
            m_opt = re.match(r"^(?:opcion|inciso|option)?\s*([a-e])$", norm)
            if m_opt:
                option_cols.append((m_opt.group(1).upper(), orig_col))

    option_cols.sort(key=lambda x: x[0])

    if "stem" not in col_map:
        # Si no se llamó exactamente "Pregunta", usar la primera columna como enunciado
        first_col = df.columns[0]
        col_map["stem"] = first_col
        warnings.append(
            f"No se encontró la columna 'Pregunta'; se utilizó la primera columna ('{first_col}') como enunciado."
        )

    questions: List[QuestionItem] = []
    for idx, row in df.iterrows():
        stem_val = _clean_cell(row.get(col_map["stem"]))
        if not stem_val:
            continue

        raw_opts: List[str] = []
        for _, col_name in option_cols:
            cell_txt = _clean_cell(row.get(col_name))
            if cell_txt:
                raw_opts.append(cell_txt)

        correct_val = _clean_cell(row.get(col_map["correct"])) if "correct" in col_map else ""
        topic_val = _clean_cell(row.get(col_map["topic"])) if "topic" in col_map else "Tema General"

        q_item = detect_and_normalize_question(
            q_id=f"q-{idx + 1}-{uuid.uuid4().hex[:6]}",
            stem=stem_val,
            raw_options=raw_opts,
            raw_correct=correct_val,
            topic=topic_val or "Tema General",
        )
        questions.append(q_item)

    if not questions:
        raise ValueError("No se detectaron preguntas válidas en el archivo tabular.")

    return questions, warnings


def parse_structured_text_lines(lines: List[str]) -> Tuple[List[QuestionItem], List[str]]:
    """
    Sección 5.B: Analizador léxico línea por línea mediante expresiones regulares para .docx y .txt.
    Patrones soportados:
      - [Tema: Nombre del Tema]
      - 1. Enunciado o 1) Enunciado
      - a) Inciso / *b) Inciso correcto
      - R: Guía de evaluación abierta o respuesta correcta
    """
    warnings: List[str] = []
    questions: List[QuestionItem] = []

    current_topic = "Tema General"
    current_stem: Optional[str] = None
    current_options: List[str] = []
    current_correct: str = ""
    q_counter = 0

    def flush_current() -> None:
        nonlocal current_stem, current_options, current_correct, q_counter
        if current_stem and current_stem.strip():
            q_counter += 1
            q_item = detect_and_normalize_question(
                q_id=f"q-{q_counter}-{uuid.uuid4().hex[:6]}",
                stem=current_stem,
                raw_options=current_options,
                raw_correct=current_correct,
                topic=current_topic,
            )
            questions.append(q_item)
        current_stem = None
        current_options = []
        current_correct = ""

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        # 1. ¿Es etiqueta de Tema? [Tema: Nombre]
        m_topic = RE_TOPIC.match(line)
        if m_topic:
            flush_current()
            current_topic = m_topic.group(1).strip() or "Tema General"
            continue

        # 2. ¿Es un inciso a) .. e) o *b)?
        m_opt = RE_OPTION.match(line)
        if m_opt and current_stem is not None:
            star_prefix, letter, star_mid, opt_text = m_opt.groups()
            cleaned_opt = opt_text.strip()
            is_starred = bool(star_prefix or star_mid)
            if cleaned_opt.endswith("*"):
                is_starred = True
                cleaned_opt = cleaned_opt[:-1].strip()

            current_options.append(cleaned_opt)
            if is_starred:
                # La posición actual dentro de los incisos determina la letra A, B, C...
                idx_letter = ["A", "B", "C", "D", "E"][min(len(current_options) - 1, 4)]
                current_correct = idx_letter
            continue

        # 3. ¿Es guía abierta o clave explícita R: ...?
        m_ans = RE_ANSWER_GUIDE.match(line)
        if m_ans and current_stem is not None:
            current_correct = m_ans.group(1).strip()
            continue

        # 4. ¿Es inicio de un nuevo enunciado numerado (1. o 1))?
        m_stem = RE_STEM.match(line)
        if m_stem:
            flush_current()
            current_stem = m_stem.group(2).strip()
            continue

        # 5. Continuación multilínea del enunciado actual (si aún no se han leído incisos)
        if current_stem is not None and not current_options:
            current_stem = f"{current_stem} {line}"

    flush_current()

    if not questions:
        raise ValueError(
            "No se encontraron reactivos con el formato estructurado esperado "
            "(ej. '1. Pregunta', incisos 'a)', '*b)' o guía 'R:')."
        )

    return questions, warnings


def parse_file_bytes(file_bytes: bytes, filename: str) -> ParseFileResponse:
    """Punto de entrada unificado para parsear archivos .xlsx, .csv, .docx y .txt en RAM."""
    if not file_bytes:
        raise ValueError("El archivo subido está vacío.")

    lower_name = (filename or "").lower()
    if lower_name.endswith((".xlsx", ".xls", ".csv")):
        questions, warnings = parse_tabular_bytes(file_bytes, filename)
    elif lower_name.endswith(".docx"):
        doc = Document(io.BytesIO(file_bytes))
        lines = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
        # También extraer filas de tablas si el usuario puso reactivos en tablas de Word
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        questions, warnings = parse_structured_text_lines(lines)
    elif lower_name.endswith(".txt"):
        try:
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = file_bytes.decode("latin-1")
        lines = text.splitlines()
        questions, warnings = parse_structured_text_lines(lines)
    else:
        raise ValueError(
            "Formato de archivo no soportado. Use archivos .xlsx, .csv, .docx o .txt."
        )

    topics_summary: Dict[str, int] = {}
    type_counts: Dict[str, int] = {
        QuestionType.MULTIPLE_CHOICE.value: 0,
        QuestionType.TRUE_FALSE.value: 0,
        QuestionType.OPEN_QUESTION.value: 0,
    }
    for q in questions:
        topics_summary[q.topic] = topics_summary.get(q.topic, 0) + 1
        type_counts[q.type.value] = type_counts.get(q.type.value, 0) + 1

    return ParseFileResponse(
        filename=filename,
        total_questions=len(questions),
        topics=topics_summary,
        type_counts=type_counts,
        questions=questions,
        warnings=warnings,
    )


def generate_template_file(fmt: str) -> Tuple[io.BytesIO, str, str]:
    """
    Genera en memoria RAM (io.BytesIO) las plantillas oficiales descargables (.xlsx, .csv, .docx, .txt)
    con ejemplos reales de los 3 tipos de preguntas y múltiples temas.
    """
    fmt_clean = fmt.lower().strip()
    sample_questions = get_sample_question_bank()

    if fmt_clean in ("xlsx", "csv"):
        rows = []
        for q in sample_questions:
            opts = q.options if q.type == QuestionType.MULTIPLE_CHOICE else []
            rows.append(
                {
                    "Pregunta": q.stem,
                    "Opcion A": opts[0] if len(opts) > 0 else ("Verdadero" if q.type == QuestionType.TRUE_FALSE else ""),
                    "Opcion B": opts[1] if len(opts) > 1 else ("Falso" if q.type == QuestionType.TRUE_FALSE else ""),
                    "Opcion C": opts[2] if len(opts) > 2 else "",
                    "Opcion D": opts[3] if len(opts) > 3 else "",
                    "Respuesta Correcta": q.correct_answer,
                    "Tema": q.topic,
                }
            )
        df = pd.DataFrame(rows)
        buf = io.BytesIO()
        if fmt_clean == "xlsx":
            with pd.ExcelWriter(buf, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Banco_Reactivos_BUAP")
            buf.seek(0)
            return (
                buf,
                "Plantilla_Oficial_Reactivos_BUAP.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
            buf.write(csv_bytes)
            buf.seek(0)
            return buf, "Plantilla_Oficial_Reactivos_BUAP.csv", "text/csv; charset=utf-8"

    # Formato estructurado (.txt o .docx)
    lines: List[str] = []
    last_topic = None
    idx_counter = 1
    for q in sample_questions:
        if q.topic != last_topic:
            if lines:
                lines.append("")
            lines.append(f"[Tema: {q.topic}]")
            last_topic = q.topic
        lines.append(f"{idx_counter}. {q.stem}")
        if q.type == QuestionType.MULTIPLE_CHOICE:
            letters = ["a", "b", "c", "d", "e"]
            for i, opt in enumerate(q.options):
                let = letters[i]
                prefix = "*" if q.correct_answer.upper() == let.upper() else ""
                lines.append(f"{prefix}{let}) {opt}")
        elif q.type == QuestionType.TRUE_FALSE:
            is_true = q.correct_answer.lower().startswith("v")
            lines.append(f"{'*' if is_true else ''}a) Verdadero")
            lines.append(f"{'*' if not is_true else ''}b) Falso")
        else:
            lines.append(f"R: {q.correct_answer}")
        lines.append("")
        idx_counter += 1

    if fmt_clean == "docx":
        doc = Document()
        doc.add_heading("Plantilla Oficial de Banco de Reactivos - BUAP", level=1)
        for line in lines:
            doc.add_paragraph(line)
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return (
            buf,
            "Plantilla_Estructurada_Reactivos_BUAP.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    # Por defecto .txt
    buf = io.BytesIO("\n".join(lines).encode("utf-8"))
    buf.seek(0)
    return buf, "Plantilla_Estructurada_Reactivos_BUAP.txt", "text/plain; charset=utf-8"

