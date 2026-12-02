"""
Motor generador de preguntas y respuestas a partir de material de estudio.

Formatos admitidos (sin ninguna IA de pago):
  * PDF (.pdf)                       -> PyMuPDF (principal) -> pypdf -> extractor basico propio.
                                        Si el PDF no tiene capa de texto legible (escaneado, fuente
                                        cifrada/desplazada) se lanza NeedsOCRRequiredError para que el
                                        navegador aplique OCR visual.
  * PowerPoint (.pptx, .ppsx)        -> python-pptx + respaldo ZIP/XML (titulos, cuadros, grupos,
                                        tablas y notas del orador).
  * LibreOffice (.odp, .odt)         -> lector ZIP/XML de content.xml.
  * Word (.docx), RTF (.rtf), HTML (.html/.htm), texto (.txt/.md).

Funciona 100% en segundo plano, sin que el profesor configure nada:
  Capa 1 (opcional): IA remota. Usa GEMINI_API_KEY / GROQ_API_KEY / OPENAI_API_KEY del servidor
                     (o pollinations.ai si STUDY_ALLOW_POLLINATIONS=1). Cualquier fallo se ignora.
  Capa 2 (siempre): motor heuristico multilingue (es, en, fr, pt, de, it + respaldo universal)
                     con segmentacion por temas, deteccion de terminos clave, definiciones y
                     causa-efecto; completa los reactivos faltantes hasta cumplir EXACTAMENTE los
                     conteos pedidos.

Variables de entorno opcionales:
  STUDY_AI_DISABLE=1   -> no usar IA remota (solo motor heuristico).
  STUDY_AI_FORCE=1     -> usar IA remota incluso bajo pytest.
"""
from __future__ import annotations

import base64
import html as _html
import io
import json
import os
import re
import unicodedata
import uuid
import zipfile
import zlib
from collections import Counter
from functools import lru_cache
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from backend.models.schemas import ParseFileResponse, QuestionItem, QuestionType

try:  # pypdf: motor de respaldo para PDF.
    from pypdf import PdfReader  # type: ignore
except Exception:  # pragma: no cover
    PdfReader = None  # type: ignore

try:  # PyMuPDF: motor principal para PDF (orden natural de lectura por bloques).
    import pymupdf as fitz  # type: ignore
except Exception:  # pragma: no cover
    try:
        import fitz  # type: ignore
    except Exception:
        fitz = None  # type: ignore

if fitz is not None:  # pragma: no cover - silencia avisos de MuPDF en stderr
    try:
        fitz.TOOLS.mupdf_display_errors(False)
        fitz.TOOLS.mupdf_display_warnings(False)
    except Exception:
        pass

LETTERS = ["A", "B", "C", "D"]
MIN_TEXT_CHARS = 40
MAX_AI_CHARS = 12000
MAX_PDF_STREAM_BYTES = 10 * 1024 * 1024
MAX_ZIP_MEMBER_BYTES = 60 * 1024 * 1024
POLLINATIONS_URL = "https://text.pollinations.ai/openai"

UNREADABLE_PDF_MSG = (
    "No se pudo extraer texto legible de este archivo (tiene una fuente codificada/protegida o es un PDF "
    "escaneado como imagen). Te recomendamos copiar y pegar el texto directamente o subirlo en formato "
    "Word (.docx) o .txt."
)
UNSUPPORTED_FORMAT_MSG = (
    "Formato no compatible. Usa .pdf, .pptx, .ppsx, .odp, .docx, .odt, .rtf, .txt, .md o .html."
)


# ---------------------------------------------------------------------------
# 0. EXCEPCION PARA OCR VISUAL
# ---------------------------------------------------------------------------
_OCR_REASON_TEXT = {
    "sin_capa_de_texto": "el PDF está escaneado o compuesto solo por imágenes",
    "texto_insuficiente": "el PDF casi no contiene texto seleccionable",
    "fuente_corrupta": "la fuente del PDF está codificada o dañada y produce caracteres ilegibles",
    "mayoria_escaneado": "la mayoría de sus páginas son imágenes escaneadas sin texto seleccionable",
}


class NeedsOCRRequiredError(ValueError):
    """
    El PDF no tiene una capa de texto legible y requiere OCR visual (en el navegador).

    Atributos: page_count (int), reason (codigo corto), filename (str) y message (texto para el
    usuario). `str(exc)` devuelve `message`. Hereda de ValueError para que el codigo que ya
    capturaba ValueError siga funcionando.
    """

    def __init__(self, page_count: int = 0, reason: str = "sin_capa_de_texto", filename: str = "",
                 message: Optional[str] = None) -> None:
        self.page_count = int(page_count or 0)
        self.reason = reason or "sin_capa_de_texto"
        self.filename = filename or ""
        if not message:
            n = self.page_count
            pages = f" ({n} página{'s' if n != 1 else ''})" if n else ""
            name = f" «{self.filename}»" if self.filename else ""
            desc = _OCR_REASON_TEXT.get(self.reason, self.reason)
            message = (
                f"El PDF{name}{pages} no tiene texto seleccionable legible: {desc}. "
                "Se aplicará lectura visual (OCR) directamente en el navegador."
            )
        self.message = message
        super().__init__(message)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


def get_pdf_page_count(file_bytes: bytes) -> int:
    """Numero de paginas de un PDF (PyMuPDF -> pypdf -> conteo de objetos /Page). Nunca lanza."""
    if fitz is not None:
        try:
            with fitz.open(stream=file_bytes, filetype="pdf") as doc:
                return int(doc.page_count)
        except Exception:
            pass
    if PdfReader is not None:
        try:
            return len(PdfReader(io.BytesIO(file_bytes)).pages)
        except Exception:
            pass
    try:
        return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", file_bytes or b""))
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# 1. LIMPIEZA Y CALIDAD DE TEXTO (universal, cualquier idioma)
# ---------------------------------------------------------------------------
_PAGE_NUM_RE = re.compile(
    r"^\s*[-–—]?\s*(?:(?:p[áa]g(?:ina)?|page|seite|pagina|p)\.?\s*)?\d{1,4}(?:\s*(?:de|of|von|di|sur|/)\s*\d{1,4})?\s*[-–—]?\s*$",
    re.IGNORECASE,
)
_LIGATURES = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st",
    "\u00ad": "", "\xa0": " ", "\u2007": " ", "\u2009": " ", "\u202f": " ", "\u2002": " ", "\u2003": " ",
    "\u200b": "", "\ufeff": "", "\x0c": "\n", "\x0b": "\n", "\u2028": "\n", "\u2029": "\n", "\t": " ",
    "\u2010": "-", "\u2011": "-",
})
_BULLET_START_RE = re.compile(
    r"^[ ]*(?:[•▪●◦■□➢➤►▶✓✔❖◆◇○‣⁃∙·][ ]+|[\ue000-\uf8ff][ ]*)(?=\S)", re.MULTILINE
)
_MOJIBAKE_RE = re.compile("[ÃÂâ][\u0080-\u00bf\u2013-\u203a\u20ac\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u02c6\u02dc]")


def _decode_text_bytes(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _fix_mojibake(line: str) -> str:
    """Repara texto UTF-8 leido como cp1252 ("informaciÃ³n" -> "información")."""
    if not _MOJIBAKE_RE.search(line):
        return line
    for enc in ("cp1252", "latin-1"):
        try:
            fixed = line.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if len(_MOJIBAKE_RE.findall(fixed)) < len(_MOJIBAKE_RE.findall(line)):
            return fixed
    return line


# Controles (Cc), formato (Cf: ZWSP, BOM, marcas bidi...), uso privado (Co: iconos Wingdings) y sustitutos (Cs).
_INVISIBLE_RE = re.compile(
    "[\x00-\x09\x0b-\x1f\x7f-\x9f­؀-؅؜۝܏࢐࢑࣢᠎"
    "​-‏‪-‮⁠-⁤⁦-⁯﻿￹-￻\ud800-\udfff-"
    "\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a"
    "\U000e0001\U000e0020-\U000e007f\U000f0000-\U0010ffff]"
)
_CTRL_PRIVATE_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff-\U000f0000-\U0010ffff]")


def _strip_invisible(text: str) -> str:
    """Quita caracteres de control, de formato, privados (iconos) y sustitutos Unicode."""
    return _INVISIBLE_RE.sub("", text)


def _clean_extracted_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = text.translate(_LIGATURES)
    text = unicodedata.normalize("NFC", text)
    text = "\n".join(_fix_mojibake(ln) for ln in text.split("\n"))
    text = _BULLET_START_RE.sub("- ", text)  # vinetas tipograficas/Wingdings -> "- "
    text = _strip_invisible(text)
    # Une palabras partidas por guion al final del renglon ("ope-\nrativo").
    text = re.sub(r"([^\W\d_])-\n([^\W\d_])",
                  lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), text)
    out: List[str] = []
    blank = 0
    for raw in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if line and _PAGE_NUM_RE.match(line):
            continue
        if not line:
            blank += 1
            if blank == 1 and out:
                out.append("")
            continue
        blank = 0
        out.append(line)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


@lru_cache(maxsize=8192)
def _char_script(ch: str) -> str:
    if not ch.isalpha():
        return ""
    o = ord(ch)
    if o < 0x250 or 0x1E00 <= o <= 0x1EFF or 0x2C60 <= o <= 0x2C7F or 0xA720 <= o <= 0xA7FF:
        return "latin"
    if 0x370 <= o <= 0x3FF or 0x1F00 <= o <= 0x1FFF:
        return "greek"
    if 0x400 <= o <= 0x52F or 0x1C80 <= o <= 0x1C8F:
        return "cyrillic"
    if 0x530 <= o <= 0x58F:
        return "armenian"
    if 0x590 <= o <= 0x5FF:
        return "hebrew"
    if 0x600 <= o <= 0x6FF or 0x750 <= o <= 0x77F or 0x8A0 <= o <= 0x8FF or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
        return "arabic"
    if 0x900 <= o <= 0xDFF:
        return "indic"
    if 0xE00 <= o <= 0xEFF:
        return "thai"
    if 0x10A0 <= o <= 0x10FF:
        return "georgian"
    if 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF:
        return "kana"
    if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
        return "hangul"
    if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF or o >= 0x20000:
        return "han"
    return "other"


_CJK_SCRIPTS = ("han", "kana", "hangul", "thai")


def _dominant_script(s: str) -> str:
    cnt = Counter(sc for sc in (_char_script(c) for c in s) if sc)
    return cnt.most_common(1)[0][0] if cnt else ""


def _text_len(s: str) -> int:
    """Longitud "visual": las escrituras CJK cuentan doble (un ideograma ~ una palabra)."""
    return len(s) + sum(1 for c in s if _char_script(c) in _CJK_SCRIPTS)


_BAD_CHARS = ("\ufffd", "■", "□", "▪")
_PDF_OPERATOR_RE = re.compile(
    r"(?:-?\d+(?:\.\d+)?\s+){1,2}T[dD]\b"
    r"|\b(?:Td|TD|Tj|TJ|Tf|Tm|ET|BT)\b"
    r"|\bT\*"
    r"|(?:-?\d*\.?\d+\s+){6}cm\b"
    r"|(?:-?\d*\.?\d+\s+){3}(?:rg|RG)\b"
)
_NORMAL_PUNCT = set(".,;:()¿?¡!-%\"'“”‘’«»„‚‹›–—…/[]·。、，：；！？「」『』（）【】《》〈〉・،؛؟")
_ODD_PUNCT = set("&#@*\\|~^`_{}<>=+$")
_VOWELS = set("aeiouáéíóúü")
_LATIN_VOWELS_BASE = set("aeiouy")
_COMMON_LATIN_LETTERS = set("eaoinsrtlcdu")
_SHIFTED_UPPER_RE = re.compile(r"\$[A-Za-z]{2,}|\b[A-Z]{2,}(?:PDG|LGL|LDQ|UXH|WRU|XQD)\w*\b")
_DIGIT_LETTER_MIX_RE = re.compile(r"\b\d[A-Za-z]{3,}\b|\b[A-Za-z]+\d+[A-Za-z]+\d*[A-Za-z]*\b")


@lru_cache(maxsize=4096)
def _latin_base(ch: str) -> str:
    """Letra latina base en minuscula ("É" -> "e"); cadena vacia si no es letra latina."""
    if not ch.isalpha() or _char_script(ch) != "latin":
        return ""
    return _strip_accents(ch.lower())[:1] or ch.lower()


def _vowel_ratio(s: str) -> float:
    letters = [b for b in map(_latin_base, s) if b]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c in _LATIN_VOWELS_BASE) / len(letters)


def _common_letter_coverage(s: str) -> float:
    """Proporcion de letras latinas frecuentes en lenguas europeas (detecta texto cifrado/desplazado)."""
    letters = [b for b in map(_latin_base, s) if b]
    if not letters:
        return 1.0
    return sum(1 for c in letters if c in _COMMON_LATIN_LETTERS) / len(letters)


def _has_garbage_marks(s: str) -> bool:
    if any(b in s for b in _BAD_CHARS) or _PDF_OPERATOR_RE.search(s) or _SHIFTED_UPPER_RE.search(s):
        return True
    return bool(_CTRL_PRIVATE_RE.search(s))


def _symbol_ratio(s: str) -> float:
    chars = [c for c in s if not c.isspace()]
    if not chars:
        return 1.0
    sym = 0
    for c in chars:
        if c.isalnum() or c in _NORMAL_PUNCT:
            continue
        cat = unicodedata.category(c)
        if c in _ODD_PUNCT or cat[0] in ("S", "C") or (cat[0] == "P" and c not in _NORMAL_PUNCT and cat not in ("Pd", "Pi", "Pf", "Ps", "Pe")):
            sym += 1
    return sym / len(chars)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# 2. DATOS LINGUISTICOS (es, en, fr, pt, de, it) + DETECTOR DE IDIOMA
# ---------------------------------------------------------------------------
SUPPORTED_LANGS = ("es", "en", "fr", "pt", "de", "it")

_STOPWORDS_BY_LANG: Dict[str, set] = {
    "es": set(
        """a al algo algunas algunos ante antes como con contra cual cuando de del desde donde durante e el ella ellas ellos en entre es esa esas ese eso esos esta estas este esto estos fue ha han hay la las le les lo los mas me mi muy no nos o os otra otras otro otros para pero por porque que quien se sea ser si sin sobre son su sus tambien te tiene tienen todo todos tu tus un una uno unas unos y ya cada puede pueden asi entonces ademas segun cuyo cuya""".split()
    ),
    "en": set(
        """a about above after all also an and any are as at be because been before being between both but by can could did do does each for from had has have he her here his how if in into is it its itself more most no not of on once only or other our out over own same she should so some such than that the their them then there these they this those through to too under until up very was we were what when where which while who why will with would you your""".split()
    ),
    "fr": set(
        """a au aux avec ce ces cet cette comme dans de des du elle elles en est et etait eu il ils je la le les leur leurs lui mais me meme mes moi mon ne ni nos notre nous on ou par pas plus pour qu que qui sa sans se ses son sont sur ta te tes toi ton tu un une vos votre vous ainsi aussi donc dont tres""".split()
    ),
    "pt": set(
        """a ao aos as com como da das de do dos e ela elas ele eles em entre era essa esse esta este eu foi ha isso isto ja mais mas me mesmo muito na nao nas nem no nos o os ou para pela pelas pelo pelos por qual quando que se sem ser seu seus sua suas sao tambem tem um uma umas uns voce""".split()
    ),
    "de": set(
        """aber als am an auch auf aus bei bin bis da das dass dem den der des die dies diese diesem diesen dieser doch du durch ein eine einem einen einer eines er es fur hat haben ich ihr im in ist ja kann man mit nach nicht noch nur oder sein sich sie sind so uber um und uns von vor war waren was weil wenn werden wie wird wir zu zum zur""".split()
    ),
    "it": set(
        """a ad al alla alle allo agli ai anche che chi come con da dal dalla dalle degli dei del della delle dello di e ed era gli ha hanno i il in la le lo ma mi nel nella nelle nello noi non o per piu po quale quando quella quelle quello questa queste questo se si sono su sua sue suo suoi tra tu un una uno""".split()
    ),
}
# Palabras funcionales de otras lenguas (no tienen plantillas propias, pero no deben ser "conceptos").
_EXTRA_STOPWORDS = set(
    """и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от
    меня еще нет о из ему когда даже ну ли если уже или ни быть был него до вас там потом себя ей может они тут где
    есть надо ней для мы тебя их чем была сам без чего раз тоже себе под будет тогда кто этот того потому этого какой
    здесь этом один мой тем чтобы были можно при об другой после над больше тот через эти нас про всего них какая
    много эту моя свою этой перед между это которое который которая которые также является являются
    και το η ο της των τα την του σε με για από που στο στη ως είναι
    و في من على إلى عن أن هذا هذه التي الذي هو هي كان""".split()
)
_STOPWORDS = set().union(*_STOPWORDS_BY_LANG.values()) | _EXTRA_STOPWORDS
_EN_COMMON = {"the", "of", "and", "is", "are", "to", "in", "that", "for", "with", "as", "by", "on", "this", "it", "or", "an", "be", "from"}

# Palabras muy distintivas de cada idioma (pesan doble en la deteccion).
_LANG_MARKERS: Dict[str, set] = {
    "es": {"el", "los", "las", "del", "y", "es", "son", "una", "por", "para", "con", "que", "se", "como", "pero", "esta", "este", "tambien", "segun", "puede", "mediante"},
    "en": {"the", "and", "is", "are", "of", "to", "which", "that", "with", "this", "from", "it", "be", "by", "can", "an", "was", "were"},
    "fr": {"le", "les", "des", "du", "et", "est", "sont", "une", "pour", "avec", "qui", "dans", "par", "sur", "pas", "ne", "cette", "au", "aux", "ou", "leur"},
    "pt": {"o", "os", "do", "da", "dos", "das", "e", "sao", "nao", "uma", "em", "no", "na", "com", "pelo", "pela", "ao", "voce", "tambem", "isso"},
    "de": {"der", "die", "das", "und", "ist", "sind", "ein", "eine", "nicht", "mit", "von", "zu", "den", "dem", "auf", "fur", "im", "wird", "werden", "sich", "oder", "auch"},
    "it": {"il", "lo", "gli", "della", "delle", "di", "e", "sono", "non", "un", "per", "che", "piu", "anche", "nel", "nella", "degli", "dei", "questo", "questa"},
}


def detect_language(text: str) -> str:
    """
    Detecta el idioma del texto. Devuelve 'es', 'en', 'fr', 'pt', 'de', 'it', un codigo de escritura
    no latina ('ru', 'el', 'he', 'ar', 'zh', 'ja', 'ko', 'hi', 'th') o 'auto' si no hay certeza.
    """
    sample = (text or "")[:20000]
    script = _dominant_script(sample)
    if script and script != "latin":
        if script in ("han", "kana"):
            return "ja" if any(_char_script(c) == "kana" for c in sample) else "zh"
        return {"cyrillic": "ru", "greek": "el", "hebrew": "he", "arabic": "ar", "hangul": "ko",
                "indic": "hi", "thai": "th"}.get(script, "auto")
    words = [_strip_accents(w) for w in re.findall(r"[^\W\d_]+", sample.lower())]
    if not words:
        return "auto"
    # Senales ortograficas fuertes (acento original antes de normalizar).
    raw = sample.lower()
    scores: Dict[str, float] = {lang: 0.0 for lang in SUPPORTED_LANGS}
    for w in words:
        for lang in SUPPORTED_LANGS:
            if w in _LANG_MARKERS[lang]:
                scores[lang] += 2.0
            elif w in _STOPWORDS_BY_LANG[lang]:
                scores[lang] += 0.5
    scores["es"] += 3 * raw.count("ñ") + 2 * len(re.findall(r"\bél\b|ción\b|¿|¡", raw))
    scores["pt"] += 3 * len(re.findall(r"ção|ões|ã|õ|\bé\b|\bnão\b", raw))
    scores["fr"] += 2 * len(re.findall(r"\b(?:l|d|qu|n|c|s)'|è|ê|à\b|ç(?!ão)", raw))
    scores["de"] += 3 * len(re.findall(r"ß|ä|ö|\bü|ü", raw))
    scores["it"] += 2 * len(re.findall(r"\bè\b|zione\b|\bgli\b|\bdella\b", raw))
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best, second = ranked[0], ranked[1]
    if best[1] < 3 or best[1] < 1.15 * second[1]:
        return "auto"
    return best[0]


def _tmpl_lang(lang: Optional[str]) -> str:
    return lang if lang in SUPPORTED_LANGS else "es"


_ARTICLE_RE = re.compile(r"^(?:el|la|los|las|un|una|unos|unas)\s+", re.IGNORECASE)
_ARTICLES_BY_LANG = {
    "es": _ARTICLE_RE,
    "en": re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE),
    "fr": re.compile(r"^(?:(?:le|la|les|un|une|des)\s+|l['’]\s*)", re.IGNORECASE),
    "pt": re.compile(r"^(?:o|a|os|as|um|uma|uns|umas)\s+", re.IGNORECASE),
    "de": re.compile(r"^(?:der|die|das|ein|eine|einer|eines|einem|einen)\s+", re.IGNORECASE),
    "it": re.compile(r"^(?:(?:il|lo|la|i|gli|le|un|uno|una)\s+|l['’]\s*)", re.IGNORECASE),
}
_ANY_ARTICLE_RE = re.compile(
    r"^(?:el|la|los|las|un|una|unos|unas|the|an|le|les|des|l['’]|o|os|as|um|uma|der|die|das|ein|eine|il|lo|gli|uno)\s+",
    re.IGNORECASE,
)

# (regex del verbo, forma que se muestra, True si la opcion no necesita repetir el verbo)
_VERB_PATTERNS: List[Tuple[str, str, bool]] = [
    (r"se define como", "se define como", True),
    (r"se denomina|se llama|se conoce como", "se denomina", True),
    (r"se utiliza para|se usa para|sirve para", "sirve para", False),
    (r"consiste en", "consiste en", False),
    (r"permite|permiten", "permite", False),
    (r"representa|representan", "representa", False),
    (r"funciona como|funciona", "funciona", False),
    (r"se compone de|est[aá] compuest[oa]s? por|est[aá] formad[oa]s? por", "se compone de", False),
    (r"se clasifica en|se divide en", "se clasifica en", False),
    (r"es|son|era|eran", "es", True),
]
_VERB_PATTERNS_BY_LANG: Dict[str, List[Tuple[str, str, bool]]] = {
    "es": _VERB_PATTERNS,
    "en": [
        (r"is defined as|are defined as", "is defined as", True),
        (r"is called|are called|is known as|are known as|is referred to as", "is called", True),
        (r"is used to|is used for|are used to|are used for|serves to", "is used to", False),
        (r"consists of|consist of", "consists of", False),
        (r"allows|allow|enables|enable", "allows", False),
        (r"represents|represent", "represents", False),
        (r"is composed of|are composed of|is made up of|are made up of", "is composed of", False),
        (r"is classified into|is divided into|are classified into|are divided into", "is divided into", False),
        (r"is|are|was|were", "is", True),
    ],
    "fr": [
        (r"est défini comme|est définie comme|se définit comme", "se définit comme", True),
        (r"s['’]appelle|est appelée?|est connue? comme|est nommée?", "s'appelle", True),
        (r"sert à|servent à|est utilisée? pour|sont utilisée?s pour", "sert à", False),
        (r"consiste en|consiste à", "consiste en", False),
        (r"permet|permettent", "permet", False),
        (r"représente|représentent", "représente", False),
        (r"est composée? de|se compose de|est formée? de", "se compose de", False),
        (r"se divise en|est classée? en", "se divise en", False),
        (r"est|sont|était|étaient", "est", True),
    ],
    "pt": [
        (r"é definid[oa] como|define-se como", "é definido como", True),
        (r"é chamad[oa]|é conhecid[oa] como|denomina-se", "é chamado", True),
        (r"serve para|servem para|é usad[oa] para|é utilizad[oa] para", "serve para", False),
        (r"consiste em", "consiste em", False),
        (r"permite|permitem", "permite", False),
        (r"representa|representam", "representa", False),
        (r"é compost[oa] por|é formad[oa] por", "é composto por", False),
        (r"divide-se em|classifica-se em", "divide-se em", False),
        (r"é|são|era|eram", "é", True),
    ],
    "de": [
        (r"ist definiert als|wird definiert als", "ist definiert als", True),
        (r"wird bezeichnet als|heißt|wird genannt", "wird bezeichnet als", True),
        (r"dient zur|dient zum|dient dazu|wird verwendet für|wird verwendet, um", "dient zur", False),
        (r"besteht aus|bestehen aus", "besteht aus", False),
        (r"ermöglicht|ermöglichen", "ermöglicht", False),
        (r"repräsentiert|stellt", "repräsentiert", False),
        (r"wird unterteilt in|gliedert sich in", "wird unterteilt in", False),
        (r"ist|sind|war|waren", "ist", True),
    ],
    "it": [
        (r"è definit[oa] come|si definisce come", "si definisce come", True),
        (r"si chiama|è chiamat[oa]|è not[oa] come|è dett[oa]", "si chiama", True),
        (r"serve a|serve per|servono a|è usat[oa] per|è utilizzat[oa] per", "serve a", False),
        (r"consiste in|consiste nel", "consiste in", False),
        (r"permette|permettono|consente|consentono", "permette", False),
        (r"rappresenta|rappresentano", "rappresenta", False),
        (r"è compost[oa] da|è format[oa] da", "è composto da", False),
        (r"si divide in|si classifica in", "si divide in", False),
        (r"è|sono|era|erano", "è", True),
    ],
}


def _build_verb_re(patterns: List[Tuple[str, str, bool]]) -> "re.Pattern[str]":
    return re.compile(
        r"^(?P<c>[^,.;:¿?¡!()]{3,70}?)\s+(?P<v>" + "|".join(f"(?:{p})" for p, _, _ in patterns) + r")\s+(?P<p>.{12,})$",
        re.IGNORECASE,
    )


_VERB_RE = _build_verb_re(_VERB_PATTERNS)
_VERB_RE_BY_LANG = {lang: _build_verb_re(p) for lang, p in _VERB_PATTERNS_BY_LANG.items()}
_COLON_RE = re.compile(r"^(?P<c>[^\W\d_][^:.;!?¿]{2,60}):\s+(?P<p>.{6,})$")
_WEAK_SUBJECT_RE = re.compile(
    r"^(esto|ello|eso|aqu[ií]|ah[ií]|tambi[eé]n|adem[aá]s|as[ií]|entonces|por lo tanto|si|cuando|aunque|"
    r"this|that|it|these|those|there|here|also|then|thus|however|if|when|although|"
    r"ce|cela|ceci|il|elle|ils|aussi|donc|si|quand|"
    r"isso|isto|ele|ela|também|então|quando|"
    r"dies|das|es|er|sie|auch|dann|wenn|"
    r"questo|ciò|esso|essa|anche|quindi|quando)\b",
    re.IGNORECASE,
)
_CAUSAL_RE = re.compile(
    r"\b(porque|debido a|por lo tanto|por ello|provoca|produce|causa|genera|como resultado|esto hace que|ya que|con el fin de|"
    r"because|due to|therefore|thus|causes|leads to|results in|as a result|in order to|"
    r"parce que|à cause de|donc|provoque|entraîne|afin de|"
    r"devido a|portanto|provoca|resulta em|a fim de|"
    r"weil|deshalb|daher|verursacht|führt zu|um zu|"
    r"perché|poiché|quindi|provoca|causa|al fine di)\b",
    re.IGNORECASE,
)
_NEGATABLE = re.compile(
    r"\b(se define como|se denomina|se llama|se conoce como|se utiliza para|se usa para|sirve para|consiste en|se compone de|est[aá] compuest[oa]s? por|est[aá] formad[oa]s? por|se clasifica en|se divide en|es|son|era|eran|fue|fueron|permite|permiten|representa|representan|funciona|funcionan|consiste|sirve|sirven|tiene|tienen|puede|pueden|debe|deben|utiliza|utilizan|incluye|incluyen|se utiliza|se usa)\b",
    re.IGNORECASE,
)
_HEADING_VERB_RE = re.compile(
    r"\b(es|son|era|eran|fue|fueron|tiene|tienen|permite|permiten|consiste|sirve|sirven|funciona|funcionan|produce|producen|causa|causan|genera|generan|utiliza|utilizan|incluye|incluyen|define|denomina|llama|representa|representan|compone|clasifica|divide|hace|hacen|puede|pueden|debe|deben|realiza|ejecuta|procesa|almacena|gestiona|"
    r"is|are|was|were|has|have|can|allows|uses|includes|provides|contains|consists|defines|represents|means|"
    r"est|sont|permet|permettent|contient|utilise|représente|désigne|comprend|"
    r"é|são|contém|inclui|"
    r"ist|sind|hat|haben|kann|können|wird|werden|ermöglicht|enthält|besteht|bezeichnet|"
    r"è|sono|ha|hanno|permette|contiene|utilizza|rappresenta|include)\b",
    re.IGNORECASE,
)
_VERB_END_RE = re.compile(
    r"^[a-záéíóúñ]{3,}(?:aron|ieron|ando|iendo|ado|ados|ido|idos|ada|adas|ida|idas|aban|ían|arán|erán|irán|"
    r"an|en|ar|er|ir|ó|ió|ión|iones|ción|ciones|sión|siones|dad|dades|mente|miento|mientos|"
    r"ador|adora|adores|adoras|ante|antes|ente|entes|able|ables|ible|ibles|ico|ica|icos|icas|ivo|iva|ivos|ivas|ura|uras)$"
)

# --- Negacion por idioma -------------------------------------------------
_NEG_RULES = {
    "en": (re.compile(r"\b(is|are|was|were|can|could|must|should|will|would|does|do|has been|have been)\b(?!\s+not\b)", re.I),
           re.compile(r"\b(is|are|was|were|could|must|should|will|would|does|do|has|have)\s+not\b|\bcannot\b", re.I)),
    "pt": (re.compile(r"\b(é|são|era|eram|foi|foram|permite|permitem|representa|representam|serve|servem|consiste|pode|podem|deve|devem|tem|têm|utiliza|utilizam|inclui|incluem|contém)\b", re.I),
           re.compile(r"\bnão\s+", re.I)),
    "it": (re.compile(r"\b(è|sono|era|erano|fu|permette|permettono|consente|rappresenta|rappresentano|serve|servono|consiste|può|possono|deve|devono|ha|hanno|utilizza|utilizzano|include|includono|contiene)\b", re.I),
           re.compile(r"\bnon\s+", re.I)),
    "fr": (re.compile(r"\b(est|sont|était|étaient|permet|permettent|représente|représentent|sert|servent|consiste|peut|peuvent|doit|doivent|utilise|utilisent|contient|contiennent|comprend|comprennent)\b", re.I),
           re.compile(r"\bn(?:e\s+|['’])(\w+)\s+pas\b", re.I)),
    "de": (re.compile(r"\b(ist|sind|war|waren|kann|können|muss|müssen|wird|werden)\b", re.I),
           re.compile(r"\b(ist|sind|war|waren|kann|können|muss|müssen|wird|werden)\s+(nicht|kein(?:e|en|em|er|es)?)\b", re.I)),
}


# ---------------------------------------------------------------------------
# 3. VALIDADORES DE LEGIBILIDAD
# ---------------------------------------------------------------------------
def _tokens(s: str) -> List[str]:
    return [w for w in re.findall(r"[^\W_]+", s.lower()) if len(w) > 2 and _strip_accents(w) not in _STOPWORDS]


def _known_word_count(s: str) -> int:
    n = 0
    for w in re.findall(r"[^\W\d_]+", s.lower()):
        base = _strip_accents(w)
        if base in _STOPWORDS or w in _STOPWORDS or w in _EN_COMMON:
            n += 1
        elif len(w) >= 5 and (_HEADING_VERB_RE.fullmatch(w) or _VERB_END_RE.match(w)):
            n += 1
    return n


def _latin_shape_ok(s: str, strict: bool) -> bool:
    """Chequeos de forma para escritura latina: vocales, longitud media, letras frecuentes."""
    letters = [b for b in map(_latin_base, s) if b]
    if len(letters) >= (6 if strict else 12):
        lo, hi = (0.20, 0.78) if strict else (0.18, 0.82)
        if not lo <= _vowel_ratio(s) <= hi:
            return False
    if len(letters) >= 20 and _common_letter_coverage(s) < 0.5:
        return False
    words = re.findall(r"[^\W\d_]+", s)
    if len(words) >= 6:
        avg = sum(len(w) for w in words) / len(words)
        if not 2.0 <= avg <= 15.0:
            return False
    mixed = _DIGIT_LETTER_MIX_RE.findall(s)
    if words and len(mixed) >= 2 and len(mixed) / len(words) > 0.3:
        return False
    return True


def _is_readable_sentence(s: str) -> bool:
    """
    Validador universal de legibilidad (cualquier idioma/escritura). Rechaza caracteres de
    reemplazo y cajas, controles/privados Unicode, operadores PDF, texto con desplazamiento
    Cesar ($PDGRU...), exceso de simbolos (>18 %) y, en escritura latina, proporciones
    vocalicas o longitudes de palabra anomalas.
    """
    s = (s or "").strip()
    if len(s) < 8 or _has_garbage_marks(s):
        return False
    if _symbol_ratio(s) > 0.18:
        return False
    letters = sum(1 for c in s if c.isalpha())
    script = _dominant_script(s)
    min_letters = 4 if script in _CJK_SCRIPTS else 6
    if letters < min_letters or letters < 0.5 * len(s.replace(" ", "")):
        return False
    if script == "latin":
        if not _latin_shape_ok(s, strict=True):
            return False
        words = re.findall(r"[^\W\d_]+", s)
        if len(words) >= 5 and _known_word_count(s) == 0 and _common_letter_coverage(s) < 0.6:
            return False
        if 3 <= len(words) and _known_word_count(s) == 0 and _SHIFTED_UPPER_RE.search(s):
            return False
    else:
        words = re.findall(r"[^\W\d_]+", s)
        if script not in _CJK_SCRIPTS and len(words) >= 4:
            avg = sum(len(w) for w in words) / len(words)
            if not 1.5 <= avg <= 20.0:
                return False
    return True


def _is_valid_spanish_sentence(s: str) -> bool:
    """Alias retrocompatible: ahora valida legibilidad en cualquier idioma."""
    return _is_readable_sentence(s)


def _is_valid_concept(c: Optional[str]) -> bool:
    """True si el concepto es una palabra o frase real (no codigos administrativos, operadores ni simbolos raros)."""
    c = (c or "").strip()
    if not c or len(c) > 80 or _has_garbage_marks(c):
        return False
    if any(not (ch.isalnum() or ch.isspace() or ch in "-.,()/+#'’" or unicodedata.category(ch) == "Mn") for ch in c):
        return False
    letters = [ch for ch in c if ch.isalpha()]
    script = _dominant_script(c)
    if len(letters) < (2 if script in _CJK_SCRIPTS else 3):
        return False
    if script in _CJK_SCRIPTS and len(c) > 12:
        return False  # en CJK un concepto es un termino corto, no una clausula completa
    if sum(1 for ch in c if ch.isdigit()) > len(letters):
        return False
    if re.fullmatch(r"[A-Za-z]{0,4}[-_ ]?\d[\w\-./]*", c):  # codigos tipo "A-123", "OF 2024/5"
        return False
    if script == "latin":
        for w in re.findall(r"[^\W\d_]+", c):
            if len(w) >= 4 and not 0.1 <= _vowel_ratio(w) <= 0.9:
                if not (w.isupper() and len(w) <= 6):  # siglas (HTTP, TCP...)
                    return False
        if len(letters) >= 4 and not 0.15 <= _vowel_ratio(c) <= 0.85 and not (c.upper() == c and len(letters) <= 6):
            return False
    return True


@lru_cache(maxsize=65536)
def _line_is_garbled(line: str) -> bool:
    """Filtro rapido por renglon: True si parece basura de extraccion (operadores PDF, cajas, texto cifrado)."""
    s = line.strip()
    if not s:
        return False
    if _has_garbage_marks(s):
        return True
    compact = "".join(s.split())
    if len(compact) >= 6 and _symbol_ratio(s) > 0.18:
        return True
    if _dominant_script(s) == "latin":
        if not _latin_shape_ok(s, strict=False):
            return True
        words = re.findall(r"[^\W\d_]{3,}", s)
        if len(words) >= 5 and _known_word_count(s) == 0 and _common_letter_coverage(s) < 0.6:
            return True
    return False


def _filter_readable_text(text: str) -> str:
    """Quita del texto los renglones ilegibles (operadores PDF, cajas, texto cifrado)."""
    return "\n".join(ln for ln in text.split("\n") if not _line_is_garbled(ln))


def _readable_stats(text: str) -> Tuple[int, int]:
    """(caracteres legibles, caracteres totales) sin contar espacios, tras limpiar el texto."""
    cleaned = _clean_extracted_text(text or "")
    total = len(re.sub(r"\s+", "", cleaned))
    readable = len(re.sub(r"\s+", "", _filter_readable_text(cleaned)))
    return readable, total


# ---------------------------------------------------------------------------
# 4. EXTRACCION DE TEXTO: PDF
# ---------------------------------------------------------------------------
def _pdf_unescape(s: bytes) -> str:
    s = re.sub(rb"\\([nrtbf])", lambda m: {b"n": b" ", b"r": b" ", b"t": b" ", b"b": b"", b"f": b""}[m.group(1)], s)
    s = re.sub(rb"\\([()\\])", rb"\1", s)
    s = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 0xFF]), s)
    return _decode_text_bytes(s)


_PDF_TEXT_SHOW_OPS = {b"Tj", b"TJ", b"'", b'"'}
_PDF_LINE_OPS = {b"Td", b"TD", b"T*", b"Tm"}
_PDF_TOKEN_STOP = frozenset(b" \t\r\n\x0c\x00()<>[]{}%")


def _pdf_decode_hex(hex_bytes: bytes) -> str:
    h = re.sub(rb"\s+", b"", hex_bytes)
    if not h or not re.fullmatch(rb"[0-9A-Fa-f]+", h):
        return ""
    if len(h) % 2 == 1:
        h += b"0"
    raw = bytes.fromhex(h.decode("ascii"))
    if raw.startswith(b"\xfe\xff") and len(raw) > 2:
        try:
            s = raw[2:].decode("utf-16-be")
            return s if all(ch.isprintable() or ch in "\n\r\t" for ch in s) else ""
        except Exception:
            return ""
    if any(b < 32 and b not in (9, 10, 13) for b in raw):
        return ""
    return _decode_text_bytes(raw)


def _pdf_text_block(block: bytes) -> str:
    """
    Recorre un bloque BT...ET como lo haria un lector de PDF: solo el contenido de las cadenas
    literales `(...)` o hexadecimales legibles `<...>` se considera texto. Los operadores
    (Td, TD, Tj, TJ, Tf, Tm, T*, cm, rg, RG...) y sus operandos numericos jamas se agregan.
    """
    out: List[str] = []
    pending: List[str] = []
    n = len(block)
    i = 0
    in_array = False
    while i < n:
        c = block[i:i + 1]
        if c in (b" ", b"\t", b"\r", b"\n", b"\x0c", b"\x00"):
            i += 1
        elif c == b"(":
            depth, j, buf = 1, i + 1, bytearray()
            while j < n and depth:
                ch = block[j:j + 1]
                if ch == b"\\" and j + 1 < n:
                    buf += block[j:j + 2]
                    j += 2
                    continue
                if ch == b"(":
                    depth += 1
                elif ch == b")":
                    depth -= 1
                    if not depth:
                        break
                buf += ch
                j += 1
            pending.append(_pdf_unescape(bytes(buf)))
            i = j + 1
        elif c == b"<":
            if block[i:i + 2] == b"<<":
                end = block.find(b">>", i + 2)
                i = n if end < 0 else end + 2
            else:
                end = block.find(b">", i + 1)
                hex_part = block[i + 1:n if end < 0 else end]
                decoded_hex = _pdf_decode_hex(hex_part)
                if decoded_hex:
                    pending.append(decoded_hex)
                i = n if end < 0 else end + 1
        elif c == b"[":
            in_array = True
            i += 1
        elif c == b"]":
            in_array = False
            i += 1
        elif c == b"%":
            end = block.find(b"\n", i)
            i = n if end < 0 else end + 1
        elif c in (b")", b">", b"{", b"}"):
            i += 1
        else:
            j = i + 1
            while j < n and block[j] not in _PDF_TOKEN_STOP:
                j += 1
            tok = block[i:j]
            i = j
            if in_array and re.fullmatch(rb"-?\d+(?:\.\d+)?", tok):
                if float(tok) < -180 and pending:  # kerning grande = espacio entre palabras
                    pending.append(" ")
            elif tok in _PDF_TEXT_SHOW_OPS:
                out.append("".join(pending))
                pending = []
            elif tok in _PDF_LINE_OPS:
                out.append("\n")
                pending = []
            else:
                pending = []  # Tf, cm, rg, RG, w... y sus operandos: se ignoran
    return "".join(out)


def _extract_pdf_fallback(data: bytes) -> str:
    """Extractor basico de texto para PDFs simples (streams Flate + operadores Tj/TJ)."""
    chunks: List[str] = []
    for m in re.finditer(rb"stream(?:\r\n|\r|\n)(.*?)\s*endstream", data, re.DOTALL):
        raw = m.group(1)
        if raw.rstrip().endswith(b"~>"):  # ASCII85 (p. ej. reportlab)
            s85 = raw.strip()
            s85 = s85[2:] if s85.startswith(b"<~") else s85
            s85 = s85[:-2] if s85.endswith(b"~>") else s85
            try:
                raw = base64.a85decode(s85)
            except Exception:
                pass
        try:
            decomp = zlib.decompressobj()
            decompressed = decomp.decompress(raw, MAX_PDF_STREAM_BYTES + 1)
            if decomp.unconsumed_tail or len(decompressed) > MAX_PDF_STREAM_BYTES:
                continue
            raw = decompressed
        except Exception:
            if len(raw) > MAX_PDF_STREAM_BYTES:
                continue
        if b"BT" not in raw:
            continue
        for bt in re.finditer(rb"\bBT\b(.*?)\bET\b", raw, re.DOTALL):
            chunks.append(_pdf_text_block(bt.group(1)))
    # Cualquier renglon que aun contenga operadores PDF se descarta.
    return "\n".join(ln for ln in "\n".join(chunks).split("\n") if not _PDF_OPERATOR_RE.search(ln))


def _order_pdf_blocks(blocks: List[tuple], width: float) -> List[tuple]:
    """Orden natural de lectura: detecta paginas a dos columnas (izquierda, luego derecha)."""
    if not blocks or width <= 0:
        return blocks
    mid, tol = width / 2.0, width * 0.08
    left = [b for b in blocks if b[2] <= mid + tol and b[0] < mid - tol]
    right = [b for b in blocks if b[0] >= mid - tol and b[2] > mid + tol]
    if len(left) < 2 or len(right) < 2:
        return sorted(blocks, key=lambda b: (round(b[1] / 3.0), b[0]))
    ordered: List[tuple] = []
    band: List[tuple] = []

    def flush() -> None:
        ordered.extend(sorted([b for b in band if (b[0] + b[2]) / 2 <= mid], key=lambda b: (b[1], b[0])))
        ordered.extend(sorted([b for b in band if (b[0] + b[2]) / 2 > mid], key=lambda b: (b[1], b[0])))
        band.clear()

    for b in sorted(blocks, key=lambda b: (b[1], b[0])):
        full_width = b[0] < mid - tol and b[2] > mid + tol
        if full_width:
            flush()
            ordered.append(b)
        else:
            band.append(b)
    flush()
    return ordered


def _norm_header(s: str) -> str:
    return re.sub(r"\d+", "#", " ".join(s.lower().split()))[:80]


def _extract_pdf_pymupdf(data: bytes) -> Tuple[List[str], int, int]:
    """Devuelve (texto por pagina, numero de paginas, paginas que solo tienen imagenes)."""
    if fitz is None:
        return [], 0, 0
    pages_blocks: List[List[Tuple[str, bool]]] = []  # (texto, en franja de encabezado/pie)
    image_only = 0
    with fitz.open(stream=data, filetype="pdf") as doc:
        if getattr(doc, "needs_pass", False):
            try:
                doc.authenticate("")
            except Exception:
                pass
        n_pages = int(doc.page_count)
        for page in doc:
            try:
                raw_blocks = page.get_text("blocks", sort=True)
            except Exception:
                raw_blocks = []
            blocks = [b for b in raw_blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]
            ordered = _order_pdf_blocks(blocks, float(page.rect.width))
            height = float(page.rect.height) or 1.0
            texts = [(str(b[4]).strip(), b[3] <= height * 0.08 or b[1] >= height * 0.92) for b in ordered]
            if not texts:
                try:
                    if page.get_images(full=False):
                        image_only += 1
                except Exception:
                    pass
            pages_blocks.append(texts)
    # Encabezados / pies repetidos: solo bloques cortos situados en la franja superior o inferior.
    repeated: set = set()
    if len(pages_blocks) >= 3:
        cnt: Counter = Counter()
        for texts in pages_blocks:
            cnt.update({_norm_header(t) for t, edge in texts if edge and len(t) <= 120})
        threshold = max(3, int(0.5 * len(pages_blocks) + 0.5))
        repeated = {k for k, v in cnt.items() if v >= threshold and k.strip("# ")}
    out_pages = ["\n\n".join(t for t, edge in texts if not (edge and _norm_header(t) in repeated))
                 for texts in pages_blocks]
    return out_pages, n_pages, image_only


def _extract_pdf_pypdf(data: bytes) -> List[str]:
    if PdfReader is None:
        return []
    reader = PdfReader(io.BytesIO(data))
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            pass
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    return pages


def _pdf_best_text(data: bytes) -> Tuple[str, Dict[str, object]]:
    """Ejecuta los 3 motores y devuelve el texto mas legible junto con diagnosticos."""
    info: Dict[str, object] = {"pages": 0, "image_only": 0, "page_texts": None, "engine": ""}
    candidates: List[Tuple[str, str, Optional[List[str]]]] = []
    try:
        page_texts, n_pages, image_only = _extract_pdf_pymupdf(data)
        info["pages"], info["image_only"] = n_pages, image_only
        if page_texts:
            candidates.append(("pymupdf", "\n\n".join(page_texts), page_texts))
    except Exception:
        pass

    def good_enough() -> bool:
        if not candidates:
            return False
        r, t = _readable_stats(candidates[-1][1])
        return r >= 200 and t and r / t >= 0.7

    if not good_enough():
        try:
            pp = _extract_pdf_pypdf(data)
            if pp:
                candidates.append(("pypdf", "\n\n".join(pp), pp))
                if not info["pages"]:
                    info["pages"] = len(pp)
        except Exception:
            pass
    if not good_enough():
        try:
            candidates.append(("basico", _extract_pdf_fallback(data), None))
        except Exception:
            pass
    best = ("", "", None)  # type: Tuple[str, str, Optional[List[str]]]
    best_r = -1
    for cand in candidates:
        r, _ = _readable_stats(cand[1])
        if r > best_r:
            best, best_r = cand, r
    info["engine"], info["page_texts"] = best[0], best[2]
    return best[1], info


def _extract_pdf(data: bytes) -> str:
    """Texto crudo mas legible entre PyMuPDF, pypdf y el extractor basico (no lanza OCR)."""
    text, _ = _pdf_best_text(data)
    return text


def _pdf_ocr_reason(text: str, info: Dict[str, object]) -> Optional[str]:
    readable, total = _readable_stats(text)
    pages = int(info.get("pages") or 0)
    if readable < MIN_TEXT_CHARS:
        if total >= MIN_TEXT_CHARS:
            return "fuente_corrupta"
        if int(info.get("image_only") or 0) > 0 or total == 0:
            return "sin_capa_de_texto"
        return "texto_insuficiente"
    if total and (1 - readable / total) > 0.6 and readable < 400:
        return "fuente_corrupta"
    page_texts = info.get("page_texts")
    if pages >= 3 and isinstance(page_texts, list) and page_texts:
        text_pages = sum(1 for t in page_texts if _readable_stats(t)[0] >= 30)
        if text_pages / pages < 0.25:
            return "mayoria_escaneado"
    return None


def _extract_pdf_checked(data: bytes, filename: str) -> str:
    text, info = _pdf_best_text(data)
    reason = _pdf_ocr_reason(text, info)
    pages = int(info.get("pages") or 0) or get_pdf_page_count(data)
    if reason and pages >= 1:
        raise NeedsOCRRequiredError(page_count=pages, reason=reason, filename=filename)
    return text


# ---------------------------------------------------------------------------
# 5. EXTRACCION DE TEXTO: OFFICE / ODF / RTF / HTML
# ---------------------------------------------------------------------------
_BULLET_GLYPH_RE = re.compile(r"^\s*(?:[-–—•▪●◦■□➢➤►▶✓✔❖◆◇○‣⁃∙·*]|[\ue000-\uf8ff])\s*")


def _zip_read(zf: zipfile.ZipFile, name: str) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > MAX_ZIP_MEMBER_BYTES:
        raise ValueError("El documento contiene un componente demasiado grande para procesarse.")
    return zf.read(name)


def _xml_root(data: bytes) -> ET.Element:
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data[:4096]:
        raise ValueError("Documento XML no permitido (DTD/entidades).")
    return ET.fromstring(data)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _row_sentence(cells: List[str]) -> str:
    """Fila de tabla -> "celda1: celda2; celda3." (sin doble punto final)."""
    cells = [c.strip() for c in cells if c and c.strip()]
    if not cells:
        return ""
    cells[-1] = cells[-1].rstrip(" .;:")
    return ": ".join(cells[:2]) + ("; " + "; ".join(cells[2:]) if len(cells) > 2 else "") + "."


def _table_rows_clean(rows: List[List[str]]) -> List[List[str]]:
    """Quita la fila de encabezados de una tabla (celdas cortas tipo "Modelo | Descripcion")."""
    rows = [[" ".join((c or "").split()) for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if len(rows) >= 2:
        head = [c for c in rows[0] if c]
        body_long = any(len(c.split()) > 3 for r in rows[1:] for c in r)
        if head and body_long and all(len(c.split()) <= 3 and not c.endswith(".") for c in head):
            rows = rows[1:]
    return rows


def _short_bullet(t: str) -> bool:
    return len(t.split()) <= 7


def _format_slide(title: str, paras: List[str], tables: List[List[str]], notes: List[str]) -> List[str]:
    """
    Convierte una diapositiva en renglones aptos para el segmentador:
      # Titulo
      Titulo: vineta corta.
      Oracion larga de la vineta.
    """
    lines: List[str] = [""]
    title = " ".join((title or "").split()).strip(" :.-–—")
    head_ok = bool(title) and len(title) <= 85
    if head_ok:
        lines.append("# " + title)
    elif title:
        lines.append(_end_period(title))
    concept = title.replace(":", " –") if head_ok else ""
    for raw in paras:
        t = " ".join(_BULLET_GLYPH_RE.sub("", raw or "").split()).strip()
        if not t or (head_ok and t.strip(" .:").lower() == title.lower()):
            continue
        if concept and _short_bullet(t):
            lines.append(f"{concept}: {t.rstrip('.;:,')}.")
        else:
            lines.append(_end_period(t))
    for row in tables:
        cells = [" ".join(c.split()) for c in row if c and c.strip()]
        if not cells:
            continue
        if len(cells) == 1:
            lines.append(f"{concept}: {cells[0].rstrip('.')}." if concept else _end_period(cells[0]))
        else:
            lines.append(_row_sentence(cells))
    for raw in notes:
        t = " ".join((raw or "").split()).strip()
        if t:
            lines.append(_end_period(t))
    lines.append("")
    return lines


def _extract_docx(data: bytes) -> str:
    from docx import Document  # import perezoso

    doc = Document(io.BytesIO(data))
    parts: List[str] = []
    body = doc.element.body
    paragraphs = {p._p: p for p in doc.paragraphs}
    tables = {t._tbl: t for t in doc.tables}
    for child in body.iterchildren():
        if child in paragraphs:
            p = paragraphs[child]
            txt = p.text.strip()
            if not txt:
                parts.append("")
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style.lower().startswith(("heading", "título", "titulo", "title")):
                parts.append("")
                parts.append(txt)
            else:
                parts.append(txt)
        elif child in tables:
            for row in tables[child].rows:
                seen = set()
                cells: List[str] = []
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    ct = " ".join(cell.text.split())
                    if ct:
                        cells.append(ct)
                if cells:
                    parts.append(_row_sentence(cells))
    return "\n".join(parts)


def _pptx_shapes_in_order(shapes) -> list:
    def key(s):
        return (getattr(s, "top", None) or 0, getattr(s, "left", None) or 0)

    out = []
    try:
        items = sorted(list(shapes), key=key)
    except Exception:
        items = list(shapes)
    for shp in items:
        try:
            if hasattr(shp, "shapes") and getattr(shp, "shape_type", None) is not None and int(shp.shape_type) == 6:
                out.extend(_pptx_shapes_in_order(shp.shapes))  # MSO_SHAPE_TYPE.GROUP == 6
                continue
        except Exception:
            pass
        out.append(shp)
    return out


def _extract_pptx_lib(data: bytes) -> str:
    from pptx import Presentation  # type: ignore
    from pptx.enum.shapes import PP_PLACEHOLDER  # type: ignore

    skip_ph = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER}
    title_ph = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
    prs = Presentation(io.BytesIO(data))
    lines: List[str] = []
    for slide in prs.slides:
        title, title_id = "", None
        try:
            tshape = slide.shapes.title
            if tshape is not None and tshape.has_text_frame:
                title, title_id = tshape.text_frame.text.replace("\v", " "), tshape.shape_id
        except Exception:
            pass
        paras: List[str] = []
        tables: List[List[str]] = []
        for shp in _pptx_shapes_in_order(slide.shapes):
            try:
                if title_id is not None and shp.shape_id == title_id:
                    continue
                if getattr(shp, "is_placeholder", False):
                    pht = shp.placeholder_format.type
                    if pht in skip_ph:
                        continue
                    if pht in title_ph and not title and shp.has_text_frame:
                        title = shp.text_frame.text.replace("\v", " ")
                        continue
                if getattr(shp, "has_table", False) and shp.has_table:
                    tables.extend(_table_rows_clean(
                        [[c.text.replace("\v", " ") for c in row.cells] for row in shp.table.rows]))
                    continue
                if getattr(shp, "has_text_frame", False) and shp.has_text_frame:
                    for p in shp.text_frame.paragraphs:
                        t = "".join(r.text for r in p.runs) if p.runs else p.text
                        t = (t or p.text or "").replace("\v", " ").strip()
                        if t:
                            paras.append(t)
            except Exception:
                continue
        notes: List[str] = []
        try:
            if slide.has_notes_slide:
                ntf = slide.notes_slide.notes_text_frame
                if ntf is not None:
                    notes = [p.text.replace("\v", " ") for p in ntf.paragraphs if p.text.strip()]
        except Exception:
            pass
        lines.extend(_format_slide(title, paras, tables, notes))
    return "\n".join(lines)


_NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _pptx_xml_shape_texts(root: ET.Element) -> Tuple[str, List[str], List[List[str]]]:
    title, paras, tables = "", [], []  # type: str, List[str], List[List[str]]
    for sp in root.iter(f"{_NS_P}sp"):
        ph = sp.find(f"{_NS_P}nvSpPr/{_NS_P}nvPr/{_NS_P}ph")
        ph_type = ph.get("type", "body") if ph is not None else ""
        if ph_type in ("dt", "ftr", "sldNum", "sldImg", "hdr"):
            continue
        texts = []
        for p in sp.iter(f"{_NS_A}p"):
            t = "".join(x.text or "" for x in p.iter(f"{_NS_A}t")).strip()
            if t:
                texts.append(t)
        if ph_type in ("title", "ctrTitle") and not title:
            title = " ".join(texts)
        else:
            paras.extend(texts)
    for tbl in root.iter(f"{_NS_A}tbl"):
        rows = []
        for tr in tbl.iter(f"{_NS_A}tr"):
            row = []
            for tc in tr.iter(f"{_NS_A}tc"):
                row.append(" ".join("".join(x.text or "" for x in p.iter(f"{_NS_A}t")) for p in tc.iter(f"{_NS_A}p")).strip())
            rows.append(row)
        tables.extend(_table_rows_clean(rows))
    return title, paras, tables


def _extract_pptx_xml(data: bytes) -> str:
    lines: List[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        slides = sorted(
            (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)),  # type: ignore[union-attr]
        )
        for sname in slides:
            title, paras, tables = _pptx_xml_shape_texts(_xml_root(_zip_read(zf, sname)))
            notes: List[str] = []
            rels = sname.replace("ppt/slides/", "ppt/slides/_rels/") + ".rels"
            notes_name = None
            if rels in names:
                for rel in _xml_root(_zip_read(zf, rels)):
                    if str(rel.get("Type", "")).endswith("/notesSlide"):
                        target = rel.get("Target", "")
                        notes_name = os.path.normpath(os.path.join("ppt/slides", target)).replace("\\", "/")
            if notes_name and notes_name in names:
                _, notes, _ = _pptx_xml_shape_texts(_xml_root(_zip_read(zf, notes_name)))
            lines.extend(_format_slide(title, paras, tables, notes))
    return "\n".join(lines)


def _extract_pptx(data: bytes) -> str:
    text = ""
    try:
        text = _extract_pptx_lib(data)
    except Exception:
        text = ""
    if len(text.strip()) < MIN_TEXT_CHARS:
        try:
            alt = _extract_pptx_xml(data)
            if len(alt.strip()) > len(text.strip()):
                text = alt
        except Exception:
            pass
    return text


_ODF = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0",
}


def _odf_q(prefix: str, name: str) -> str:
    return "{%s}%s" % (_ODF[prefix], name)


def _odf_text(el: ET.Element) -> str:
    parts: List[str] = [el.text or ""]
    for child in el:
        name = _local(child.tag)
        if name == "s":
            parts.append(" " * int(child.get(_odf_q("text", "c"), "1") or 1))
        elif name in ("tab", "line-break"):
            parts.append(" ")
        elif name in ("note", "annotation", "tracked-changes"):
            pass
        else:
            parts.append(_odf_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _odf_table_rows(tbl: ET.Element) -> List[List[str]]:
    rows = []
    for tr in tbl.iter(_odf_q("table", "table-row")):
        cells = []
        for tc in tr:
            if _local(tc.tag) == "table-cell":
                cells.append(" ".join(_odf_text(p) for p in tc if _local(p.tag) in ("p", "h", "list")).strip())
        rows.append(cells)
    return _table_rows_clean(rows)


def _odf_paragraphs(el: ET.Element) -> List[str]:
    out: List[str] = []
    for node in el.iter():
        if _local(node.tag) in ("p", "h"):
            # evita duplicar parrafos anidados dentro de otros parrafos
            t = " ".join(_odf_text(node).split())
            if t:
                out.append(t)
    return out


def _extract_odp_root(root: ET.Element) -> str:
    lines: List[str] = []
    cls_attr = _odf_q("presentation", "class")
    for page in root.iter(_odf_q("draw", "page")):
        title, paras, tables, notes = "", [], [], []  # type: str, List[str], List[List[str]], List[str]

        def walk(el: ET.Element) -> None:
            nonlocal title
            for child in el:
                name = _local(child.tag)
                if name == "notes":
                    notes.extend(_odf_paragraphs(child))
                    continue
                if name == "frame":
                    cls = child.get(cls_attr, "")
                    if cls in ("page-number", "footer", "date-time", "header"):
                        continue
                    tbl = child.find(".//" + _odf_q("table", "table"))
                    if tbl is not None:
                        tables.extend(_odf_table_rows(tbl))
                        continue
                    texts = _odf_paragraphs(child)
                    if cls == "title" and not title:
                        title = " ".join(texts)
                    else:
                        paras.extend(texts)
                    continue
                if name in ("g", "custom-shape", "rect", "ellipse"):
                    if name == "g":
                        walk(child)
                    else:
                        paras.extend(_odf_paragraphs(child))
                    continue

        walk(page)
        lines.extend(_format_slide(title, paras, tables, notes))
    return "\n".join(lines)


def _extract_odt_root(root: ET.Element) -> str:
    lines: List[str] = []

    def walk(el: ET.Element) -> None:
        for child in el:
            name = _local(child.tag)
            if name == "h":
                t = " ".join(_odf_text(child).split())
                if t:
                    lines.extend(["", "# " + t if len(t) <= 85 else _end_period(t)])
            elif name == "p":
                t = " ".join(_odf_text(child).split())
                lines.append(t)
            elif name == "list":
                for item in child.iter(_odf_q("text", "list-item")):
                    for p in item:
                        if _local(p.tag) in ("p", "h"):
                            t = " ".join(_odf_text(p).split())
                            if t:
                                lines.append("- " + t)
            elif name == "table":
                for row in _odf_table_rows(child):
                    cells = [c for c in row if c]
                    if cells:
                        lines.append(_row_sentence(cells))
            elif name in ("section", "text", "body", "index-body", "table-of-content"):
                walk(child)

    body = root.find(_odf_q("office", "body"))
    walk(body if body is not None else root)
    return "\n".join(lines)


def _extract_odf(data: bytes, kind: str = "") -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        root = _xml_root(_zip_read(zf, "content.xml"))
        if not kind:
            mime = ""
            if "mimetype" in zf.namelist():
                mime = _zip_read(zf, "mimetype").decode("ascii", "ignore")
            kind = "odp" if "presentation" in mime or root.find(".//" + _odf_q("draw", "page")) is not None else "odt"
    return _extract_odp_root(root) if kind == "odp" else _extract_odt_root(root)


_RTF_DESTINATIONS = frozenset(
    """aftncn aftnsep aftnsepc annotation atnauthor atndate atnicn atnid atnparent atnref atntime atrfend atrfstart
    author background bkmkend bkmkstart blipuid buptim category colorschememapping colortbl comment company
    creatim datafield datastore defchp defpap do doccomm docvar dptxbxtext ebcend ebcstart factoidname falt fchars
    ffdeftext ffentrymcr ffexitmcr ffformat ffhelptext ffl ffname ffstattext fldinst fldtype fname fontemb fontfile
    fonttbl footer footerf footerl footerr footnote formfield ftncn ftnsep ftnsepc g generator gridtbl header headerf
    headerl headerr hl hlfr hlinkbase hlloc hlsrc hsv htmltag info keycode keywords latentstyles lchars levelnumbers
    leveltext lfolevel linkval list listlevel listname listoverride listoverridetable listpicture liststylename
    listtable listtext lsdlockedexcept macc maccPr mailmerge maln malnScr manager margPr mbar mbarPr mbaseJc mbegChr
    mborderBox mborderBoxPr mbox mboxPr mchr mcount mctrlPr md mdeg mdegHide mden mdiff mdPr me mendChr meqArr
    meqArrPr mf mfName mfPr mfunc mfuncPr mgroupChr mgroupChrPr mgrow mhideBot mhideLeft mhideRight mhideTop
    mhtmltag mlim mlimloc mlimlow mlimlowPr mlimupp mlimuppPr mm mmaddfieldname mmath mmathPict mmathPr mmaxdist
    mmc mmcJc mmconnectstr mmconnectstrdata mmcPr mmcs mmdatasource mmheadersource mmmailsubject mmodso
    mmodsofilter mmodsofldmpdata mmodsomappedname mmodsoname mmodsorecipdata mmodsosort mmodsosrc mmodsotable
    mmodsoudl mmodsoudldata mmodsouniquetag mmPr mmquery mmr mnary mnaryPr mnoBreak mnum mobjDist moMath
    moMathPara moMathParaPr mopEmu mphant mphantPr mplcHide mpos mr mrad mradPr mrPr msepChr mshow mshp msPre
    msPrePr msSub msSubPr msSubSup msSubSupPr msSup msSupPr mstrikeBLTR mstrikeH mstrikeTLBR mstrikeV msub
    msubHide msup msupHide mtransp mtype mvertJc mvfmf mvfml mvtof mvtol mzeroAsc mzeroDesc mzeroWid nesttableprops
    nextfile nonesttables objalias objclass objdata object objname objsect objtime oldcprops oldpprops oldsprops
    oldtprops oleclsid operator panose password passwordhash pgp pgptbl picprop pict pn pnseclvl pntext pntxta
    pntxtb printim private propname protend protstart protusertbl pxe result revtbl revtim rsidtbl rxe shp shpgrp
    shpinst shppict shprslt shptxt sn sp staticval stylesheet subject sv svb tc template themedata title txe ud upr
    userprops wgrffmtfilter windowcaption writereservation writereservhash xe xform xmlattrname xmlattrvalue
    xmlclose xmlname xmlnstbl xmlopen""".split()
)
_RTF_SPECIAL = {
    "par": "\n", "sect": "\n\n", "page": "\n\n", "line": "\n", "tab": " ", "emdash": "—", "endash": "–",
    "emspace": " ", "enspace": " ", "qmspace": " ", "bullet": "•", "lquote": "‘", "rquote": "’",
    "ldblquote": "“", "rdblquote": "”", "row": "\n", "cell": "; ", "nestcell": "; ",
}
_RTF_TOKEN_RE = re.compile(
    r"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([\r\n]+)|([^\\{}\r\n]+)"
)


def _extract_rtf(data: bytes) -> str:
    """Convierte RTF a texto plano (grupos de control fuera, escapes \\'xx y \\uN decodificados)."""
    src = data.decode("latin-1")
    codepage = "cp1252"
    m = re.search(r"\\ansicpg(\d+)", src[:4096])
    if m:
        cand = f"cp{m.group(1)}"
        try:
            "".encode(cand)
            codepage = cand
        except LookupError:
            pass
    stack: List[Tuple[int, bool, bool]] = []
    bold = False
    para = {"start": 0, "nonbold": False, "bold": False}
    ignorable, ucskip, curskip = False, 1, 0
    out: List[str] = []
    pending = bytearray()

    def emit(t: str) -> None:
        if t.strip():
            para["bold" if bold else "nonbold"] = True
        out.append(t)

    def end_paragraph(sep: str) -> None:
        # Parrafo corto totalmente en negritas y sin punto final -> encabezado "# Titulo"
        text = "".join(out[para["start"]:]).strip()
        if (para["bold"] and not para["nonbold"] and text and len(text.split()) <= 8
                and len(text) <= 85 and text[-1:] not in ".!?:;"):
            del out[para["start"]:]
            out.append("\n\n# " + text + "\n")
        out.append(sep)
        para.update(start=len(out), nonbold=False, bold=False)

    def flush_bytes() -> None:
        if pending:
            emit(pending.decode(codepage, errors="replace").replace("\ufffd", ""))
            pending.clear()

    for tok in _RTF_TOKEN_RE.finditer(src):
        word, arg, hexv, char, brace, _nl, plain = tok.groups()
        if hexv is not None:
            if curskip > 0:
                curskip -= 1
            elif not ignorable:
                pending.append(int(hexv, 16))
            continue
        flush_bytes()
        if brace:
            curskip = 0
            if brace == "{":
                stack.append((ucskip, ignorable, bold))
            elif stack:
                ucskip, ignorable, bold = stack.pop()
        elif char is not None:
            curskip = 0
            if char == "*":
                ignorable = True
            elif ignorable:
                pass
            elif char == "~":
                out.append(" ")
            elif char in "{}\\":
                out.append(char)
            elif char == "_":
                out.append("-")
            elif char in "\r\n":
                end_paragraph("\n")  # "\<salto>" equivale a \par
        elif word is not None:
            curskip = 0
            if word in _RTF_DESTINATIONS:
                ignorable = True
            elif ignorable:
                pass
            elif word == "b":
                bold = arg != "0"
            elif word == "plain":
                bold = False
            elif word in ("par", "sect", "page"):
                end_paragraph(_RTF_SPECIAL[word])
            elif word in _RTF_SPECIAL:
                out.append(_RTF_SPECIAL[word])
            elif word == "uc":
                ucskip = int(arg or 1)
            elif word == "u":
                c = int(arg or 0)
                if c < 0:
                    c += 0x10000
                try:
                    emit(chr(c))
                except ValueError:
                    pass
                curskip = ucskip
        elif plain is not None:
            if curskip > 0:
                skip = min(curskip, len(plain))
                plain = plain[skip:]
                curskip -= skip
            if not ignorable and plain:
                emit(plain)
    flush_bytes()
    end_paragraph("")
    return "".join(out)


class _HTMLTextExtractor(HTMLParser):
    _SKIP = {"script", "style", "head", "noscript", "template", "svg", "math", "iframe", "object", "canvas", "nav"}
    _BLOCK = {"p", "div", "section", "article", "header", "footer", "main", "aside", "blockquote", "pre", "ul", "ol",
              "table", "tr", "dl", "dt", "dd", "figure", "figcaption", "hr", "br", "form", "fieldset", "address"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):  # noqa: D401
        tag = tag.lower()
        if tag in self._SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.parts.append("\n\n# ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in ("td", "th"):
            self.parts.append(" ")
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in ("br", "hr") and not self.skip:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self._SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(";")
        elif tag == "tr":
            self.parts.append("\n")
        elif tag in self._BLOCK or tag == "li":
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data.replace("\n", " "))


def _extract_html(data: bytes) -> str:
    src = _decode_text_bytes(data)
    m = re.search(r"<body\b", src, re.IGNORECASE)
    parser = _HTMLTextExtractor()
    try:
        parser.feed(src[m.start():] if m else src)
        parser.close()
        text = "".join(parser.parts)
    except Exception:
        text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", src)
        text = _html.unescape(re.sub(r"(?s)<[^>]+>", "\n", text))
    lines = []
    for ln in text.split("\n"):
        ln = " ".join(ln.split()).strip(" ;")
        lines.append(ln)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 6. DETECCION DE FORMATO + API DE EXTRACCION
# ---------------------------------------------------------------------------
_EXT_KIND = {
    ".pdf": "pdf",
    ".pptx": "pptx", ".ppsx": "pptx", ".pptm": "pptx", ".potx": "pptx", ".ppsm": "pptx",
    ".odp": "odp", ".otp": "odp",
    ".odt": "odt", ".ott": "odt",
    ".docx": "docx", ".docm": "docx", ".dotx": "docx",
    ".rtf": "rtf",
    ".html": "html", ".htm": "html", ".xhtml": "html",
    ".txt": "txt", ".md": "txt", ".markdown": "txt", ".text": "txt", ".csv": "txt",
}
_ZIP_KINDS = {"pptx", "odp", "odt", "docx"}


def _sniff_zip(data: bytes) -> Optional[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            if any(n.startswith("ppt/") for n in names):
                return "pptx"
            if any(n.startswith("word/") for n in names):
                return "docx"
            if "content.xml" in names:
                mime = _zip_read(zf, "mimetype").decode("ascii", "ignore") if "mimetype" in names else ""
                if "presentation" in mime:
                    return "odp"
                if "text" in mime:
                    return "odt"
                return "odf"
            if any(n.startswith("xl/") for n in names):
                return "xlsx"
    except zipfile.BadZipFile:
        return None
    except Exception:
        return None
    return None


def _detect_kind(file_bytes: bytes, name: str) -> str:
    ext = os.path.splitext(name)[1]
    head = file_bytes[:2048]
    if file_bytes[:5] == b"%PDF-" or ext == ".pdf":
        return "pdf"
    is_zip = file_bytes[:2] == b"PK"
    kind = _EXT_KIND.get(ext)
    if kind in _ZIP_KINDS:
        if is_zip:
            sniffed = _sniff_zip(file_bytes)
            if sniffed in _ZIP_KINDS:
                return sniffed  # p. ej. un .docx que en realidad es una presentacion
            if sniffed == "odf":
                return kind if kind in ("odp", "odt") else "odf"
        return kind
    if kind:
        if kind == "txt" and head.lstrip()[:5] == b"{\\rtf":
            return "rtf"
        return kind
    # Sin extension clara: inspecciona el contenido.
    if is_zip:
        sniffed = _sniff_zip(file_bytes)
        if sniffed in _ZIP_KINDS or sniffed == "odf":
            return sniffed  # type: ignore[return-value]
        if sniffed == "xlsx":
            raise ValueError(UNSUPPORTED_FORMAT_MSG)
        return "docx"  # comportamiento historico: ZIP desconocido -> intento Word
    if head.lstrip()[:5] == b"{\\rtf":
        return "rtf"
    if file_bytes[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError(
            "Formato antiguo de Office (.doc/.ppt) no compatible. Guárdalo como .docx o .pptx y vuelve a subirlo."
        )
    low = head.lower()
    if b"<html" in low or b"<!doctype html" in low or (b"<body" in low and b"</" in low):
        return "html"
    return "txt"


def extract_study_text(file_bytes: bytes, filename: str) -> str:
    """
    Extrae y limpia el texto de .pdf, .pptx/.ppsx, .odp, .odt, .docx, .rtf, .html/.htm, .txt o .md.

    Para PDFs sin capa de texto legible (escaneados o con fuente cifrada) lanza
    NeedsOCRRequiredError (subclase de ValueError) con page_count, reason y filename.
    """
    name = (filename or "").lower().strip()
    data = file_bytes or b""
    kind = _detect_kind(data, name)
    if kind == "pdf":
        raw = _extract_pdf_checked(data, filename or "documento.pdf")
    elif kind == "pptx":
        raw = _extract_pptx(data)
    elif kind in ("odp", "odt", "odf"):
        raw = _extract_odf(data, "" if kind == "odf" else kind)
    elif kind == "docx":
        raw = _extract_docx(data)
    elif kind == "rtf":
        raw = _extract_rtf(data)
    elif kind == "html":
        raw = _extract_html(data)
    elif kind == "txt":
        if data.count(b"\x00") > max(16, len(data) // 50) and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValueError(UNSUPPORTED_FORMAT_MSG)
        raw = _decode_text_bytes(data)
    else:  # pragma: no cover
        raise ValueError(UNSUPPORTED_FORMAT_MSG)
    return _clean_extracted_text(_filter_readable_text(_clean_extracted_text(raw)))


# ---------------------------------------------------------------------------
# 7. MOTOR HEURISTICO MULTILINGUE
# ---------------------------------------------------------------------------
_GENERIC_DISTRACTORS = [
    "Es un procedimiento administrativo ajeno al tema que no interviene en el proceso descrito.",
    "Se refiere unicamente a una herramienta decorativa sin efecto sobre los resultados.",
    "Describe una caracteristica opuesta a la planteada en el documento.",
    "Representa un concepto sin relacion con el contenido estudiado.",
]
_FOCUS_KEYWORDS = {
    "definiciones": re.compile(r"\b(define|definici[oó]n|denomina|concepto|es un|es una|is defined|is called|refers to|d[ée]fini|chiamat|definid)\w*", re.I),
    "conceptos": re.compile(r"\b(define|definici[oó]n|denomina|concepto|es un|es una|is defined|is called|refers to|d[ée]fini|chiamat|definid)\w*", re.I),
    "procesos": re.compile(r"\b(paso|etapa|proceso|fase|procedimiento|primero|luego|despu[eé]s|consiste|step|stage|process|phase|first|then|[ée]tape|processus|schritt|prozess|passo|processo)\w*", re.I),
    "causas": re.compile(_CAUSAL_RE.pattern, re.I),
    "aplicacion": re.compile(r"\b(aplica|ejemplo|uso|utiliza|sirve|permite|pr[aá]ctic|appl|example|used|exemple|utilis|beispiel|anwend|esempio|exemplo)\w*", re.I),
    "aplicaciones": re.compile(r"\b(aplica|ejemplo|uso|utiliza|sirve|permite|pr[aá]ctic|appl|example|used|exemple|utilis|beispiel|anwend|esempio|exemplo)\w*", re.I),
    "formulas": re.compile(r"[=+\-*/^]|\b(f[oó]rmula|ecuaci[oó]n|c[aá]lculo|ley|formula|equation|law|gleichung|equazione|equa[çc][aã]o)\b", re.I),
}

_TEMPLATES: Dict[str, Dict[str, object]] = {
    "es": {
        "mc_def": [
            "Según el documento sobre {topic}, ¿qué afirmación describe correctamente a «{concept}»?",
            "¿Cuál es la función o característica principal de «{concept}»?",
            "De acuerdo con el material de estudio, ¿cuál de las siguientes opciones corresponde a «{concept}»?",
            "En el tema «{topic}», ¿qué se establece acerca de «{concept}»?",
        ],
        "mc_sent": [
            "Según el documento sobre {topic}, ¿qué afirmación es correcta respecto a «{concept}»?",
            "De acuerdo con el material, ¿cuál de las siguientes ideas se relaciona con «{concept}»?",
            "En el tema «{topic}», ¿qué enunciado es correcto específicamente sobre «{concept}»?",
        ],
        "tf": "Verdadero o falso (según el documento sobre {topic}): {stmt}",
        "open": [
            "Desarrolla con tus propias palabras el tema «{topic}»: explica sus conceptos principales y por qué son importantes.",
            "Explica qué es «{c1}», cómo se relaciona con «{c2}» y cuál es su importancia dentro de «{topic}».",
            "Analiza el papel de «{c1}» en el tema «{topic}» y argumenta una situación en la que su comprensión sea indispensable.",
        ],
        "subs": [
            "a) Define con tus palabras el concepto de {c1}.",
            "b) Explica cómo se relaciona con {c2}.",
            "c) Proporciona un ejemplo o aplicación práctica vista en el tema.",
        ],
        "guide": "Guía de calificación: ",
        "generic": _GENERIC_DISTRACTORS,
    },
    "en": {
        "mc_def": [
            "According to the document on {topic}, which statement correctly describes “{concept}”?",
            "What is the main function or characteristic of “{concept}”?",
            "According to the study material, which of the following options corresponds to “{concept}”?",
            "In the topic “{topic}”, what is stated about “{concept}”?",
        ],
        "mc_sent": [
            "According to the document on {topic}, which statement is correct regarding “{concept}”?",
            "According to the material, which of the following ideas relates to “{concept}”?",
            "In the topic “{topic}”, which statement is specifically correct about “{concept}”?",
        ],
        "tf": "True or false (according to the document on {topic}): {stmt}",
        "open": [
            "Explain in your own words the topic “{topic}”: describe its main concepts and why they are important.",
            "Explain what “{c1}” is, how it relates to “{c2}” and why it matters within “{topic}”.",
            "Analyze the role of “{c1}” in the topic “{topic}” and argue a situation in which understanding it is essential.",
        ],
        "subs": [
            "a) Define the concept of {c1} in your own words.",
            "b) Explain how it relates to {c2}.",
            "c) Provide an example or practical application seen in the topic.",
        ],
        "guide": "Grading guide: ",
        "generic": [
            "It is an administrative procedure unrelated to the topic that plays no role in the described process.",
            "It refers only to a decorative tool with no effect on the results.",
            "It describes a characteristic opposite to the one stated in the document.",
            "It represents a concept unrelated to the studied content.",
        ],
    },
    "fr": {
        "mc_def": [
            "Selon le document sur {topic}, quelle affirmation décrit correctement « {concept} » ?",
            "Quelle est la fonction ou la caractéristique principale de « {concept} » ?",
            "D'après le support d'étude, laquelle des options suivantes correspond à « {concept} » ?",
            "Dans le thème « {topic} », qu'est-ce qui est établi au sujet de « {concept} » ?",
        ],
        "mc_sent": [
            "Selon le document sur {topic}, quelle affirmation est correcte concernant « {concept} » ?",
            "D'après le support, laquelle des idées suivantes se rapporte à « {concept} » ?",
            "Dans le thème « {topic} », quel énoncé est correct précisément à propos de « {concept} » ?",
        ],
        "tf": "Vrai ou faux (selon le document sur {topic}) : {stmt}",
        "open": [
            "Développez avec vos propres mots le thème « {topic} » : expliquez ses concepts principaux et pourquoi ils sont importants.",
            "Expliquez ce qu'est « {c1} », son lien avec « {c2} » et son importance dans « {topic} ».",
            "Analysez le rôle de « {c1} » dans le thème « {topic} » et argumentez une situation où sa compréhension est indispensable.",
        ],
        "subs": [
            "a) Définissez avec vos mots le concept de {c1}.",
            "b) Expliquez son lien avec {c2}.",
            "c) Donnez un exemple ou une application pratique vue dans le thème.",
        ],
        "guide": "Guide de correction : ",
        "generic": [
            "C'est une procédure administrative étrangère au thème qui n'intervient pas dans le processus décrit.",
            "Cela désigne uniquement un outil décoratif sans effet sur les résultats.",
            "Cela décrit une caractéristique opposée à celle présentée dans le document.",
            "Cela représente un concept sans rapport avec le contenu étudié.",
        ],
    },
    "pt": {
        "mc_def": [
            "Segundo o documento sobre {topic}, qual afirmação descreve corretamente «{concept}»?",
            "Qual é a função ou característica principal de «{concept}»?",
            "De acordo com o material de estudo, qual das seguintes opções corresponde a «{concept}»?",
            "No tema «{topic}», o que se estabelece sobre «{concept}»?",
        ],
        "mc_sent": [
            "Segundo o documento sobre {topic}, qual afirmação é correta em relação a «{concept}»?",
            "De acordo com o material, qual das seguintes ideias se relaciona com «{concept}»?",
            "No tema «{topic}», qual enunciado é correto especificamente sobre «{concept}»?",
        ],
        "tf": "Verdadeiro ou falso (segundo o documento sobre {topic}): {stmt}",
        "open": [
            "Desenvolva com suas próprias palavras o tema «{topic}»: explique seus conceitos principais e por que são importantes.",
            "Explique o que é «{c1}», como se relaciona com «{c2}» e qual é sua importância dentro de «{topic}».",
            "Analise o papel de «{c1}» no tema «{topic}» e argumente uma situação em que sua compreensão seja indispensável.",
        ],
        "subs": [
            "a) Defina com suas palavras o conceito de {c1}.",
            "b) Explique como se relaciona com {c2}.",
            "c) Apresente um exemplo ou aplicação prática vista no tema.",
        ],
        "guide": "Guia de correção: ",
        "generic": [
            "É um procedimento administrativo alheio ao tema que não intervém no processo descrito.",
            "Refere-se apenas a uma ferramenta decorativa sem efeito sobre os resultados.",
            "Descreve uma característica oposta à apresentada no documento.",
            "Representa um conceito sem relação com o conteúdo estudado.",
        ],
    },
    "de": {
        "mc_def": [
            "Welche Aussage beschreibt laut dem Dokument über {topic} „{concept}“ korrekt?",
            "Was ist die Hauptfunktion oder das Hauptmerkmal von „{concept}“?",
            "Welche der folgenden Optionen entspricht laut dem Lernmaterial „{concept}“?",
            "Was wird im Thema „{topic}“ über „{concept}“ festgehalten?",
        ],
        "mc_sent": [
            "Welche Aussage ist laut dem Dokument über {topic} in Bezug auf „{concept}“ richtig?",
            "Welche der folgenden Ideen hängt laut dem Material mit „{concept}“ zusammen?",
            "Welche Aussage ist im Thema „{topic}“ speziell über „{concept}“ richtig?",
        ],
        "tf": "Richtig oder falsch (laut dem Dokument über {topic}): {stmt}",
        "open": [
            "Erläutern Sie mit eigenen Worten das Thema „{topic}“: Erklären Sie die wichtigsten Begriffe und warum sie wichtig sind.",
            "Erklären Sie, was „{c1}“ ist, wie es mit „{c2}“ zusammenhängt und welche Bedeutung es für „{topic}“ hat.",
            "Analysieren Sie die Rolle von „{c1}“ im Thema „{topic}“ und begründen Sie eine Situation, in der sein Verständnis unverzichtbar ist.",
        ],
        "subs": [
            "a) Definieren Sie den Begriff {c1} mit eigenen Worten.",
            "b) Erklären Sie den Zusammenhang mit {c2}.",
            "c) Nennen Sie ein Beispiel oder eine praktische Anwendung aus dem Thema.",
        ],
        "guide": "Bewertungshinweis: ",
        "generic": [
            "Es ist ein themenfremdes Verwaltungsverfahren, das im beschriebenen Prozess keine Rolle spielt.",
            "Es bezeichnet lediglich ein dekoratives Werkzeug ohne Einfluss auf die Ergebnisse.",
            "Es beschreibt eine Eigenschaft, die der im Dokument dargestellten entgegengesetzt ist.",
            "Es stellt einen Begriff ohne Bezug zum behandelten Inhalt dar.",
        ],
    },
    "it": {
        "mc_def": [
            "Secondo il documento su {topic}, quale affermazione descrive correttamente «{concept}»?",
            "Qual è la funzione o caratteristica principale di «{concept}»?",
            "In base al materiale di studio, quale delle seguenti opzioni corrisponde a «{concept}»?",
            "Nel tema «{topic}», che cosa si afferma riguardo a «{concept}»?",
        ],
        "mc_sent": [
            "Secondo il documento su {topic}, quale affermazione è corretta riguardo a «{concept}»?",
            "In base al materiale, quale delle seguenti idee è collegata a «{concept}»?",
            "Nel tema «{topic}», quale enunciato è corretto specificamente su «{concept}»?",
        ],
        "tf": "Vero o falso (secondo il documento su {topic}): {stmt}",
        "open": [
            "Sviluppa con parole tue il tema «{topic}»: spiega i suoi concetti principali e perché sono importanti.",
            "Spiega che cos'è «{c1}», come si collega a «{c2}» e qual è la sua importanza all'interno di «{topic}».",
            "Analizza il ruolo di «{c1}» nel tema «{topic}» e argomenta una situazione in cui la sua comprensione sia indispensabile.",
        ],
        "subs": [
            "a) Definisci con parole tue il concetto di {c1}.",
            "b) Spiega come si collega a {c2}.",
            "c) Fornisci un esempio o un'applicazione pratica vista nel tema.",
        ],
        "guide": "Guida alla valutazione: ",
        "generic": [
            "È una procedura amministrativa estranea al tema che non interviene nel processo descritto.",
            "Si riferisce solo a uno strumento decorativo senza effetto sui risultati.",
            "Descrive una caratteristica opposta a quella presentata nel documento.",
            "Rappresenta un concetto senza relazione con il contenuto studiato.",
        ],
    },
}


def _cap(s: str) -> str:
    s = s.strip()
    return s[:1].upper() + s[1:] if s else s


def _shorten(s: str, limit: int) -> str:
    s = " ".join(s.split())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    # intenta cortar en puntuacion o espacio
    idx = max(cut.rfind(", "), cut.rfind("; "), cut.rfind(" "))
    return (cut[: idx if idx > limit // 2 else limit]).rstrip(" ,;:") + "…"


def _end_period(s: str) -> str:
    s = s.strip()
    return s if s[-1:] in ".!?…。！？" else s + "."


def _looks_like_heading(line: str, nxt: str) -> Optional[str]:
    s = line.strip()
    if not s or len(s) > 90:
        return None
    if s.startswith("#"):
        return s.lstrip("# ").strip() or None
    if re.match(r"^(?:cap[ií]tulo|unidad|tema|secci[oó]n|m[oó]dulo|chapter|unit|section|module|chapitre|kapitel|capitolo|cap[ií]tulo)\s+[\dIVXivx]+\b", s, re.I):
        return re.sub(r"[:.\s]+$", "", s)
    words = s.split()
    if len(words) > 10 or s[-1] in ".,;?!。！？":
        return None
    if nxt and nxt[:1].islower():
        return None  # renglon cortado, no encabezado
    numbered = re.match(r"^(\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)])\s+\S", s)
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return None
    if s.upper() == s and len(letters) >= 4 and any(c.isupper() for c in letters):
        return _cap(s.lower()) if len(words) > 1 or len(s) > 3 else s
    if numbered:
        rest = re.sub(r"^(\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)])\s+", "", s).strip(": ")
        rest_words = rest.split()
        has_sentence_form = bool(
            _VERB_RE.match(rest)
            or any(r.match(rest) for r in _VERB_RE_BY_LANG.values())
            or _COLON_RE.match(rest)
            or _HEADING_VERB_RE.search(rest)
            or _CAUSAL_RE.search(rest)
            or "," in rest
            or ";" in rest
        )
        if rest and not has_sentence_form and len(rest_words) <= 7:
            is_hierarchical = bool(re.match(r"^(?:\d+\.\d+|[IVXivx]+[.)])", s))
            sig_rest = [w for w in rest_words if len(w) > 3]
            is_title_like = bool(sig_rest and sum(1 for w in sig_rest if w[0].isupper()) / len(sig_rest) >= 0.6)
            if is_hierarchical or is_title_like:
                return rest
        return None
    if s.endswith(":") and len(words) <= 8 and not _HEADING_VERB_RE.search(s):
        return s.rstrip(":")
    sig = [w for w in words if len(w) > 3]
    if sig and len(words) <= 8 and sum(1 for w in sig if w[0].isupper()) / len(sig) >= 0.75 and not _HEADING_VERB_RE.search(s):
        return s
    return None


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[\"“«¿¡(\d]|[^\W\d_])")
_CJK_SPLIT_RE = re.compile(r"(?<=[。！？])")


def _split_sentences(text: str) -> List[str]:
    text = re.sub(
        r"\b(Dr|Dra|Ing|Lic|Sr|Sra|Mr|Mrs|Ms|Prof|etc|p\. ej|ej|e\.g|i\.e|fig|Fig|pág|vs|aprox|approx|z\.B|bzw|ecc)\.",
        lambda m: m.group(0).replace(".", "§"), text,
    )
    raw_parts = _SENT_SPLIT_RE.split(text)
    parts: List[str] = []
    for p in raw_parts:
        # Solo es inicio de oracion si la siguiente letra no es minuscula (escrituras con mayusculas).
        if parts and p[:1].isalpha() and p[:1].islower():
            parts[-1] = parts[-1] + " " + p
        else:
            parts.append(p)
    out = []
    for p in parts:
        for q in _CJK_SPLIT_RE.split(p):
            q = q.replace("§", ".").strip()
            if q:
                out.append(q)
    return out


def _standalone_title(lines: List[str], i: int) -> bool:
    """Renglon corto aislado entre lineas en blanco y sin puntuacion final: titulo (cualquier idioma)."""
    s = lines[i].strip()
    if not s or len(s) > 70 or s[-1] in ".,;:!?。！？…" or s[:1] in "-•*·▪●◦":
        return False
    if i > 0 and lines[i - 1].strip():
        return False
    if len(s.split()) > 8 or _HEADING_VERB_RE.search(s) or re.match(r"^\d+[.)]\s", s):
        return False
    nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
    if nxt:
        # titulo corto pegado a la primera oracion ("Química general" + "El átomo es ...")
        nxt_body = re.sub(r"^\s*(?:[-•*·▪●◦])\s+", "", nxt)
        if not (len(s.split()) <= 6 and _text_len(s) < 50 and nxt_body[:1].isupper()
                and _text_len(nxt_body) >= 25 and nxt_body[-1:] in ".!?。！？"):
            return False
    return any(c.isalpha() for c in s)


MAX_SENTENCE_CHARS = 420
_SPLIT_CHUNK_CHARS = 380


def _split_long_sentence(s: str) -> List[str]:
    """Parte una oracion > 420 caracteres por ';', ':' o ',' (o espacios) en trozos legibles <= 380."""
    if len(s) <= MAX_SENTENCE_CHARS:
        return [s]
    pieces = [p.strip() for p in re.split(r"(?<=[;:])\s+|\n+", s) if p.strip()]
    out: List[str] = []
    for piece in pieces:
        while len(piece) > _SPLIT_CHUNK_CHARS:
            cut = piece.rfind(", ", 0, _SPLIT_CHUNK_CHARS)
            if cut < _SPLIT_CHUNK_CHARS // 3:
                cut = piece.rfind(" ", 0, _SPLIT_CHUNK_CHARS)
            if cut <= 0:
                cut = _SPLIT_CHUNK_CHARS
            out.append(piece[:cut].strip())
            piece = piece[cut:].lstrip(" ,")
        if piece:
            out.append(piece)
    chunks: List[str] = []
    for p in out:  # agrupa trozos pequenos consecutivos sin superar el limite
        if chunks and len(chunks[-1]) + 1 + len(p) <= _SPLIT_CHUNK_CHARS:
            chunks[-1] = chunks[-1] + " " + p
        else:
            chunks.append(p)
    return [_end_period(_cap(c.rstrip(" ,;:"))) for c in chunks if c.strip(" ,;:")]


def _segment(text: str, fallback_topic: str) -> List[Dict[str, object]]:
    """Divide el texto en secciones [{title, sentences}]."""
    lines = text.split("\n")
    sections: List[Dict[str, object]] = []
    cur_title = fallback_topic
    has_heading = False
    buf: List[str] = []

    def keep(s: str) -> bool:
        n = _text_len(s)
        return n >= 25 or (n >= 16 and bool(_COLON_RE.match(s)))

    def flush() -> None:
        nonlocal buf
        body = " ".join(buf).strip()
        buf = []
        if not body:
            return
        sents = [p for s in _split_sentences(body) for p in _split_long_sentence(s) if keep(p)]
        if sents:
            sections.append({"title": cur_title, "sentences": sents})

    for i, line in enumerate(lines):
        nxt = ""
        for j in range(i + 1, min(i + 3, len(lines))):
            if lines[j].strip():
                nxt = lines[j].strip()
                break
        head = _looks_like_heading(line, nxt) if line.strip() else None
        if not head and line.strip() and _standalone_title(lines, i):
            head = line.strip()
        if head:
            flush()
            cur_title = _shorten(head, 70)
            has_heading = True
        elif not line.strip():
            # linea en blanco: separa parrafos, asegura punto final
            if buf and buf[-1] and buf[-1][-1:] not in ".!?:;。！？":
                buf[-1] = buf[-1] + "."
        else:
            # lista con viñetas o numerada: conserva el contenido de la oración al quitar el marcador
            raw_line = line.strip()
            item = re.sub(r"^\s*(?:[-•*·▪●◦]|\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)]|[a-z][.)])\s+", "", raw_line)
            if item != raw_line:
                if buf and buf[-1] and buf[-1][-1:] not in ".!?:;。！？":
                    buf[-1] = buf[-1] + "."
                # vineta corta bajo un encabezado real (diapositivas): "Titulo: vineta."
                if (has_heading and item and _short_bullet(item) and ":" not in item
                        and _dominant_script(item) not in _CJK_SCRIPTS):
                    item = f"{cur_title.replace(':', ' –')}: {item.rstrip('.;:,')}"
                if item and item[-1] not in ".!?。！？":
                    item += "."
            # renglon sin punto final seguido de otro que inicia con mayuscula/digito: son oraciones distintas
            if (item and buf and buf[-1] and buf[-1][-1:] not in ".!?:;。！？"
                    and (item[:1].isupper() or item[:1].isdigit()) and len(buf[-1]) >= 25):
                buf[-1] = buf[-1] + "."
            buf.append(item)
    flush()
    return sections


def _norm_key(s: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", _strip_accents((s or "").lower())))


_CJK_FUNCTION_CHARS = set("的是在和了为与及或中每个一种并且之间进出给这那也都就而被把从对以其所等有着于上下不")


def _weak_subject(c: str, art_re: "re.Pattern[str]") -> bool:
    """True si el sujeto es un pronombre/conector ("Esto", "Il", "Das"...) y no un concepto real."""
    core = art_re.sub("", (c or "").strip()).strip()
    return not core or bool(_WEAK_SUBJECT_RE.match(core))


_TERM_CONNECTORS = {"de", "del", "of", "des", "du", "da", "do", "das", "dos", "di", "della", "delle", "dei", "von", "der", "y", "and", "et", "e", "und"}


def extract_key_terms(text: str, lang: Optional[str] = None, top_n: int = 40) -> List[str]:
    """
    Detecta los terminos tecnicos/academicos principales del documento combinando frecuencia (TF)
    de palabras y bigramas, frases con mayusculas, conceptos de definiciones y encabezados.
    Devuelve terminos limpios (validados con _is_valid_concept), del mas al menos relevante.
    """
    text = text or ""
    lang = lang or detect_language(text)
    verb_re = _VERB_RE_BY_LANG.get(_tmpl_lang(lang), _VERB_RE)
    art_re = _ARTICLES_BY_LANG.get(_tmpl_lang(lang), _ANY_ARTICLE_RE)
    scores: Counter = Counter()
    surfaces: Dict[str, Counter] = {}
    ngrams: Counter = Counter()
    ngram_surface: Dict[str, Counter] = {}
    cjk_grams: Counter = Counter()
    keep_case = lang == "de"  # los sustantivos alemanes conservan su mayuscula

    def add(term: str, weight: float) -> None:
        term = " ".join(term.split()).strip(" -–—.,;:()\"'«»“”„")
        term = art_re.sub("", term).strip()
        if not term or len(term) > 48 or len(term.split()) > 5 or not _is_valid_concept(term):
            return
        key = _norm_key(term)
        words = key.split()
        if not words or key in _STOPWORDS or words[0] in _STOPWORDS or words[-1] in _STOPWORDS:
            return
        if len(words) == 1 and len(key) < 3 and _dominant_script(key) not in _CJK_SCRIPTS:
            return
        scores[key] += weight
        surfaces.setdefault(key, Counter())[term] += 1

    lines = text.split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        nxt = next((ln.strip() for ln in lines[i + 1:i + 3] if ln.strip()), "")
        head = _looks_like_heading(s, nxt)
        if head:
            if len(head.split()) <= 5:
                add(head, 3.0)
            continue
        for sent in _split_sentences(s):
            if _has_garbage_marks(sent):
                continue
            toks = re.findall(r"[^\W_][\w'’\-]*", sent)
            norm = [_norm_key(t) for t in toks]
            for j, (tok, nk) in enumerate(zip(toks, norm)):
                if not nk or nk in _STOPWORDS or nk.isdigit():
                    continue
                if _dominant_script(tok) in _CJK_SCRIPTS:
                    continue  # se tratan con n-gramas de caracteres
                if len(nk) >= 4 or (tok.isupper() and 2 <= len(tok) <= 6):
                    keep = (tok.isupper() and len(tok) <= 6) or any(ch.isupper() for ch in tok[1:]) or keep_case
                    add(tok if keep else tok.lower(), 1.0)
                # bigramas y trigramas "X de Y"
                if j + 1 < len(toks) and norm[j + 1] and norm[j + 1] not in _STOPWORDS and len(norm[j + 1]) >= 3:
                    bg = f"{toks[j]} {toks[j + 1]}"
                    ngrams[_norm_key(bg)] += 1
                    ngram_surface.setdefault(_norm_key(bg), Counter())[bg if j else bg[:1].lower() + bg[1:]] += 1
                if (j + 2 < len(toks) and norm[j + 1] in _TERM_CONNECTORS and norm[j + 2]
                        and norm[j + 2] not in _STOPWORDS and len(norm[j + 2]) >= 3):
                    tg = f"{toks[j]} {toks[j + 1]} {toks[j + 2]}"
                    ngrams[_norm_key(tg)] += 1
                    ngram_surface.setdefault(_norm_key(tg), Counter())[tg if j else tg[:1].lower() + tg[1:]] += 1
            # frases con mayuscula inicial (no al comienzo de la oracion) y siglas
            run: List[str] = []
            for j, tok in enumerate(toks + [""]):
                is_cap = bool(tok) and tok[:1].isupper() and j > 0
                if is_cap or (run and tok and _norm_key(tok) in _TERM_CONNECTORS and j + 1 < len(toks) and toks[j + 1][:1].isupper()):
                    run.append(tok)
                    continue
                if run and (len(run) >= 2 or (run[0].isupper() and len(run[0]) >= 2)):
                    add(" ".join(run), 2.0)
                run = []
            m = verb_re.match(sent.rstrip("."))
            if m and len(m.group("c").split()) <= 5 and not _weak_subject(m.group("c"), art_re):
                add(m.group("c"), 5.0)
            # escrituras sin espacios (chino/japones/coreano/tailandes): n-gramas de caracteres
            for run_cjk in re.findall(r"[぀-ヿ㐀-䶿一-鿿가-힯฀-๿]{2,}", sent):
                for size in (2, 3, 4):
                    for k in range(len(run_cjk) - size + 1):
                        g = run_cjk[k:k + size]
                        if g[0] not in _CJK_FUNCTION_CHARS and g[-1] not in _CJK_FUNCTION_CHARS:
                            cjk_grams[g] += 1
            mc = _COLON_RE.match(sent)
            if mc and len(mc.group("c").split()) <= 5:
                add(mc.group("c"), 2.0)
    for key, n in ngrams.items():
        if n >= 2 and key in ngram_surface:
            add(ngram_surface[key].most_common(1)[0][0], 1.5 * n)
    # n-gramas CJK repetidos; se descartan los contenidos en otro n-grama igual de frecuente
    frequent = {g: n for g, n in cjk_grams.items() if n >= 2}
    for g, n in frequent.items():
        if any(len(o) > len(g) and g in o and frequent[o] >= n for o in frequent):
            continue
        add(g, n * (0.5 + len(g) / 2.0))
    ranked = sorted(scores, key=lambda k: (-scores[k], -len(k.split()), k))
    out: List[str] = []
    for key in ranked:
        if scores[key] < 2.0 and len(out) >= 5:
            continue
        surf = surfaces[key].most_common()
        acr = next((t for t, _ in surf if t.isupper()), None)
        out.append(acr or _cap(surf[0][0]))
        if len(out) >= top_n:
            break
    return out


def _term_in(term_key: str, sentence: str) -> bool:
    """True si el termino (normalizado) aparece en la oracion como palabra completa (o subcadena en CJK)."""
    sk = _norm_key(sentence)
    if _dominant_script(term_key) in _CJK_SCRIPTS:
        return term_key in sk
    return f" {term_key} " in f" {sk} "


def _build_facts(sections: List[Dict[str, object]], lang: Optional[str] = None,
                 key_terms: Optional[List[str]] = None) -> List[Dict[str, object]]:
    facts: List[Dict[str, object]] = []
    all_text = "\n".join(str(s) for sec in sections for s in sec["sentences"])  # type: ignore[union-attr]
    if lang is None:
        lang = detect_language(all_text)
    tl = _tmpl_lang(lang)
    verb_re = _VERB_RE_BY_LANG.get(tl, _VERB_RE)
    patterns = _VERB_PATTERNS_BY_LANG.get(tl, _VERB_PATTERNS)
    art_re = _ARTICLES_BY_LANG.get(tl, _ARTICLE_RE)
    if key_terms is None:
        key_terms = extract_key_terms(all_text, lang)
    key_index = [(t, _norm_key(t)) for t in key_terms if _norm_key(t)]
    all_sents = [str(s) for sec in sections for s in sec["sentences"]]  # type: ignore[union-attr]
    term_df = {k: sum(1 for s in all_sents if _term_in(k, s)) for _, k in key_index}
    freq = Counter(w for sec in sections for s in sec["sentences"] for w in _tokens(str(s)))  # type: ignore[union-attr]
    seen_stmt = set()
    for sec in sections:
        title = str(sec["title"])
        title_key = _norm_key(title)
        for sent in sec["sentences"]:  # type: ignore[union-attr]
            sent = sent.strip().strip("“”\"")
            n = _text_len(sent)
            colon_m = _COLON_RE.match(sent)
            if (n < 25 and not (colon_m and n >= 16)) or n > 420 or sent.endswith(("?", "？")):
                continue
            if not _is_readable_sentence(sent):
                continue
            key = _strip_accents(sent.lower())
            if key in seen_stmt:
                continue
            seen_stmt.add(key)
            fact: Dict[str, object] = {
                "topic": title, "sentence": _end_period(sent), "concept": None, "verb": None,
                "pred": None, "kind": "sentence", "score": 0.0, "lang": tl,
            }
            m = verb_re.match(sent.rstrip(".")) or None
            c = v = p = None
            colon = False
            if m:
                c, v, p = m.group("c").strip(), m.group("v").strip().lower(), m.group("p").strip()
                if len(c.split()) > 8 or _weak_subject(c, art_re):
                    m = None
            if not m and colon_m and (colon_m.group("c")[:1].isupper() or not colon_m.group("c")[:1].isalpha()
                                      or colon_m.group("c")[:1].lower() == colon_m.group("c")[:1].upper()):
                c, v, p = colon_m.group("c").strip(), patterns[-1][1], colon_m.group("p").strip()
                m, colon = colon_m, True
            if m and c and v and p and not _is_valid_concept(art_re.sub("", c).strip()):
                m = None  # concepto basura: se trata como oracion simple
            toks = _tokens(sent)
            if m and c and v and p:
                canon = patterns[-1][1]
                show_only_pred = True
                for pat, shown, only in patterns:
                    if re.fullmatch(pat, v, re.IGNORECASE):
                        canon, show_only_pred = shown, only
                        break
                if colon:
                    canon, show_only_pred = patterns[-1][1], True
                concept = art_re.sub("", c).strip()
                fact.update(kind="def", concept=_cap(concept) if concept else None, verb=v, canon=canon,
                            pred=p.rstrip("."), only_pred=show_only_pred, colon=colon)
                fact["score"] = 3.0 + (1.0 if canon != patterns[-1][1] else 0.0) - (0.5 if colon else 0.0)
            else:
                # termino clave presente en la oracion; se prefiere el mas especifico (menos oraciones)
                present = [(rank, t, k) for rank, (t, k) in enumerate(key_index) if _term_in(k, sent)]
                chosen = None
                if present:
                    pool = [it for it in present if it[2] != title_key] or present
                    chosen = min(pool, key=lambda it: (term_df.get(it[2], 0), it[0]))[1]
                if chosen is None:
                    top = [w for w in toks if freq[w] > 1]
                    top = sorted(set(top), key=lambda w: (-freq[w], -len(w)))
                    if top:
                        chosen = _cap(top[0])
                    else:
                        longest = sorted(toks, key=lambda w: -len(w))[:1]
                        chosen = _cap(longest[0]) if longest and _is_valid_concept(longest[0]) else title
                fact["concept"] = chosen
                fact["score"] = 1.0
            if not _is_valid_concept(str(fact["concept"] or "")):
                alt = next((_cap(w) for w in toks if _is_valid_concept(w)), None) if fact["kind"] != "def" else None
                if alt is None and _is_valid_concept(title):
                    alt = title
                if alt is None:
                    continue
                fact["concept"] = alt
            if _CAUSAL_RE.search(sent):
                fact["score"] = float(fact["score"]) + 0.5
            if 40 <= n <= 220:
                fact["score"] = float(fact["score"]) + 0.5
            facts.append(fact)
    return facts


def _answer_text(f: Dict[str, object]) -> str:
    if f["kind"] == "def":
        pred = str(f["pred"])
        if f.get("only_pred"):
            return _shorten(_cap(pred) , 200)
        return _shorten(f"{_cap(str(f['canon']))} {pred}", 200)
    return _shorten(str(f["sentence"]).rstrip("."), 200)


def _statement_true(f: Dict[str, object]) -> str:
    if f["kind"] == "def" and not f.get("colon"):
        return _end_period(f"{_cap(str(f['concept']))} {f['verb']} {f['pred']}")
    return str(f["sentence"])


def _negate_es(s: str) -> Optional[str]:
    m = re.search(r"\b(no)\s+(" + _NEGATABLE.pattern.strip(r"\b()") + r")\b", s, re.IGNORECASE)
    if m:
        return s[: m.start()] + s[m.start(2):]
    m = _NEGATABLE.search(s)
    if m and m.start() > 0:
        return s[: m.start()] + "no " + s[m.start():]
    return None


def _negate(sentence: str, lang: Optional[str] = None) -> Optional[str]:
    """Contradice la oracion (insertando o quitando la negacion) en el idioma indicado o detectado."""
    s = sentence
    lang = lang or detect_language(s)
    if lang not in _NEG_RULES:
        return _negate_es(s)
    pos_re, neg_re = _NEG_RULES[lang]
    if lang == "en":
        m = neg_re.search(s)
        if m:
            if m.group(0).lower() == "cannot":
                return s[: m.start()] + m.group(0)[:3] + s[m.end():]
            return s[: m.start()] + m.group(1) + s[m.end():]
        m = pos_re.search(s)
        if m and m.start() > 0:
            if m.group(1).lower() == "can":
                return s[: m.start()] + m.group(1) + "not" + s[m.end():]
            return s[: m.end()] + " not" + s[m.end():]
        return None
    if lang == "fr":
        m = neg_re.search(s)
        if m:
            return s[: m.start()] + m.group(1) + s[m.end():]
        m = pos_re.search(s)
        if m and m.start() > 0:
            v = m.group(1)
            ne = "n'" if _strip_accents(v[:1].lower()) in "aeiouh" else "ne "
            return s[: m.start()] + ne + v + " pas" + s[m.end():]
        return None
    if lang == "de":
        m = neg_re.search(s)
        if m:
            neg = m.group(2).lower()
            repl = m.group(1) + (" " + neg[1:] if neg.startswith("kein") else "")
            return s[: m.start()] + repl + s[m.end():]
        m = pos_re.search(s)
        if m and m.start() > 0:
            after = s[m.end():]
            am = re.match(r"\s+(ein|eine|einen|einem|einer|eines)\b", after, re.IGNORECASE)
            if am:
                return s[: m.end()] + " k" + am.group(1).lower() + after[am.end():]
            return s[: m.end()] + " nicht" + after
        return None
    # pt / it: particula antes del verbo
    m = neg_re.search(s)
    if m and pos_re.match(s, m.end()):
        return s[: m.start()] + s[m.end():]
    m = pos_re.search(s)
    if m and m.start() > 0:
        particle = "não " if lang == "pt" else "non "
        return s[: m.start()] + particle + s[m.start():]
    return None


def _statement_false(f: Dict[str, object], others: Optional[List[Dict[str, object]]] = None, rnd: int = 0) -> Optional[str]:
    """Afirmacion falsa mediante transformacion que preserva contradiccion sobre el propio enunciado."""
    lang = f.get("lang")
    neg = _negate(_statement_true(f), str(lang) if lang else None)
    if neg:
        return _end_period(_cap(neg))
    return None


def _sim(a: str, b: str) -> float:
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _pick_distractors(f: Dict[str, object], facts: List[Dict[str, object]], correct: str, k: int = 3) -> Tuple[List[str], bool]:
    f_concept = _strip_accents(str(f.get("concept") or "").lower()).strip()
    f_concept_toks = set(_tokens(str(f.get("concept") or "")))
    is_def = f.get("kind") == "def"
    cands = []
    for o in facts:
        if o is f:
            continue
        o_concept = _strip_accents(str(o.get("concept") or "").lower()).strip()
        if f_concept and o_concept == f_concept:
            continue
        t = _answer_text(o) if is_def else _shorten(_statement_true(o).rstrip("."), 200)
        t_norm = _strip_accents(t.lower())
        o_sent_norm = _strip_accents(str(o.get("sentence") or "").lower())
        if f_concept and (f_concept in t_norm or f_concept in o_sent_norm):
            continue
        if f_concept_toks and f_concept_toks.issubset(set(_tokens(t)) | set(_tokens(str(o.get("sentence") or "")))):
            continue
        if _sim(t, correct) >= 0.6 or t_norm == _strip_accents(correct.lower()):
            continue
        cands.append((o, t))
    cands.sort(key=lambda it: (it[0]["topic"] != f["topic"], abs(len(it[1]) - len(correct))))
    out: List[str] = []
    for _, t in cands:
        if all(_sim(t, x) < 0.7 for x in out):
            out.append(t)
        if len(out) == k:
            break
    generic = False
    gi = 0
    pool = list(_TEMPLATES[_tmpl_lang(str(f.get("lang") or "es"))]["generic"])  # type: ignore[arg-type]
    while len(out) < k:
        out.append(pool[gi % len(pool)])
        gi += 1
        generic = True
    return out, generic


def _order_facts(facts: List[Dict[str, object]], focus: str) -> List[Dict[str, object]]:
    focus_norm = _strip_accents((focus or "").lower()).strip()
    kw = (
        _FOCUS_KEYWORDS.get(focus_norm)
        or _FOCUS_KEYWORDS.get(focus_norm.rstrip("s") + "s")
        or _FOCUS_KEYWORDS.get(focus_norm + "es")
    )
    for f in facts:
        f["_rank"] = float(f["score"]) + (1.5 if kw and kw.search(str(f["sentence"])) else 0.0)
    by_topic: Dict[str, List[Dict[str, object]]] = {}
    for f in facts:
        by_topic.setdefault(str(f["topic"]), []).append(f)
    for lst in by_topic.values():
        lst.sort(key=lambda x: -float(x["_rank"]))
    ordered: List[Dict[str, object]] = []
    topics = sorted(by_topic, key=lambda t: -float(by_topic[t][0]["_rank"]))
    while any(by_topic.values()):  # reparto equitativo entre temas
        for t in topics:
            if by_topic[t]:
                ordered.append(by_topic[t].pop(0))
    return ordered


def _new_id(prefix: str, n: int) -> str:
    return f"{prefix}-{n:02d}-{uuid.uuid4().hex[:6]}"


def _mc_stems(topic: str, concept: str, kind: str, lang: str = "es") -> List[str]:
    tpl = _TEMPLATES[_tmpl_lang(lang)]
    key = "mc_def" if kind == "def" else "mc_sent"
    return [s.format(topic=topic, concept=concept) for s in tpl[key]]  # type: ignore[union-attr]


def _heuristic_questions(
    text: str, filename: str, mc: int, tf: int, op: int, sub: bool, focus: str, offset: int = 0
) -> Tuple[List[QuestionItem], List[str]]:
    warnings: List[str] = []
    fallback_topic = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(filename or ""))[0]).strip() or "Tema General"
    lang = detect_language(text)
    tl = _tmpl_lang(lang)
    tpl = _TEMPLATES[tl]
    sections = _segment(text, _cap(fallback_topic))
    key_terms = extract_key_terms(text, lang)
    facts = _order_facts(_build_facts(sections, lang=lang, key_terms=key_terms), focus)
    if len(facts) < 2:
        raise ValueError(UNREADABLE_PDF_MSG)
    if len(facts) < mc + tf:
        warnings.append("El documento es corto: algunos reactivos reutilizan los mismos conceptos con otra redacción.")
    generic_used = False
    questions: List[QuestionItem] = []
    n = len(facts)

    # --- Opcion multiple
    for i in range(mc):
        f = facts[(i + offset) % n]
        concept, topic = str(f["concept"]), str(f["topic"])
        stems = _mc_stems(topic, concept, str(f["kind"]), tl)
        stem = stems[((i + offset) // n + i) % len(stems)]
        correct = _answer_text(f)
        dis, gen = _pick_distractors(f, facts, correct)
        generic_used |= gen
        pos = (i * 3 + 1 + offset) % 4
        opts = dis[:pos] + [correct] + dis[pos:]
        questions.append(QuestionItem(
            id=_new_id("est-mc", i + 1), topic=topic, type=QuestionType.MULTIPLE_CHOICE,
            stem=stem, options=opts, correct_answer=LETTERS[pos], points=1.0,
        ))

    # --- Verdadero / Falso (alterna V, F, V... solo cuando existe contradiccion comprobable)
    for j in range(tf):
        f = facts[(mc + j + offset) % n]
        topic = str(f["topic"])
        want_true = j % 2 == 0
        false_stmt = None if want_true else _statement_false(f, facts, j + offset)
        if false_stmt is not None:
            stmt = false_stmt
            tf_answer = "Falso"
        else:
            stmt = _statement_true(f)
            tf_answer = "Verdadero"
        questions.append(QuestionItem(
            id=_new_id("est-tf", j + 1), topic=topic, type=QuestionType.TRUE_FALSE,
            stem=str(tpl["tf"]).format(topic=topic, stmt=stmt),
            options=["Verdadero", "Falso"], correct_answer=tf_answer, points=1.0,
        ))

    # --- Abiertas
    sec_by_len = sorted(sections, key=lambda s: -sum(len(x) for x in s["sentences"]))  # type: ignore[union-attr]
    topic_concepts: Dict[str, List[str]] = {}
    for f in facts:
        topic_concepts.setdefault(str(f["topic"]), []).append(str(f["concept"]))
    for k in range(op):
        sec = sec_by_len[(k + offset) % len(sec_by_len)]
        topic = str(sec["title"])
        sents = list(sec["sentences"])  # type: ignore[arg-type]
        cons = []
        for c in topic_concepts.get(topic, []):
            if c not in cons and _norm_key(c) != _norm_key(topic):
                cons.append(c)
        if not cons:
            cons = [c for c in key_terms if _norm_key(c) != _norm_key(topic)][:2]
        c1 = cons[0] if cons else topic
        c2 = cons[1] if len(cons) > 1 else topic
        variants = [v.format(topic=topic, c1=c1, c2=c2) for v in tpl["open"]]  # type: ignore[union-attr]
        guide = " ".join(sents[:3])
        subs = [s.format(c1=c1, c2=c2) for s in tpl["subs"]] if sub else []  # type: ignore[union-attr]
        questions.append(QuestionItem(
            id=_new_id("est-op", k + 1), topic=topic, type=QuestionType.OPEN_QUESTION,
            stem=variants[(k + offset) % len(variants)], options=[],
            correct_answer=str(tpl["guide"]) + _shorten(guide, 600),
            open_lines=6 if sub else 8, points=2.0, sub_items=subs,
        ))
    if generic_used:
        warnings.append("Faltaron conceptos distintos en el documento: algunas opciones incorrectas son genéricas. Revísalas antes de aplicar el examen.")
    return questions, warnings


# ---------------------------------------------------------------------------
# 8. CAPA IA (opcional, silenciosa)
# ---------------------------------------------------------------------------
def _ai_prompt(text: str, mc: int, tf: int, op: int, sub: bool, focus: str) -> str:
    return (
        "Eres un profesor universitario experto en elaborar exámenes en español. A partir del MATERIAL DE ESTUDIO, "
        f"crea exactamente {mc} preguntas de opción múltiple, {tf} de verdadero/falso y {op} abiertas. "
        f"Enfoque: {focus}. Responde SOLO con JSON estricto con esta forma: "
        '{"questions":[{"type":"multiple_choice","topic":"...","stem":"...","options":["...","...","...","..."],"correct_answer":"A"},'
        '{"type":"true_false","topic":"...","stem":"afirmación","options":["Verdadero","Falso"],"correct_answer":"Verdadero"},'
        '{"type":"open_question","topic":"...","stem":"...","correct_answer":"guía de calificación breve","sub_items":["a) ...","b) ...","c) ..."]}]}. '
        "Reglas: opción múltiple con 4 opciones plausibles y una sola correcta (letra A-D); no inventes datos fuera del material; "
        "si el material está en otro idioma, redacta los reactivos en ese mismo idioma; "
        + ("las abiertas llevan 3 incisos en sub_items; " if sub else "las abiertas llevan sub_items vacío; ")
        + "sin texto fuera del JSON.\n\nMATERIAL DE ESTUDIO:\n" + text[:MAX_AI_CHARS]
    )


def _extract_json(s: str) -> Optional[dict]:
    s = (s or "").strip()
    s = re.sub(r"^```(?:json)?|```$", "", s, flags=re.MULTILINE).strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


def _call_ai(prompt: str) -> Optional[str]:
    """Intenta IA remota. Devuelve el texto de respuesta o None. Nunca lanza."""
    try:
        import httpx
    except Exception:
        return None
    gem, groq, oai = os.getenv("GEMINI_API_KEY"), os.getenv("GROQ_API_KEY"), os.getenv("OPENAI_API_KEY")
    allow_pollinations = os.getenv("STUDY_ALLOW_POLLINATIONS", "").strip().lower() in ("1", "true", "yes")
    attempts = []
    if gem:
        attempts.append(("gemini", 20.0))
    if groq:
        attempts.append(("groq", 20.0))
    if oai:
        attempts.append(("openai", 20.0))
    if not attempts and allow_pollinations:
        attempts.append(("pollinations", 8.0))
    sys_msg = "Responde únicamente con JSON válido en español."
    for provider, timeout in attempts:
        try:
            if provider == "gemini":
                model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": gem or ""},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4}},
                    timeout=timeout)
                r.raise_for_status()
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]
            url, key, model = {
                "groq": ("https://api.groq.com/openai/v1/chat/completions", groq, os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")),
                "openai": ("https://api.openai.com/v1/chat/completions", oai, os.getenv("OPENAI_MODEL", "gpt-4o-mini")),
                "pollinations": (POLLINATIONS_URL, None, "openai"),
            }[provider]
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            body = {"model": model, "temperature": 0.4,
                    "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]}
            if provider != "pollinations":
                body["response_format"] = {"type": "json_object"}
            r = httpx.post(url, headers=headers, json=body, timeout=timeout)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception:
            continue
    return None


def _ai_enabled() -> bool:
    if os.getenv("STUDY_AI_DISABLE", "").strip().lower() in ("1", "true", "yes"):
        return False
    if os.getenv("PYTEST_CURRENT_TEST") and not os.getenv("STUDY_AI_FORCE"):
        return False
    return True


def _parse_ai_questions(raw: str, mc: int, tf: int, op: int, sub: bool, default_topic: str) -> List[QuestionItem]:
    data = _extract_json(raw)
    items = data.get("questions") if isinstance(data, dict) else data if isinstance(data, list) else None
    if not isinstance(items, list):
        return []
    got = {"mc": [], "tf": [], "op": []}  # type: Dict[str, List[QuestionItem]]
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            typ = str(it.get("type", "")).lower()
            stem = str(it.get("stem") or it.get("question") or "").strip()
            topic = str(it.get("topic") or default_topic).strip() or default_topic
            if len(stem) < 8:
                continue
            ans = str(it.get("correct_answer", "")).strip()
            if typ.startswith("multiple") and len(got["mc"]) < mc:
                raw_opts = it.get("options")
                if (
                    not isinstance(raw_opts, list)
                    or len(raw_opts) != 4
                    or not all(isinstance(o, str) and o.strip() for o in raw_opts)
                ):
                    continue
                opts = [re.sub(r"^[A-Da-d][.)]\s*", "", o).strip() for o in raw_opts]
                letter = ans[:1].upper()
                if len(opts) != 4 or len(set(o.lower() for o in opts)) != 4 or letter not in LETTERS or not all(opts):
                    continue
                got["mc"].append(QuestionItem(id=_new_id("est-mc", len(got["mc"]) + 1), topic=topic,
                                              type=QuestionType.MULTIPLE_CHOICE, stem=stem, options=opts, correct_answer=letter))
            elif typ in ("true_false", "truefalse", "verdadero_falso") and len(got["tf"]) < tf:
                val = "Verdadero" if ans.lower().startswith(("v", "t")) else "Falso" if ans.lower().startswith("f") else ""
                if not val:
                    continue
                got["tf"].append(QuestionItem(id=_new_id("est-tf", len(got["tf"]) + 1), topic=topic,
                                              type=QuestionType.TRUE_FALSE, stem=stem, options=["Verdadero", "Falso"], correct_answer=val))
            elif typ.startswith("open") and len(got["op"]) < op:
                subs = [str(x) for x in (it.get("sub_items") or [])][:6] if sub else []
                if sub and len(subs) < 3:
                    continue
                got["op"].append(QuestionItem(id=_new_id("est-op", len(got["op"]) + 1), topic=topic,
                                              type=QuestionType.OPEN_QUESTION, stem=stem, options=[],
                                              correct_answer=ans or "Respuesta abierta según el material de estudio.",
                                              open_lines=6 if sub else 8, points=2.0, sub_items=subs))
        except Exception:
            continue
    return got["mc"] + got["tf"] + got["op"]


# ---------------------------------------------------------------------------
# 9. API PUBLICA
# ---------------------------------------------------------------------------
def generate_questions_from_study_material(
    text: str,
    filename: str = "Apuntes_Estudio.pdf",
    mc_count: int = 5,
    tf_count: int = 3,
    open_count: int = 2,
    include_sub_items: bool = True,
    focus: str = "mixto",
) -> ParseFileResponse:
    """Genera exactamente mc_count + tf_count + open_count reactivos a partir de texto de estudio."""
    mc = max(0, min(int(mc_count or 0), 100))
    tf = max(0, min(int(tf_count or 0), 100))
    op = max(0, min(int(open_count or 0), 100))
    text = _clean_extracted_text(_filter_readable_text(_clean_extracted_text(text or "")))
    if len(text) < MIN_TEXT_CHARS:
        raise ValueError(UNREADABLE_PDF_MSG)
    _probe_topic = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(filename or ""))[0]).strip() or "Tema General"
    if len(_build_facts(_segment(text, _cap(_probe_topic)))) < 2:
        raise ValueError(UNREADABLE_PDF_MSG)
    focus = (focus or "mixto").strip() or "mixto"
    warnings: List[str] = []

    ai_questions: List[QuestionItem] = []
    if (mc + tf + op) > 0 and _ai_enabled():
        raw = _call_ai(_ai_prompt(text, mc, tf, op, include_sub_items, focus))
        if raw:
            fallback_topic = _cap(re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(filename))[0]).strip() or "Tema General")
            ai_questions = _parse_ai_questions(raw, mc, tf, op, include_sub_items, fallback_topic)

    have = {
        QuestionType.MULTIPLE_CHOICE: [q for q in ai_questions if q.type == QuestionType.MULTIPLE_CHOICE],
        QuestionType.TRUE_FALSE: [q for q in ai_questions if q.type == QuestionType.TRUE_FALSE],
        QuestionType.OPEN_QUESTION: [q for q in ai_questions if q.type == QuestionType.OPEN_QUESTION],
    }
    need_mc, need_tf, need_op = mc - len(have[QuestionType.MULTIPLE_CHOICE]), tf - len(have[QuestionType.TRUE_FALSE]), op - len(have[QuestionType.OPEN_QUESTION])

    extra: Dict[QuestionType, List[QuestionItem]] = {k: [] for k in have}
    if need_mc > 0 or need_tf > 0 or need_op > 0:
        # desplaza la seleccion para no repetir los conceptos que ya cubrio la IA
        offset = len(ai_questions)
        h, w = _heuristic_questions(text, filename, max(need_mc, 0), max(need_tf, 0), max(need_op, 0), include_sub_items, focus, offset)
        warnings.extend(w)
        for q in h:
            extra[q.type].append(q)
    if ai_questions:
        warnings.append("Parte de los reactivos se redactó con apoyo de IA; revísalos antes de aplicarlos.")

    ordered: List[QuestionItem] = []
    for t, cnt in ((QuestionType.MULTIPLE_CHOICE, mc), (QuestionType.TRUE_FALSE, tf), (QuestionType.OPEN_QUESTION, op)):
        ordered.extend((have[t] + extra[t])[:cnt])

    topics: Dict[str, int] = {}
    type_counts: Dict[str, int] = {t.value: 0 for t in QuestionType}
    for q in ordered:
        topics[q.topic] = topics.get(q.topic, 0) + 1
        type_counts[q.type.value] += 1
    extra_fields: Dict[str, object] = {}
    model_fields = getattr(ParseFileResponse, "model_fields", None) or getattr(ParseFileResponse, "__fields__", {})
    try:
        lang = detect_language(text)
        if "detected_language" in model_fields:
            extra_fields["detected_language"] = lang
        if "detected_terms" in model_fields:
            extra_fields["detected_terms"] = extract_key_terms(text, lang)[:15]
    except Exception:
        pass
    return ParseFileResponse(
        filename=filename, total_questions=len(ordered), topics=topics,
        type_counts=type_counts, questions=ordered, warnings=warnings, **extra_fields,
    )
