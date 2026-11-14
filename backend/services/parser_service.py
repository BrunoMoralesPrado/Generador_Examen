"""
Motor de Lectura Multi-Formato (Parser Tabular, Tablas de Word y Regex) y Autodetección de Reactivos.
Implementa las Secciones 5 y 6 de la Especificación Técnica BUAP y los Puntos 4, 5 y 6 de la Revisión.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
import re
import unicodedata
import uuid
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd
from docx import Document

from backend.models.schemas import ParseFileResponse, QuestionItem, QuestionType
from backend.services.buap_assets import get_sample_question_bank

# Expresiones regulares compiladas para el analizador léxico (.docx / .txt)
RE_TOPIC = re.compile(r"^\s*\[\s*(?:tema|t[oó]pico|categor[ií]a)\s*:\s*(.+?)\s*\]\s*$", re.IGNORECASE)
RE_STEM = re.compile(r"^\s*(\d+)\s*[\.\)\-]\s*(.+)$")
RE_OPTION = re.compile(r"^\s*(\*?)\s*([a-eA-E])\s*[\.\)]\s*(\*?)\s*(.+)$")
RE_ANSWER_GUIDE = re.compile(r"^\s*(?:R|Respuesta(?:\s+Correcta)?|Clave|Gu[ií]a)\s*:\s*(.+)$", re.IGNORECASE)
RE_INLINE_SUB_ITEMS = re.compile(
    r"(?:(?<=^)|(?<=[\s:;\.\!\?]))([a-zA-Z])\s*[\)\.]\s+",
    re.MULTILINE,
)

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


def extract_sub_items_from_text(text: str) -> Tuple[str, List[str]]:
    """
    Si un enunciado o celda de incisos contiene sub-preguntas tipo 'a) ... b) ... c) ...'
    (en líneas separadas o seguidas en el mismo párrafo), separa el enunciado base y devuelve
    la lista de incisos limpios ['a) ...', 'b) ...'].
    """
    raw = (text or "").strip()
    if not raw:
        return "", []

    matches = list(RE_INLINE_SUB_ITEMS.finditer(raw))
    if not matches:
        return raw, []

    # Buscar desde dónde empieza realmente una secuencia que inicia en 'a'
    start_idx = None
    for idx, m in enumerate(matches):
        if m.group(1).lower() == "a":
            start_idx = idx
            break
    if start_idx is None:
        return raw, []

    relevant = matches[start_idx:]
    # Si solo hay un "a)" suelto sin "b)" y está dentro de una oración, exigir que esté al inicio de línea o que haya >= 2
    if len(relevant) == 1 and relevant[0].start() > 0 and raw[relevant[0].start() - 1] != "\n":
        return raw, []

    stem_part = raw[: relevant[0].start()].strip()
    sub_items: List[str] = []
    for i, m in enumerate(relevant):
        letter = m.group(1).lower()
        seg_start = m.end()
        seg_end = relevant[i + 1].start() if i + 1 < len(relevant) else len(raw)
        body = re.sub(r"\s+", " ", raw[seg_start:seg_end].strip().rstrip(";"))
        if body:
            sub_items.append(f"{letter}) {body}")

    return stem_part, sub_items


def _parse_sub_items_field(raw_val: str) -> List[str]:
    """Convierte una celda o lista de líneas con incisos de pregunta abierta en List[str]."""
    txt = (raw_val or "").strip()
    if not txt:
        return []
    _, extracted = extract_sub_items_from_text(txt)
    if extracted:
        return extracted
    parts = [p.strip() for p in re.split(r"[\r\n]+|\s*\|\s*", txt) if p.strip()]
    letters = "abcdefghijklmnopqrstuvwxyz"
    out: List[str] = []
    for i, p in enumerate(parts):
        if re.match(r"^[a-zA-Z]\s*[\)\.\-]\s+", p):
            out.append(p)
        else:
            let = letters[i] if i < len(letters) else str(i + 1)
            out.append(f"{let}) {p}")
    return out


def _coerce_explicit_type(type_hint: str) -> Optional[QuestionType]:
    norm = _strip_accents(type_hint or "")
    if not norm:
        return None
    if any(k in norm for k in ("abierta", "open", "desarrollo", "ensayo")):
        return QuestionType.OPEN_QUESTION
    if any(k in norm for k in ("verdadero", "falso", "true", "false", "v/f", "vf", "boole")):
        return QuestionType.TRUE_FALSE
    if any(k in norm for k in ("multiple", "opcion", "inciso", "cerrada", "test")):
        return QuestionType.MULTIPLE_CHOICE
    return None


def detect_and_normalize_question(
    q_id: str,
    stem: str,
    raw_options: Sequence[str],
    raw_correct: str,
    topic: str = "Tema General",
    raw_sub_items: Optional[Sequence[str]] = None,
    type_hint: str = "",
    points: float = 1.0,
    equation_latex: Optional[str] = None,
    image_caption: Optional[str] = None,
) -> QuestionItem:
    """
    Sección 6: Autodetección de Tipos de Reactivos (con soporte para preguntas abiertas con sub_items a, b, c).
    """
    clean_options = [str(opt).strip() for opt in (raw_options or []) if opt and str(opt).strip()]
    clean_correct = (raw_correct or "").strip()
    clean_topic = (topic or "").strip() or "Tema General"
    explicit_type = _coerce_explicit_type(type_hint)
    sub_items_list = [str(s).strip() for s in (raw_sub_items or []) if s and str(s).strip()]
    safe_points = points if points and points > 0 else 1.0

    # Si el tipo explícito es Abierta (por ejemplo en tabla Word o columna Tipo de Excel),
    # cualquier "opción" que el profesor haya puesto en Inciso A, B, C o en la celda de incisos
    # se interpreta como sub_items a resolver (a), b), c)), nunca como opción múltiple.
    if explicit_type == QuestionType.OPEN_QUESTION:
        if not sub_items_list and clean_options:
            letters = "abcdefghijklmnopqrstuvwxyz"
            for i, opt in enumerate(clean_options):
                if re.match(r"^[a-zA-Z]\s*[\)\.\-]\s+", opt):
                    sub_items_list.append(opt)
                else:
                    sub_items_list.append(f"{letters[i % len(letters)]}) {opt}")
            clean_options = []

        stem_clean, inline_subs = extract_sub_items_from_text(stem)
        if not sub_items_list and inline_subs and stem_clean:
            stem = stem_clean
            sub_items_list = inline_subs

        return QuestionItem(
            id=q_id,
            topic=clean_topic,
            type=QuestionType.OPEN_QUESTION,
            stem=stem.strip(),
            options=[],
            sub_items=sub_items_list,
            correct_answer=clean_correct or "Criterio abierto a evaluación del docente.",
            open_lines=6 if sub_items_list else 4,
            points=safe_points,
            equation_latex=equation_latex,
            image_caption=image_caption,
        )

    # Caso 1: Sin incisos de opción múltiple -> V/F o Pregunta Abierta
    if len(clean_options) == 0:
        norm_ans = _strip_accents(clean_correct)
        if (
            explicit_type == QuestionType.TRUE_FALSE
            or (not sub_items_list and (norm_ans in TRUE_SYNONYMS or norm_ans in FALSE_SYNONYMS))
        ):
            canonical_tf = "Falso" if norm_ans in FALSE_SYNONYMS else "Verdadero"
            return QuestionItem(
                id=q_id,
                topic=clean_topic,
                type=QuestionType.TRUE_FALSE,
                stem=stem.strip(),
                options=["Verdadero", "Falso"],
                correct_answer=canonical_tf,
                open_lines=4,
                points=safe_points,
                equation_latex=equation_latex,
                image_caption=image_caption,
            )

        # Pregunta Abierta: revisar si el enunciado trae incisos a) b) c) pegados
        stem_clean, inline_subs = extract_sub_items_from_text(stem)
        if not sub_items_list and inline_subs and stem_clean:
            stem = stem_clean
            sub_items_list = inline_subs

        return QuestionItem(
            id=q_id,
            topic=clean_topic,
            type=QuestionType.OPEN_QUESTION,
            stem=stem.strip(),
            options=[],
            sub_items=sub_items_list,
            correct_answer=clean_correct or "Criterio abierto a evaluación del docente.",
            open_lines=6 if sub_items_list else 4,
            points=safe_points,
            equation_latex=equation_latex,
            image_caption=image_caption,
        )

    # Caso 2: 2 incisos y son variantes de Verdadero / Falso (o tipo explícito V/F)
    if len(clean_options) == 2 or explicit_type == QuestionType.TRUE_FALSE:
        opt0 = _strip_accents(clean_options[0]) if len(clean_options) > 0 else "verdadero"
        opt1 = _strip_accents(clean_options[1]) if len(clean_options) > 1 else "falso"
        if explicit_type == QuestionType.TRUE_FALSE or (
            (opt0 in TRUE_SYNONYMS and opt1 in FALSE_SYNONYMS)
            or (opt0 in FALSE_SYNONYMS and opt1 in TRUE_SYNONYMS)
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
                points=safe_points,
                equation_latex=equation_latex,
                image_caption=image_caption,
            )

    # Si no tiene respuesta de opción múltiple válida (o es una guía larga) y ya tiene sub_items, es abierta
    if sub_items_list and explicit_type != QuestionType.MULTIPLE_CHOICE:
        return QuestionItem(
            id=q_id,
            topic=clean_topic,
            type=QuestionType.OPEN_QUESTION,
            stem=stem.strip(),
            options=[],
            sub_items=sub_items_list,
            correct_answer=clean_correct or "Criterio abierto a evaluación del docente.",
            open_lines=6,
            points=safe_points,
            equation_latex=equation_latex,
            image_caption=image_caption,
        )

    # Caso 3: Opción Múltiple (2 a 5 incisos)
    bounded_options = [re.sub(r"^\s*\*?\s*[a-eA-E]\s*[\.\)]\s*\*?\s*", "", o).strip() for o in clean_options[:5]]
    letters = ["A", "B", "C", "D", "E"][: len(bounded_options)]
    resolved_letter = "A"

    if clean_correct:
        upper_c = clean_correct.strip().upper()
        m_letter = re.match(r"^(?:OPCI[OÓ]N\s+|INCISO\s+)?([A-E])[\.\)]?$", upper_c, re.IGNORECASE)
        if m_letter and m_letter.group(1).upper() in letters:
            resolved_letter = m_letter.group(1).upper()
        else:
            norm_target = _strip_accents(clean_correct)
            for idx, opt_text in enumerate(bounded_options):
                if _strip_accents(opt_text) == norm_target or _strip_accents(clean_options[idx]) == norm_target:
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
        points=safe_points,
        equation_latex=equation_latex,
        image_caption=image_caption,
    )


def _rows_to_questions(df: pd.DataFrame, warnings: List[str]) -> List[QuestionItem]:
    """Convierte un DataFrame tabular (de Excel, CSV o Tabla de Word) en una lista de QuestionItem."""
    col_map: Dict[str, str] = {}
    option_cols: List[Tuple[str, str]] = []

    for orig_col in df.columns:
        norm = _strip_accents(str(orig_col))
        if norm in ("#", "no", "num", "numero", "id"):
            continue
        if any(k in norm for k in ("pregunta", "enunciado", "reactivo", "question", "stem")) and "sub" not in norm and "inciso" not in norm:
            col_map.setdefault("stem", orig_col)
        elif any(k in norm for k in ("respuesta", "clave", "correcta", "correct", "guia")):
            col_map.setdefault("correct", orig_col)
        elif norm in ("tema", "topico", "categoria", "unidad", "bloque", "topic"):
            col_map.setdefault("topic", orig_col)
        elif norm in ("tipo", "modalidad", "type", "tipo de pregunta", "tipo de reactivo"):
            col_map.setdefault("type", orig_col)
        elif norm in ("puntos", "puntaje", "valor", "points", "score"):
            col_map.setdefault("points", orig_col)
        elif norm in ("ecuacion", "formula", "equation", "equation_latex", "latex"):
            col_map.setdefault("equation", orig_col)
        elif norm in ("texto de apoyo", "pie de figura", "lectura", "image_caption", "caption"):
            col_map.setdefault("caption", orig_col)
        elif any(
            k in norm
            for k in (
                "incisos_abierta",
                "incisos abierta",
                "sub_items",
                "subitems",
                "sub-preguntas",
                "subpreguntas",
                "incisos o sub",
                "incisos (a, b",
                "incisos / opciones",
            )
        ):
            col_map.setdefault("sub_items", orig_col)
        else:
            m_opt = re.match(r"^(?:opcion|inciso|option)?[\s_]*([a-e])$", norm)
            if m_opt:
                option_cols.append((m_opt.group(1).upper(), orig_col))

    option_cols.sort(key=lambda x: x[0])

    if "stem" not in col_map:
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

        type_val = _clean_cell(row.get(col_map["type"])) if "type" in col_map else ""
        explicit_type = _coerce_explicit_type(type_val)

        raw_opts: List[str] = []
        for _, col_name in option_cols:
            cell_txt = _clean_cell(row.get(col_name))
            if cell_txt:
                raw_opts.append(cell_txt)

        sub_items_val = _clean_cell(row.get(col_map["sub_items"])) if "sub_items" in col_map else ""
        parsed_sub_items: List[str] = []

        # En una tabla de Word la columna combinada "Incisos o Sub-preguntas" puede traer opciones A-D o incisos de abierta
        if sub_items_val:
            if explicit_type == QuestionType.OPEN_QUESTION:
                parsed_sub_items = _parse_sub_items_field(sub_items_val)
            elif explicit_type in (QuestionType.MULTIPLE_CHOICE, QuestionType.TRUE_FALSE):
                if not raw_opts:
                    raw_opts = _split_combined_options_cell(sub_items_val)
            else:
                # Deducir según respuesta o formato
                parsed_sub_items = _parse_sub_items_field(sub_items_val)

        # Si el tipo es Abierta (o no tiene respuesta de opción A-E y sí tiene textos en Inciso A, B, C que parecen sub-preguntas)
        correct_val = _clean_cell(row.get(col_map["correct"])) if "correct" in col_map else ""
        if not parsed_sub_items and raw_opts:
            is_open_by_hint = explicit_type == QuestionType.OPEN_QUESTION
            has_sub_prefix = all(re.match(r"^[a-eA-E]\s*[\)\.]\s+", o) for o in raw_opts)
            ans_is_letter = bool(re.match(r"^(?:OPCI[OÓ]N\s+|INCISO\s+)?[A-E][\.\)]?$", correct_val.strip(), re.I))
            ans_is_tf = _strip_accents(correct_val) in (TRUE_SYNONYMS | FALSE_SYNONYMS)
            if is_open_by_hint or (has_sub_prefix and not ans_is_letter and not ans_is_tf):
                letters = "abcde"
                for i, o in enumerate(raw_opts):
                    if re.match(r"^[a-eA-E]\s*[\)\.]\s+", o):
                        parsed_sub_items.append(o)
                    else:
                        parsed_sub_items.append(f"{letters[i]}) {o}")
                raw_opts = []

        topic_val = _clean_cell(row.get(col_map["topic"])) if "topic" in col_map else "Tema General"
        points_raw = _clean_cell(row.get(col_map["points"])) if "points" in col_map else ""
        try:
            points_val = float(re.sub(r"[^\d\.]+", "", points_raw)) if points_raw else 1.0
        except ValueError:
            points_val = 1.0

        eq_val = _clean_cell(row.get(col_map["equation"])) if "equation" in col_map else None
        cap_val = _clean_cell(row.get(col_map["caption"])) if "caption" in col_map else None

        q_item = detect_and_normalize_question(
            q_id=f"q-{len(questions) + 1}-{uuid.uuid4().hex[:6]}",
            stem=stem_val,
            raw_options=raw_opts,
            raw_correct=correct_val,
            topic=topic_val or "Tema General",
            raw_sub_items=parsed_sub_items,
            type_hint=type_val,
            points=points_val,
            equation_latex=eq_val or None,
            image_caption=cap_val or None,
        )
        questions.append(q_item)

    return questions


def _split_combined_options_cell(cell_text: str) -> List[str]:
    """Extrae opciones de una celda multi-línea de Word como 'a) Uno\\nb) Dos\\nc) Tres'."""
    txt = (cell_text or "").strip()
    if not txt:
        return []
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    opts: List[str] = []
    for ln in lines:
        m = RE_OPTION.match(ln)
        if m:
            opts.append(m.group(4).strip().rstrip("*").strip())
        else:
            opts.append(ln)
    if len(opts) == 1 and ";" in opts[0]:
        opts = [p.strip() for p in opts[0].split(";") if p.strip()]
    return opts


def parse_tabular_bytes(file_bytes: bytes, filename: str) -> Tuple[List[QuestionItem], List[str]]:
    """
    Sección 5.A: Analizador para formatos tabulares (.xlsx y .csv).
    Soporta columnas clásicas y columna 'Incisos_Abierta' (o 'Inciso A..C' cuando Tipo='Abierta').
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

    questions = _rows_to_questions(df, warnings)
    if not questions:
        raise ValueError("No se detectaron preguntas válidas en el archivo tabular.")

    return questions, warnings


def parse_structured_text_lines(lines: List[str]) -> Tuple[List[QuestionItem], List[str]]:
    """
    Sección 5.B: Analizador léxico línea por línea mediante expresiones regulares para .docx y .txt.
    Soporta preguntas de opción múltiple, V/F y preguntas abiertas con incisos a), b), c) por resolver.
    """
    warnings: List[str] = []
    questions: List[QuestionItem] = []

    current_topic = "Tema General"
    current_stem: Optional[str] = None
    current_options: List[Tuple[str, str, bool]] = []  # (letter, text, is_starred)
    current_correct: str = ""
    current_type_hint: str = ""
    q_counter = 0

    def flush_current() -> None:
        nonlocal current_stem, current_options, current_correct, current_type_hint, q_counter
        if current_stem and current_stem.strip():
            q_counter += 1
            raw_opts: List[str] = []
            raw_subs: List[str] = []
            starred_letter = ""
            for idx, (let, txt, starred) in enumerate(current_options):
                if starred and not starred_letter:
                    starred_letter = ["A", "B", "C", "D", "E"][min(idx, 4)]

            # Determinar si los incisos a), b), c) son opciones de selección o sub-preguntas de una pregunta abierta
            ans_clean = (current_correct or "").strip()
            ans_is_choice = bool(re.match(r"^(?:OPCI[OÓ]N\s+|INCISO\s+)?[A-E][\.\)]?$", ans_clean, re.I))
            ans_is_tf = _strip_accents(ans_clean) in (TRUE_SYNONYMS | FALSE_SYNONYMS)
            is_open_hint = _coerce_explicit_type(current_type_hint) == QuestionType.OPEN_QUESTION

            if current_options and not starred_letter and not ans_is_choice and not ans_is_tf and (
                is_open_hint or len(ans_clean) > 3 or not ans_clean
            ):
                # Son sub-reactivos de una pregunta abierta (ej. a) Reduce, b) Obtén, c) Redibújalo)
                for let, txt, _ in current_options:
                    raw_subs.append(f"{let.lower()}) {txt}")
                current_type_hint = "Abierta"
            else:
                raw_opts = [txt for _, txt, _ in current_options]
                if starred_letter and not current_correct:
                    current_correct = starred_letter

            q_item = detect_and_normalize_question(
                q_id=f"q-{q_counter}-{uuid.uuid4().hex[:6]}",
                stem=current_stem,
                raw_options=raw_opts,
                raw_correct=current_correct,
                topic=current_topic,
                raw_sub_items=raw_subs,
                type_hint=current_type_hint,
            )
            questions.append(q_item)
        current_stem = None
        current_options = []
        current_correct = ""
        current_type_hint = ""

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        # Ignorar líneas puramente instructivas de encabezado
        if line.startswith(("===", "---", "INSTRUCCIONES", "•")):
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
            current_options.append((letter, cleaned_opt, is_starred))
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
            stem_body = m_stem.group(2).strip()
            m_tag = re.match(r"^\[([^\]]+)\]\s*(.+)$", stem_body)
            if m_tag and _coerce_explicit_type(m_tag.group(1)) is not None:
                current_type_hint = m_tag.group(1)
                stem_body = m_tag.group(2).strip()
            current_stem = stem_body
            continue

        # 5. Continuación multilínea del enunciado actual
        if current_stem is not None and not current_options:
            current_stem = f"{current_stem}\n{line}"

    flush_current()

    if not questions:
        raise ValueError(
            "No se encontraron reactivos con el formato estructurado esperado "
            "(ej. tabla de reactivos o '1. Pregunta', incisos 'a)', '*b)' o guía 'R:')."
        )

    return questions, warnings


def _parse_docx_bytes(file_bytes: bytes) -> Tuple[List[QuestionItem], List[str]]:
    """
    Analiza un documento Word (.docx) leyendo:
      1. Tablas estructuradas de Word (a prueba de saltos de línea dentro de cada celda).
      2. Párrafos tradicionales con numeración 1., a), *b), R: (retrocompatible).
    """
    doc = Document(io.BytesIO(file_bytes))
    warnings: List[str] = []
    table_questions: List[QuestionItem] = []

    for table in doc.tables:
        if len(table.rows) < 2:
            continue
        headers = [c.text.strip() for c in table.rows[0].cells]
        norm_headers = [_strip_accents(h) for h in headers]
        # Verificar si la tabla parece una tabla de reactivos (tiene columna de pregunta/enunciado o al menos 3 columnas)
        has_question_header = any(
            any(k in nh for k in ("pregunta", "enunciado", "reactivo", "stem", "tema", "tipo"))
            for nh in norm_headers
        )
        if has_question_header and len(headers) >= 3:
            data_rows: List[Dict[str, str]] = []
            for row in table.rows[1:]:
                cells = [c.text.strip() for c in row.cells]
                if not any(cells):
                    continue
                row_dict = {headers[i]: (cells[i] if i < len(cells) else "") for i in range(len(headers))}
                data_rows.append(row_dict)
            if data_rows:
                df_tbl = pd.DataFrame(data_rows)
                table_questions.extend(_rows_to_questions(df_tbl, warnings))

    if table_questions:
        return table_questions, warnings

    # Si no hubo tabla estructurada con encabezados, usar los párrafos y celdas libres
    lines: List[str] = []
    for p in doc.paragraphs:
        if p.text and p.text.strip():
            for sub_ln in p.text.splitlines():
                if sub_ln.strip():
                    lines.append(sub_ln.strip())
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" ".join(cells))

    return parse_structured_text_lines(lines)


def parse_file_bytes(file_bytes: bytes, filename: str) -> ParseFileResponse:
    """Punto de entrada unificado para parsear archivos .xlsx, .csv, .docx y .txt en RAM."""
    if not file_bytes:
        raise ValueError("El archivo subido está vacío.")

    lower_name = (filename or "").lower()
    if lower_name.endswith((".xlsx", ".xls", ".csv")):
        questions, warnings = parse_tabular_bytes(file_bytes, filename)
    elif lower_name.endswith(".docx"):
        questions, warnings = _parse_docx_bytes(file_bytes)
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


def _build_template_questions(
    mc_count: Optional[int],
    tf_count: Optional[int],
    open_count: Optional[int],
    include_sub_items: bool,
    subject: Optional[str],
) -> List[QuestionItem]:
    """Construye la lista exacta de reactivos de muestra o a la medida del profesor."""
    try:
        base_bank = get_sample_question_bank(subject or "computacion")
    except ValueError:
        base_bank = get_sample_question_bank("computacion")

    custom_requested = any(x is not None for x in (mc_count, tf_count, open_count))
    topic_label = (subject or "").strip() or "Tema 1"
    if not custom_requested:
        if not include_sub_items:
            return [q.model_copy(update={"sub_items": []}) for q in base_bank]
        return base_bank

    n_mc = max(0, mc_count if mc_count is not None else 5)
    n_tf = max(0, tf_count if tf_count is not None else 3)
    n_oq = max(0, open_count if open_count is not None else 2)
    if n_mc + n_tf + n_oq == 0:
        n_mc = 1

    mc_pool = [q for q in base_bank if q.type == QuestionType.MULTIPLE_CHOICE]
    tf_pool = [q for q in base_bank if q.type == QuestionType.TRUE_FALSE]
    oq_pool = [q for q in base_bank if q.type == QuestionType.OPEN_QUESTION]

    selected: List[QuestionItem] = []

    for i in range(n_mc):
        src = mc_pool[i % len(mc_pool)]
        selected.append(
            src.model_copy(
                update={
                    "id": f"tpl-mc-{i + 1}",
                    "topic": src.topic if not subject else topic_label,
                    "stem": src.stem if i < len(mc_pool) else f"[Pregunta de opción múltiple #{i + 1}] {src.stem}",
                }
            )
        )

    for i in range(n_tf):
        src = tf_pool[i % len(tf_pool)]
        selected.append(
            src.model_copy(
                update={
                    "id": f"tpl-tf-{i + 1}",
                    "topic": src.topic if not subject else topic_label,
                    "stem": src.stem if i < len(tf_pool) else f"[Pregunta Verdadero/Falso #{i + 1}] {src.stem}",
                }
            )
        )

    default_subs = [
        "a) Plantea el procedimiento o reducción paso a paso.",
        "b) Obtén la expresión o resultado solicitado.",
        "c) Interpreta o esquematiza tu respuesta final.",
    ]
    for i in range(n_oq):
        src = oq_pool[i % len(oq_pool)]
        subs = (src.sub_items or default_subs) if include_sub_items else []
        selected.append(
            src.model_copy(
                update={
                    "id": f"tpl-oq-{i + 1}",
                    "topic": src.topic if not subject else topic_label,
                    "stem": src.stem if i < len(oq_pool) else f"[Pregunta abierta #{i + 1}] {src.stem}",
                    "sub_items": subs,
                }
            )
        )

    return selected


def generate_template_file(
    fmt: str,
    mc_count: Optional[int] = None,
    tf_count: Optional[int] = None,
    open_count: Optional[int] = None,
    include_sub_items: bool = True,
    subject: Optional[str] = None,
) -> Tuple[io.BytesIO, str, str]:
    """
    Genera en memoria RAM (io.BytesIO) las plantillas descargables (.docx, .xlsx, .csv, .txt).
    Soporta plantillas personalizadas a la medida del profesor (Puntos 4, 5 y 6).
    """
    fmt_clean = fmt.lower().strip()
    sample_questions = _build_template_questions(
        mc_count=mc_count,
        tf_count=tf_count,
        open_count=open_count,
        include_sub_items=include_sub_items,
        subject=subject,
    )

    if fmt_clean in ("xlsx", "csv"):
        rows = []
        for q in sample_questions:
            opts = q.options if q.type == QuestionType.MULTIPLE_CHOICE else []
            type_label = (
                "Opción Múltiple"
                if q.type == QuestionType.MULTIPLE_CHOICE
                else ("Verdadero / Falso" if q.type == QuestionType.TRUE_FALSE else "Abierta")
            )
            rows.append(
                {
                    "Tema": q.topic,
                    "Tipo": type_label,
                    "Pregunta": q.stem,
                    "Opcion A": opts[0] if len(opts) > 0 else ("Verdadero" if q.type == QuestionType.TRUE_FALSE else ""),
                    "Opcion B": opts[1] if len(opts) > 1 else ("Falso" if q.type == QuestionType.TRUE_FALSE else ""),
                    "Opcion C": opts[2] if len(opts) > 2 else "",
                    "Opcion D": opts[3] if len(opts) > 3 else "",
                    "Incisos_Abierta": "\n".join(q.sub_items) if q.type == QuestionType.OPEN_QUESTION and q.sub_items else "",
                    "Respuesta Correcta": q.correct_answer,
                    "Puntos": q.points,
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

    if fmt_clean == "docx":
        doc = Document()
        title_suffix = f" — {subject.strip()}" if subject and subject.strip() else " — BUAP"
        doc.add_heading(f"Plantilla de Banco de Reactivos{title_suffix}", level=1)
        doc.add_paragraph(
            "INSTRUCCIONES PARA EL PROFESOR:\n"
            "• Cada fila de la tabla corresponde a una pregunta. Puede presionar Enter (saltos de línea) dentro de cualquier celda sin que se desacomode la plantilla.\n"
            "• Para preguntas Abiertas con varios incisos por resolver, escríbalos en la columna «Incisos o Sub-preguntas» en renglones separados (a) ..., b) ..., c) ...).\n"
            "• Si una pregunta necesita imagen, diagrama o ecuación, suba primero esta plantilla al sistema y adjunte la imagen o ecuación con un clic desde el editor web."
        )

        headers = [
            "#",
            "Tema",
            "Tipo",
            "Pregunta / Enunciado",
            "Incisos o Sub-preguntas (A, B, C...)",
            "Respuesta / Guía",
            "Puntos",
        ]
        table = doc.add_table(rows=1, cols=len(headers))
        hdr_cells = table.rows[0].cells
        for i, h_text in enumerate(headers):
            hdr_cells[i].text = h_text

        letters = ["a", "b", "c", "d", "e"]
        for idx, q in enumerate(sample_questions, start=1):
            row_cells = table.add_row().cells
            row_cells[0].text = str(idx)
            row_cells[1].text = q.topic
            if q.type == QuestionType.MULTIPLE_CHOICE:
                row_cells[2].text = "Opción Múltiple"
                opts_lines = [f"{letters[i]}) {opt}" for i, opt in enumerate(q.options[:5])]
                row_cells[4].text = "\n".join(opts_lines)
            elif q.type == QuestionType.TRUE_FALSE:
                row_cells[2].text = "Verdadero / Falso"
                row_cells[4].text = "a) Verdadero\nb) Falso"
            else:
                row_cells[2].text = "Abierta"
                row_cells[4].text = "\n".join(q.sub_items) if q.sub_items else ""

            row_cells[3].text = q.stem
            row_cells[5].text = q.correct_answer
            row_cells[6].text = str(int(q.points) if q.points.is_integer() else q.points)

        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return (
            buf,
            "Plantilla_Estructurada_Reactivos_BUAP.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    # Formato estructurado .txt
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
            for sub in q.sub_items:
                lines.append(sub)
            lines.append(f"R: {q.correct_answer}")
        lines.append("")
        idx_counter += 1

    buf = io.BytesIO("\n".join(lines).encode("utf-8"))
    buf.seek(0)
    return buf, "Plantilla_Estructurada_Reactivos_BUAP.txt", "text/plain; charset=utf-8"
