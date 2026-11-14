"""
Motor Combinatorio y de Aleatorización Multi-Versión (randomizer.py).
Implementa los 4 niveles de aleatorización y trazabilidad de Hoja Maestra (Sección 7 del PDF).
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from backend.models.schemas import ExamConfig, QuestionItem, QuestionType

OPTION_LETTERS = ["A", "B", "C", "D", "E"]


@dataclass
class RenderedOption:
    """Inciso individual ya mezclado y etiquetado para una versión específica."""
    letter: str
    text: str
    is_correct: bool = False


@dataclass
class RenderedQuestion:
    """Reactivo instanciado dentro de un caso/versión específico del examen."""
    number: int
    original_id: str
    topic: str
    type: QuestionType
    stem: str
    options: List[RenderedOption] = field(default_factory=list)
    correct_key: str = ""
    correct_text: str = ""
    open_lines: int = 4
    points: float = 1.0
    sub_items: List[str] = field(default_factory=list)
    image_base64: Optional[str] = None
    image_caption: Optional[str] = None
    equation_latex: Optional[str] = None


@dataclass
class ExamCase:
    """Representa una versión completa e independiente de examen (ej. Caso #001 / Tipo A)."""
    case_number: int
    case_code: str
    version_label: str
    filename_stem: str
    questions: List[RenderedQuestion]


def _extras(q: QuestionItem) -> dict:
    """Campos complementarios (incisos, imagen, nota, ecuación) copiados tal cual al reactivo renderizado."""
    return {
        "sub_items": list(getattr(q, "sub_items", None) or []),
        "image_base64": getattr(q, "image_base64", None),
        "image_caption": getattr(q, "image_caption", None),
        "equation_latex": getattr(q, "equation_latex", None),
    }


def _get_version_label(case_number: int) -> str:
    """Convierte 1 -> 'Tipo A', 2 -> 'Tipo B', ..., 27 -> 'Tipo AA'."""
    n = case_number
    letters = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return f"Tipo {''.join(reversed(letters))}"


def _resolve_original_correct_index(question: QuestionItem) -> int:
    """Determina qué índice (0..N-1) es la respuesta correcta original en opción múltiple."""
    if not question.options:
        return 0
    ans = (question.correct_answer or "A").strip()
    upper_ans = ans.upper()
    if upper_ans in OPTION_LETTERS:
        idx = OPTION_LETTERS.index(upper_ans)
        if idx < len(question.options):
            return idx
    # Si guardaron el texto del inciso como respuesta correcta
    for idx, opt_text in enumerate(question.options):
        if opt_text.strip().lower() == ans.lower():
            return idx
    return 0


def generate_exam_cases(
    questions: List[QuestionItem],
    config: ExamConfig,
) -> List[ExamCase]:
    """
    Ejecuta los 4 niveles del Motor de Aleatorización:
      1. Muestreo Estratificado por Tema (questions_per_topic)
      2. Selección Aleatoria Independiente por Caso (random.sample)
      3. Permutación del Orden de Preguntas (shuffle_questions)
      4. Mezcla de Incisos y Re-mapeo en Tiempo Real (shuffle_options)
    """
    if not questions:
        raise ValueError("El banco de preguntas está vacío.")

    rng = random.Random(config.random_seed)

    # Agrupar banco por tema preservando el orden de aparición de temas
    by_topic: Dict[str, List[QuestionItem]] = {}
    for q in questions:
        topic_name = (q.topic or "Tema General").strip() or "Tema General"
        by_topic.setdefault(topic_name, []).append(q)

    # Determinar cuántas preguntas tomar por tema
    topic_quotas: Dict[str, int] = {}
    if config.questions_per_topic:
        for topic_name, pool in by_topic.items():
            requested = config.questions_per_topic.get(topic_name, len(pool))
            topic_quotas[topic_name] = max(0, min(int(requested), len(pool)))
    else:
        for topic_name, pool in by_topic.items():
            topic_quotas[topic_name] = len(pool)

    total_selected_per_exam = sum(topic_quotas.values())
    if total_selected_per_exam <= 0:
        # Si el usuario dejó todos los sliders en 0 accidentalmente, tomar todas las disponibles
        for topic_name, pool in by_topic.items():
            topic_quotas[topic_name] = len(pool)

    cases: List[ExamCase] = []

    for i in range(1, config.num_versions + 1):
        # Nivel 1 y 2: Muestreo estratificado independiente por caso
        sampled_questions: List[QuestionItem] = []
        for topic_name, pool in by_topic.items():
            quota = topic_quotas.get(topic_name, 0)
            if quota <= 0:
                continue
            if quota >= len(pool):
                sampled_questions.extend(list(pool))
            else:
                sampled_questions.extend(rng.sample(pool, quota))

        # Nivel 3: Permutación del orden de las preguntas
        if config.shuffle_questions:
            rng.shuffle(sampled_questions)

        # Nivel 4: Mezcla de incisos y re-mapeo de la respuesta correcta
        rendered_questions: List[RenderedQuestion] = []
        for q_num, q_orig in enumerate(sampled_questions, start=1):
            if q_orig.type == QuestionType.MULTIPLE_CHOICE:
                correct_idx = _resolve_original_correct_index(q_orig)
                indexed_opts = [
                    (opt_txt, idx == correct_idx)
                    for idx, opt_txt in enumerate(q_orig.options[:5])
                ]
                if config.shuffle_options and len(indexed_opts) > 1:
                    rng.shuffle(indexed_opts)

                rendered_opts: List[RenderedOption] = []
                new_correct_letter = "A"
                new_correct_text = ""

                for new_idx, (opt_txt, is_corr) in enumerate(indexed_opts):
                    letter = OPTION_LETTERS[new_idx]
                    rendered_opts.append(
                        RenderedOption(letter=letter, text=opt_txt, is_correct=is_corr)
                    )
                    if is_corr:
                        new_correct_letter = letter
                        new_correct_text = opt_txt

                rendered_questions.append(
                    RenderedQuestion(
                        number=q_num,
                        original_id=q_orig.id,
                        topic=q_orig.topic,
                        type=QuestionType.MULTIPLE_CHOICE,
                        stem=q_orig.stem,
                        options=rendered_opts,
                        correct_key=new_correct_letter,
                        correct_text=new_correct_text,
                        open_lines=q_orig.open_lines,
                        points=q_orig.points,
                        **_extras(q_orig),
                    )
                )

            elif q_orig.type == QuestionType.TRUE_FALSE:
                is_true = (q_orig.correct_answer or "Verdadero").strip().lower().startswith("v")
                corr_label = "Verdadero" if is_true else "Falso"
                rendered_opts = [
                    RenderedOption(letter="A", text="Verdadero", is_correct=is_true),
                    RenderedOption(letter="B", text="Falso", is_correct=not is_true),
                ]
                rendered_questions.append(
                    RenderedQuestion(
                        number=q_num,
                        original_id=q_orig.id,
                        topic=q_orig.topic,
                        type=QuestionType.TRUE_FALSE,
                        stem=q_orig.stem,
                        options=rendered_opts,
                        correct_key="V" if is_true else "F",
                        correct_text=corr_label,
                        open_lines=q_orig.open_lines,
                        points=q_orig.points,
                        **_extras(q_orig),
                    )
                )

            else:
                # Pregunta Abierta
                rendered_questions.append(
                    RenderedQuestion(
                        number=q_num,
                        original_id=q_orig.id,
                        topic=q_orig.topic,
                        type=QuestionType.OPEN_QUESTION,
                        stem=q_orig.stem,
                        options=[],
                        correct_key="Abierta",
                        correct_text=q_orig.correct_answer or "Evaluación según criterio docente.",
                        open_lines=q_orig.open_lines or 4,
                        points=q_orig.points,
                        **_extras(q_orig),
                    )
                )

        case_code = f"Caso #{i:03d}"
        version_label = _get_version_label(i)
        filename_stem = f"Examen_Caso_{i:03d}_{version_label.replace(' ', '_')}"

        cases.append(
            ExamCase(
                case_number=i,
                case_code=case_code,
                version_label=version_label,
                filename_stem=filename_stem,
                questions=rendered_questions,
            )
        )

    return cases

