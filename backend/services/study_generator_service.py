"""
Motor generador de preguntas y respuestas a partir de material de estudio (.pdf, .docx, .txt, .md).

Funciona 100% en segundo plano, sin que el profesor configure nada:
  Capa 1 (opcional): IA remota. Usa GEMINI_API_KEY / GROQ_API_KEY / OPENAI_API_KEY del servidor
                     o, si no hay llaves, el endpoint gratuito sin llave de pollinations.ai
                     (timeout corto de 8 s). Cualquier fallo se ignora en silencio.
  Capa 2 (siempre): motor heuristico en espanol (segmentacion por temas, deteccion de
                     definiciones, causa-efecto, etc.) que responde en milisegundos y completa
                     cualquier reactivo faltante hasta cumplir EXACTAMENTE los conteos pedidos.

Variables de entorno opcionales:
  STUDY_AI_DISABLE=1   -> no usar IA remota (solo motor heuristico).
  STUDY_AI_FORCE=1     -> usar IA remota incluso bajo pytest.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import unicodedata
import uuid
import zlib
from collections import Counter
from typing import Dict, List, Optional, Tuple

from backend.models.schemas import ParseFileResponse, QuestionItem, QuestionType

try:  # pypdf es la via principal; si no esta cargado se usa el extractor basico.
    from pypdf import PdfReader  # type: ignore
except Exception:  # pragma: no cover
    PdfReader = None  # type: ignore

LETTERS = ["A", "B", "C", "D"]
MIN_TEXT_CHARS = 40
MAX_AI_CHARS = 12000
MAX_PDF_STREAM_BYTES = 10 * 1024 * 1024
POLLINATIONS_URL = "https://text.pollinations.ai/openai"


# ---------------------------------------------------------------------------
# 1. EXTRACCION DE TEXTO
# ---------------------------------------------------------------------------
_PAGE_NUM_RE = re.compile(
    r"^\s*[-–—]?\s*(?:p[áa]g(?:ina)?\.?\s*)?\d{1,4}(?:\s*(?:de|/)\s*\d{1,4})?\s*[-–—]?\s*$",
    re.IGNORECASE,
)


def _decode_text_bytes(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _clean_extracted_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = text.replace("\u00ad", "").replace("\xa0", " ").replace("\x0c", "\n")
    text = unicodedata.normalize("NFC", text)
    # Une palabras partidas por guion al final del renglon ("ope-\nrativo").
    text = re.sub(r"(\w)-\n(?=[a-záéíóúñ])", r"\1", text)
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
    return "\n".join(chunks)


def _extract_pdf(data: bytes) -> str:
    text = ""
    if PdfReader is not None:
        try:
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
            text = "\n\n".join(pages)
        except Exception:
            text = ""
    if len(_filter_readable_text(text).strip()) < MIN_TEXT_CHARS:
        try:
            alt = _extract_pdf_fallback(data)
        except Exception:
            alt = ""
        if len(alt.strip()) > len(_filter_readable_text(text).strip()):
            text = alt
    return text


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
                    parts.append(": ".join(cells[:2]) + ("; " + "; ".join(cells[2:]) if len(cells) > 2 else "") + ".")
    return "\n".join(parts)


def extract_study_text(file_bytes: bytes, filename: str) -> str:
    """Extrae y limpia el texto de un .pdf, .docx, .txt o .md."""
    name = (filename or "").lower().strip()
    if name.endswith(".pdf") or file_bytes[:5] == b"%PDF-":
        raw = _extract_pdf(file_bytes)
    elif name.endswith(".docx") or (file_bytes[:2] == b"PK" and not name.endswith((".txt", ".md"))):
        raw = _extract_docx(file_bytes)
    elif name.endswith((".txt", ".md", ".markdown", ".text", "")):
        raw = _decode_text_bytes(file_bytes)
    else:
        raise ValueError("Formato no compatible. Usa un archivo .pdf, .docx, .txt o .md.")
    return _clean_extracted_text(raw)


# ---------------------------------------------------------------------------
# 2. MOTOR HEURISTICO EN ESPANOL
# ---------------------------------------------------------------------------
_STOPWORDS = set(
    """a al algo algunas algunos ante antes como con contra cual cuando de del desde donde durante e el ella ellas ellos en entre es esa esas ese eso esos esta estas este esto estos fue ha han hay la las le les lo los mas me mi muy no nos o os otra otras otro otros para pero por porque que quien se sea ser si sin sobre son su sus tambien te tiene tienen todo todos tu tus un una uno unas unos y ya cada puede pueden asi entonces ademas segun cuyo cuya""".split()
)
_ARTICLE_RE = re.compile(r"^(?:el|la|los|las|un|una|unos|unas)\s+", re.IGNORECASE)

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
_VERB_RE = re.compile(
    r"^(?P<c>[^,.;:¿?¡!()]{3,70}?)\s+(?P<v>" + "|".join(f"(?:{p})" for p, _, _ in _VERB_PATTERNS) + r")\s+(?P<p>.{12,})$",
    re.IGNORECASE,
)
_COLON_RE = re.compile(r"^(?P<c>[A-ZÁÉÍÓÚÑ][^:.;!?¿]{2,60}):\s+(?P<p>.{12,})$")
_CAUSAL_RE = re.compile(r"\b(porque|debido a|por lo tanto|por ello|provoca|produce|causa|genera|como resultado|esto hace que|ya que|con el fin de)\b", re.IGNORECASE)
_NEGATABLE = re.compile(
    r"\b(se define como|se denomina|se llama|se conoce como|se utiliza para|se usa para|sirve para|consiste en|se compone de|est[aá] compuest[oa]s? por|est[aá] formad[oa]s? por|se clasifica en|se divide en|es|son|era|eran|fue|fueron|permite|permiten|representa|representan|funciona|funcionan|consiste|sirve|sirven|tiene|tienen|puede|pueden|debe|deben|utiliza|utilizan|incluye|incluyen|se utiliza|se usa)\b",
    re.IGNORECASE,
)
_HEADING_VERB_RE = re.compile(
    r"\b(es|son|era|eran|fue|fueron|tiene|tienen|permite|permiten|consiste|sirve|sirven|funciona|funcionan|produce|producen|causa|causan|genera|generan|utiliza|utilizan|incluye|incluyen|define|denomina|llama|representa|representan|compone|clasifica|divide|hace|hacen|puede|pueden|debe|deben|realiza|ejecuta|procesa|almacena|gestiona)\b",
    re.IGNORECASE,
)
_GENERIC_DISTRACTORS = [
    "Es un procedimiento administrativo ajeno al tema que no interviene en el proceso descrito.",
    "Se refiere unicamente a una herramienta decorativa sin efecto sobre los resultados.",
    "Describe una caracteristica opuesta a la planteada en el documento.",
    "Representa un concepto sin relacion con el contenido estudiado.",
]
_FOCUS_KEYWORDS = {
    "definiciones": re.compile(r"\b(define|definici[oó]n|denomina|concepto|es un|es una)\b", re.I),
    "conceptos": re.compile(r"\b(define|definici[oó]n|denomina|concepto|es un|es una)\b", re.I),
    "procesos": re.compile(r"\b(paso|etapa|proceso|fase|procedimiento|primero|luego|despu[eé]s|consiste)\b", re.I),
    "causas": re.compile(_CAUSAL_RE.pattern, re.I),
    "aplicacion": re.compile(r"\b(aplica|ejemplo|uso|utiliza|sirve|permite|pr[aá]ctic)\b", re.I),
    "aplicaciones": re.compile(r"\b(aplica|ejemplo|uso|utiliza|sirve|permite|pr[aá]ctic)\b", re.I),
    "formulas": re.compile(r"[=+\-*/^]|\b(f[oó]rmula|ecuaci[oó]n|c[aá]lculo|ley)\b", re.I),
}


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _tokens(s: str) -> List[str]:
    return [w for w in re.findall(r"[a-záéíóúñü0-9]+", s.lower()) if len(w) > 2 and _strip_accents(w) not in _STOPWORDS]


UNREADABLE_PDF_MSG = (
    "No se pudo extraer texto legible de este archivo (tiene una fuente codificada/protegida o es un PDF "
    "escaneado como imagen). Te recomendamos copiar y pegar el texto directamente o subirlo en formato "
    "Word (.docx) o .txt."
)

# ---------------------------------------------------------------------------
# Filtro de calidad lexica: descarta operadores PDF, cajas, texto desplazado ($PDGRU ORUHV...)
# ---------------------------------------------------------------------------
_BAD_CHARS = ("\ufffd", "■", "□", "▪")
_PDF_OPERATOR_RE = re.compile(
    r"(?:-?\d+(?:\.\d+)?\s+){1,2}T[dD]\b"
    r"|\b(?:Td|TD|Tj|TJ|Tf|Tm|ET|BT)\b"
    r"|\bT\*"
    r"|(?:-?\d*\.?\d+\s+){6}cm\b"
    r"|(?:-?\d*\.?\d+\s+){3}(?:rg|RG)\b"
)
_NORMAL_PUNCT = set(".,;:()¿?¡!-%\"'“”‘’«»–—…/[]")
_VOWELS = set("aeiouáéíóúü")
_EN_COMMON = {"the", "of", "and", "is", "are", "to", "in", "that", "for", "with", "as", "by", "on", "this", "it", "or", "an", "be", "from"}
_VERB_END_RE = re.compile(
    r"^[a-záéíóúñ]{3,}(?:aron|ieron|ando|iendo|ado|ados|ido|idos|ada|adas|ida|idas|aban|ían|arán|erán|irán|"
    r"an|en|ar|er|ir|ó|ió|ión|iones|ción|ciones|sión|siones|dad|dades|mente|miento|mientos|"
    r"ador|adora|adores|adoras|ante|antes|ente|entes|able|ables|ible|ibles|ico|ica|icos|icas|ivo|iva|ivos|ivas|ura|uras)$"
)
_SHIFTED_UPPER_RE = re.compile(r"\$[A-Za-z]{2,}|\b[A-Z]{2,}(?:PDG|LGL|LDQ|UXH|WRU|XQD)\w*\b")


def _vowel_ratio(s: str) -> float:
    letters = [c.lower() for c in s if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c in _VOWELS) / len(letters)


def _has_garbage_marks(s: str) -> bool:
    return any(b in s for b in _BAD_CHARS) or bool(_PDF_OPERATOR_RE.search(s)) or bool(_SHIFTED_UPPER_RE.search(s))


def _symbol_ratio(s: str) -> float:
    chars = [c for c in s if not c.isspace()]
    if not chars:
        return 1.0
    sym = sum(1 for c in chars if not (c.isalnum() or c in _NORMAL_PUNCT))
    return sym / len(chars)


def _known_word_count(s: str) -> int:
    n = 0
    for w in re.findall(r"[a-záéíóúñü]+", s.lower()):
        base = _strip_accents(w)
        if base in _STOPWORDS or w in _STOPWORDS or w in _EN_COMMON:
            n += 1
        elif len(w) >= 5 and (_HEADING_VERB_RE.fullmatch(w) or _VERB_END_RE.match(w)):
            n += 1
    return n


def _line_is_garbled(line: str) -> bool:
    """Filtro rapido por renglon: True si parece basura de extraccion (operadores PDF, cajas, texto cifrado)."""
    s = line.strip()
    if not s:
        return False
    if _has_garbage_marks(s):
        return True
    compact = "".join(s.split())
    if len(compact) >= 6 and _symbol_ratio(s) > 0.15:
        return True
    letters = sum(1 for c in s if c.isalpha())
    if letters >= 12 and not 0.2 <= _vowel_ratio(s) <= 0.8:
        return True
    words = re.findall(r"[a-záéíóúñüA-ZÁÉÍÓÚÑÜ]{3,}", s)
    if len(words) >= 5 and _known_word_count(s) == 0:
        return True
    return False


def _is_valid_spanish_sentence(s: str) -> bool:
    """True solo si la oracion es texto legible en espanol (no operadores PDF, cajas ni texto desplazado)."""
    s = (s or "").strip()
    if len(s) < 8 or _has_garbage_marks(s):
        return False
    if _symbol_ratio(s) > 0.15:
        return False
    letters = sum(1 for c in s if c.isalpha())
    if letters < 6 or letters < 0.5 * len(s.replace(" ", "")):
        return False
    if not 0.28 <= _vowel_ratio(s) <= 0.72:
        return False
    return _known_word_count(s) >= 2


def _is_valid_concept(c: Optional[str]) -> bool:
    """True si el concepto es una palabra o frase real (no codigos administrativos, operadores ni simbolos raros)."""
    c = (c or "").strip()
    if not c or _has_garbage_marks(c):
        return False
    if any(not (ch.isalnum() or ch.isspace() or ch in "-.,()/+#áéíóúñü'") for ch in c):
        return False
    letters = [ch for ch in c if ch.isalpha()]
    if len(letters) < 3:
        return False
    if sum(1 for ch in c if ch.isdigit()) > len(letters):
        return False
    if re.fullmatch(r"[A-Za-z]{0,4}[-_ ]?\d[\w\-./]*", c):  # codigos tipo "A-123", "OF 2024/5"
        return False
    for w in re.findall(r"[^\W\d_]+", c):
        if len(w) >= 4 and not 0.15 <= _vowel_ratio(w) <= 0.85:
            if not (w.isupper() and len(w) <= 6):  # siglas (HTTP, TCP...)
                return False
    if len(letters) >= 4 and not 0.2 <= _vowel_ratio(c) <= 0.8 and not (c.upper() == c and len(letters) <= 6):
        return False
    return True


def _filter_readable_text(text: str) -> str:
    """Quita del texto los renglones ilegibles (operadores PDF, cajas, texto cifrado)."""
    return "\n".join(ln for ln in text.split("\n") if not _line_is_garbled(ln))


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
    return s if s[-1:] in ".!?…" else s + "."


def _looks_like_heading(line: str, nxt: str) -> Optional[str]:
    s = line.strip()
    if not s or len(s) > 90:
        return None
    if s.startswith("#"):
        return s.lstrip("# ").strip() or None
    if re.match(r"^(?:cap[ií]tulo|unidad|tema|secci[oó]n|m[oó]dulo)\s+[\dIVXivx]+\b", s, re.I):
        return re.sub(r"[:.\s]+$", "", s)
    words = s.split()
    if len(words) > 10 or s[-1] in ".,;?!":
        return None
    if nxt and nxt[:1].islower():
        return None  # renglon cortado, no encabezado
    numbered = re.match(r"^(\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)])\s+\S", s)
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return None
    if letters and s.upper() == s and len(letters) >= 4:
        return _cap(s.lower()) if len(words) > 1 or len(s) > 3 else s
    if numbered:
        rest = re.sub(r"^(\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)])\s+", "", s).strip(": ")
        rest_words = rest.split()
        has_sentence_form = bool(
            _VERB_RE.match(rest)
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


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡\"“(\d])")


def _split_sentences(text: str) -> List[str]:
    text = re.sub(r"\b(Dr|Dra|Ing|Lic|Sr|Sra|etc|p\. ej|ej|fig|Fig|pág|vs|aprox)\.", lambda m: m.group(0).replace(".", "§"), text)
    parts = _SENT_SPLIT_RE.split(text)
    out = []
    for p in parts:
        p = p.replace("§", ".").strip()
        if p:
            out.append(p)
    return out


def _segment(text: str, fallback_topic: str) -> List[Dict[str, object]]:
    """Divide el texto en secciones [{title, sentences}]."""
    lines = text.split("\n")
    sections: List[Dict[str, object]] = []
    cur_title = fallback_topic
    buf: List[str] = []

    def flush() -> None:
        nonlocal buf
        body = " ".join(buf).strip()
        buf = []
        if not body:
            return
        sents = [s for s in _split_sentences(body) if len(s) >= 25]
        if sents:
            sections.append({"title": cur_title, "sentences": sents})

    for i, line in enumerate(lines):
        nxt = ""
        for j in range(i + 1, min(i + 3, len(lines))):
            if lines[j].strip():
                nxt = lines[j].strip()
                break
        head = _looks_like_heading(line, nxt) if line.strip() else None
        if head:
            flush()
            cur_title = _shorten(head, 70)
        elif not line.strip():
            # linea en blanco: separa parrafos, asegura punto final
            if buf and buf[-1] and buf[-1][-1:] not in ".!?:;":
                buf[-1] = buf[-1] + "."
        else:
            # lista con viñetas o numerada: conserva el contenido de la oración al quitar el marcador
            raw_line = line.strip()
            item = re.sub(r"^\s*(?:[-•*·▪●◦]|\d+(?:\.\d+)*[.)]?|[IVXivx]+[.)]|[a-z][.)])\s+", "", raw_line)
            if item != raw_line:
                if buf and buf[-1] and buf[-1][-1:] not in ".!?:;":
                    buf[-1] = buf[-1] + "."
                if item and item[-1] not in ".!?":
                    item += "."
            buf.append(item)
    flush()
    return sections


def _build_facts(sections: List[Dict[str, object]]) -> List[Dict[str, object]]:
    facts: List[Dict[str, object]] = []
    freq = Counter(w for sec in sections for s in sec["sentences"] for w in _tokens(str(s)))  # type: ignore[union-attr]
    seen_stmt = set()
    for sec in sections:
        title = str(sec["title"])
        for sent in sec["sentences"]:  # type: ignore[union-attr]
            sent = sent.strip().strip("“”\"")
            if len(sent) < 25 or len(sent) > 420 or sent.endswith("?"):
                continue
            if not _is_valid_spanish_sentence(sent):
                continue
            key = _strip_accents(sent.lower())
            if key in seen_stmt:
                continue
            seen_stmt.add(key)
            fact: Dict[str, object] = {
                "topic": title, "sentence": _end_period(sent), "concept": None, "verb": None,
                "pred": None, "kind": "sentence", "score": 0.0,
            }
            m = _VERB_RE.match(sent.rstrip(".")) or None
            c = v = p = None
            if m:
                c, v, p = m.group("c").strip(), m.group("v").strip().lower(), m.group("p").strip()
                if len(c.split()) > 8 or re.match(r"^(esto|ello|eso|aqu[ií]|ah[ií]|tambi[eé]n|adem[aá]s|as[ií]|entonces|por lo tanto)\b", c, re.I) or c.lower().startswith(("si ", "cuando ", "aunque ")):
                    m = None
            if not m:
                mc = _COLON_RE.match(sent)
                if mc:
                    c, v, p = mc.group("c").strip(), "es", mc.group("p").strip()
                    m = mc
            if m and c and v and p and not _is_valid_concept(_ARTICLE_RE.sub("", c).strip()):
                m = None  # concepto basura: se trata como oracion simple
            if m and c and v and p:
                canon = "es"
                show_only_pred = False
                for pat, shown, only in _VERB_PATTERNS:
                    if re.fullmatch(pat, v, re.IGNORECASE):
                        canon, show_only_pred = shown, only
                        break
                concept = _ARTICLE_RE.sub("", c).strip()
                fact.update(kind="def", concept=_cap(concept) if concept else None, verb=v, canon=canon,
                            pred=p.rstrip("."), only_pred=show_only_pred)
                fact["score"] = 3.0 + (1.0 if canon != "es" else 0.0)
            else:
                toks = _tokens(sent)
                top = [w for w in toks if freq[w] > 1]
                top = sorted(set(top), key=lambda w: (-freq[w], -len(w)))
                fact["concept"] = _cap(top[0]) if top else _cap(" ".join(toks[:2]) or title)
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
            if 40 <= len(sent) <= 220:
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
    if f["kind"] == "def":
        return _end_period(f"{_cap(str(f['concept']))} {f['verb']} {f['pred']}")
    return str(f["sentence"])


def _negate(sentence: str) -> Optional[str]:
    s = sentence
    m = re.search(
        r"\b(no)\s+(" + _NEGATABLE.pattern.strip(r"\b()") + r")\b",
        s,
        re.IGNORECASE,
    )
    if m:
        return s[: m.start()] + s[m.start(2) :]
    m = _NEGATABLE.search(s)
    if m and m.start() > 0:
        return s[: m.start()] + "no " + s[m.start() :]
    return None


def _statement_false(f: Dict[str, object], others: Optional[List[Dict[str, object]]] = None, rnd: int = 0) -> Optional[str]:
    """Afirmacion falsa mediante transformacion que preserva contradiccion sobre el propio enunciado."""
    neg = _negate(_statement_true(f))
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
    while len(out) < k:
        out.append(_GENERIC_DISTRACTORS[gi % len(_GENERIC_DISTRACTORS)])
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


def _mc_stems(topic: str, concept: str, kind: str) -> List[str]:
    if kind == "def":
        return [
            f"Según el documento sobre {topic}, ¿qué afirmación describe correctamente a «{concept}»?",
            f"¿Cuál es la función o característica principal de «{concept}»?",
            f"De acuerdo con el material de estudio, ¿cuál de las siguientes opciones corresponde a «{concept}»?",
            f"En el tema «{topic}», ¿qué se establece acerca de «{concept}»?",
        ]
    return [
        f"Según el documento sobre {topic}, ¿qué afirmación es correcta respecto a «{concept}»?",
        f"De acuerdo con el material, ¿cuál de las siguientes ideas se relaciona con «{concept}»?",
        f"En el tema «{topic}», ¿qué enunciado es correcto específicamente sobre «{concept}»?",
    ]


def _heuristic_questions(
    text: str, filename: str, mc: int, tf: int, op: int, sub: bool, focus: str, offset: int = 0
) -> Tuple[List[QuestionItem], List[str]]:
    warnings: List[str] = []
    fallback_topic = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(filename or ""))[0]).strip() or "Tema General"
    sections = _segment(text, _cap(fallback_topic))
    facts = _order_facts(_build_facts(sections), focus)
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
        stems = _mc_stems(topic, concept, str(f["kind"]))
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
            stem=f"Verdadero o falso (según el documento sobre {topic}): {stmt}",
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
            if c not in cons:
                cons.append(c)
        c1 = cons[0] if cons else topic
        c2 = cons[1] if len(cons) > 1 else topic
        variants = [
            f"Desarrolla con tus propias palabras el tema «{topic}»: explica sus conceptos principales y por qué son importantes.",
            f"Explica qué es «{c1}», cómo se relaciona con «{c2}» y cuál es su importancia dentro de «{topic}».",
            f"Analiza el papel de «{c1}» en el tema «{topic}» y argumenta una situación en la que su comprensión sea indispensable.",
        ]
        guide = " ".join(sents[:3])
        subs = [
            f"a) Define con tus palabras el concepto de {c1}.",
            f"b) Explica cómo se relaciona con {c2}.",
            "c) Proporciona un ejemplo o aplicación práctica vista en el tema.",
        ] if sub else []
        questions.append(QuestionItem(
            id=_new_id("est-op", k + 1), topic=topic, type=QuestionType.OPEN_QUESTION,
            stem=variants[(k + offset) % len(variants)], options=[],
            correct_answer="Guía de calificación: " + _shorten(guide, 600),
            open_lines=6 if sub else 8, points=2.0, sub_items=subs,
        ))
    if generic_used:
        warnings.append("Faltaron conceptos distintos en el documento: algunas opciones incorrectas son genéricas. Revísalas antes de aplicar el examen.")
    return questions, warnings


# ---------------------------------------------------------------------------
# 3. CAPA IA (opcional, silenciosa)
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
# 4. API PUBLICA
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
    text = _clean_extracted_text(_filter_readable_text(text or ""))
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
    return ParseFileResponse(
        filename=filename, total_questions=len(ordered), topics=topics,
        type_counts=type_counts, questions=ordered, warnings=warnings,
    )
