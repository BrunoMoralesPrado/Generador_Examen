"""
Esquemas Pydantic v2 para el Contrato Estándar de Datos (Sección 8 de la Especificación Técnica).
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

from enum import Enum
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class QuestionType(str, Enum):
    """Modalidades de evaluación soportadas por la autodetección de reactivos."""
    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"
    OPEN_QUESTION = "open_question"


class QuestionItem(BaseModel):
    """Representación normalizada de un reactivo en el banco de preguntas."""
    id: str = Field(..., description="Identificador único del reactivo en la sesión")
    topic: str = Field(default="Tema General", description="Categoría temática del reactivo")
    type: QuestionType = Field(
        default=QuestionType.MULTIPLE_CHOICE,
        description="Tipo de reactivo autodetectado o seleccionado por el docente",
    )
    stem: str = Field(..., min_length=1, description="Enunciado de la pregunta")
    options: List[str] = Field(
        default_factory=list,
        description="Lista de textos de los incisos (2 a 5 para opción múltiple, 2 para V/F, vacío para abiertas)",
    )
    correct_answer: str = Field(
        default="",
        description="Letra correcta ('A'-'E'), 'Verdadero'/'Falso', o guía de calificación en preguntas abiertas",
    )
    open_lines: int = Field(
        default=4,
        ge=1,
        le=15,
        description="Cantidad de renglones de escritura para preguntas abiertas en la versión impresa",
    )
    points: float = Field(
        default=1.0,
        ge=0.0,
        description="Puntaje individual del reactivo",
    )
    sub_items: List[str] = Field(
        default_factory=list,
        description="Lista de incisos o sub-preguntas para preguntas abiertas, ej. ['a) Reduce el diagrama', 'b) Obtén la función', 'c) Redibújalo']",
    )
    image_base64: Optional[str] = Field(
        default=None,
        description="Imagen, diagrama o gráfico complementario codificado en Base64 Data URI",
    )
    image_caption: Optional[str] = Field(
        default=None,
        description="Texto complementario, lectura breve o pie de figura del reactivo",
    )
    equation_latex: Optional[str] = Field(
        default=None,
        description="Ecuación o expresión matemática asociada al reactivo",
    )

    @field_validator("sub_items", mode="before")
    @classmethod
    def normalize_sub_items(cls, v: object) -> List[str]:
        if v is None:
            return []
        if isinstance(v, str):
            v = v.splitlines()
        return [str(x).strip() for x in v if x is not None and str(x).strip()]

    @field_validator("image_base64", "image_caption", "equation_latex", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: object) -> Optional[str]:
        if v is None:
            return None
        text = str(v).strip()
        return text or None

    @field_validator("image_caption", mode="after")
    @classmethod
    def limit_image_caption(cls, v: Optional[str]) -> Optional[str]:
        """Limite prudente (1200 caracteres) para el texto de apoyo / lectura breve."""
        if v is None:
            return None
        return v.strip()[:1200].rstrip() or None

    @field_validator("topic", mode="before")
    @classmethod
    def normalize_topic(cls, v: Optional[str]) -> str:
        if not v or not str(v).strip() or str(v).strip().lower() in ("nan", "none", "null"):
            return "Tema General"
        return str(v).strip()

    @field_validator("stem", mode="before")
    @classmethod
    def normalize_stem(cls, v: str) -> str:
        text = str(v or "").strip()
        if not text:
            raise ValueError("El enunciado de la pregunta no puede estar vacío.")
        return text


class HeaderData(BaseModel):
    """Datos editables del encabezado según el modo de plantilla (Sección 9)."""
    institution: str = Field(
        default="Benemérita Universidad Autónoma de Puebla",
        description="Nombre de la Institución (usado en BUAP y Personalizada)",
    )
    faculty: str = Field(
        default="Facultad de Ciencias de la Computación",
        description="Unidad Académica / Facultad / Departamento",
    )
    department: str = Field(
        default="Licenciatura en Ciencias de la Computación",
        description="Departamento o Programa Académico",
    )
    subject: str = Field(
        default="Sistemas Operativos I",
        description="Nombre de la Materia o Título del Examen",
    )
    exam_title: str = Field(
        default="Evaluación Parcial",
        description="Subtítulo o tipo de evaluación",
    )
    professor: str = Field(
        default="Dr. Docente Titular",
        description="Nombre del Docente",
    )
    period: str = Field(
        default="Otoño 2026",
        description="Fecha o Periodo escolar",
    )
    total_score: str = Field(
        default="100 puntos",
        description="Puntaje total del examen",
    )
    instructions: str = Field(
        default=(
            "Lea cuidadosamente cada reactivo antes de responder. "
            "En preguntas de opción múltiple, seleccione o subraye únicamente la respuesta correcta. "
            "No se permite el uso de dispositivos electrónicos no autorizados."
        ),
        description="Instrucciones generales para el alumno",
    )
    logo_base64: Optional[str] = Field(
        default=None,
        description="Logotipo institucional personalizado codificado en Base64 (Data URI o puro)",
    )


class ExamConfig(BaseModel):
    """Configuración del motor combinatorio, plantillas y exportación (Sección 8)."""
    num_versions: int = Field(
        default=4,
        ge=1,
        le=100,
        description="Cantidad de versiones/casos distintos a generar (1 a 100; se recomiendan de 1 a 30 versiones prácticas)",
    )
    shuffle_questions: bool = Field(
        default=True,
        description="Permutar aleatoriamente el orden numérico de las preguntas",
    )
    shuffle_options: bool = Field(
        default=True,
        description="Mezclar aleatoriamente los incisos y re-mapear la Hoja Maestra",
    )
    questions_per_topic: Dict[str, int] = Field(
        default_factory=dict,
        description="Cantidad de preguntas a muestrear por cada tema detectado",
    )
    template_mode: Literal["buap", "custom", "none"] = Field(
        default="buap",
        description="Modo de maquetación visual: 'buap', 'custom' o 'none'",
    )
    export_formats: List[Literal["pdf", "docx"]] = Field(
        default_factory=lambda: ["pdf", "docx"],
        min_length=1,
        description="Formatos documentales solicitados ('pdf', 'docx')",
    )
    include_master_key: bool = Field(
        default=True,
        description="Generar e incluir la Hoja Maestra de Respuestas (00_Clave_Maestra_Respuestas)",
    )
    random_seed: Optional[int] = Field(
        default=None,
        description="Semilla opcional para reproducibilidad exacta en pruebas",
    )
    header_data: HeaderData = Field(
        default_factory=HeaderData,
        description="Datos del encabezado del examen",
    )

    @model_validator(mode="after")
    def validate_formats(self) -> "ExamConfig":
        if not self.export_formats:
            self.export_formats = ["pdf"]
        return self


class GenerateExamsRequest(BaseModel):
    """Contrato completo para POST /api/generate-exams."""
    config: ExamConfig = Field(default_factory=ExamConfig)
    questions: List[QuestionItem] = Field(..., min_length=1)


class ParseFileResponse(BaseModel):
    """Respuesta estandarizada del endpoint POST /api/parse-file."""
    filename: str
    total_questions: int
    topics: Dict[str, int]
    type_counts: Dict[str, int]
    questions: List[QuestionItem]
    warnings: List[str] = Field(default_factory=list)
    needs_ocr: bool = Field(
        default=False,
        description="True cuando el PDF no tiene capa de texto legible y requiere OCR visual en el navegador",
    )
    page_count: int = Field(
        default=0,
        description="Total de páginas detectadas en el PDF cuando aplica OCR",
    )
    ocr_reason: Optional[str] = Field(
        default=None,
        description="Explicación humana de por qué el documento necesita lectura visual (OCR)",
    )
    detected_language: Optional[str] = Field(
        default=None,
        description="Idioma detectado automáticamente del material de estudio",
    )
    detected_terms: List[str] = Field(
        default_factory=list,
        description="Términos o conceptos clave detectados en el documento",
    )


class CustomTemplateConfig(BaseModel):
    """Parámetros para generar una plantilla Word/Excel a la medida del profesor."""
    fmt: Literal["docx", "xlsx"] = "docx"
    mc_count: int = Field(default=5, ge=0, le=100)
    tf_count: int = Field(default=3, ge=0, le=100)
    open_count: int = Field(default=2, ge=0, le=100)
    include_sub_items: bool = True
    subject: str = "Mi Materia"


class StudyMaterialTextRequest(BaseModel):
    """Parámetros para generar preguntas y respuestas automáticamente desde apuntes o texto de estudio."""
    text: str = Field(..., description="Texto o apuntes de estudio para generar preguntas")
    title: str = Field(default="Apuntes de clase", description="Nombre del tema o documento")
    mc_count: int = Field(default=5, ge=0, le=30)
    tf_count: int = Field(default=3, ge=0, le=30)
    open_count: int = Field(default=2, ge=0, le=30)
    include_sub_items: bool = Field(default=True)
    focus: str = Field(default="mixto")

