"""
Servicio de Generación de PDF en Memoria RAM (io.BytesIO).
Soporta renderizado HTML5/CSS3 con WeasyPrint + Jinja2 (Docker / Linux)
y motor nativo ReportLab de alta fidelidad (Windows local sin librerías GTK3).
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import List, Optional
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

# ---------------------------------------------------------------------------
# Traductor de ecuaciones LaTeX -> texto cómodo/legible (Unicode)
# ---------------------------------------------------------------------------
_SUP_MAP = dict(zip("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"))
_SUP_MAP["−"] = "⁻"
_SUB_MAP = dict(zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))
_SUB_MAP["−"] = "₋"

_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ",
    "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
_SYMBOLS = {
    **_GREEK,
    "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "sum": "∑", "prod": "∏",
    "pm": "±", "mp": "∓", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠",
    "times": "×", "div": "÷", "cdot": "·", "cdotp": "·", "ast": "∗", "star": "⋆",
    "rightarrow": "→", "to": "→", "leftarrow": "←", "gets": "←", "mapsto": "↦",
    "Rightarrow": "⇒", "implies": "⇒", "Leftarrow": "⇐", "leftrightarrow": "↔", "Leftrightarrow": "⇔", "iff": "⇔",
    "infty": "∞", "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅", "propto": "∝", "partial": "∂",
    "nabla": "∇", "in": "∈", "notin": "∉", "ni": "∋", "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇",
    "cup": "∪", "cap": "∩", "setminus": "∖",
    "forall": "∀", "exists": "∃", "nexists": "∄", "emptyset": "∅", "varnothing": "∅",
    "ldots": "…", "cdots": "⋯", "dots": "…", "vdots": "⋮", "ddots": "⋱",
    "degree": "°", "circ": "°", "angle": "∠", "perp": "⊥", "parallel": "∥", "ll": "≪", "gg": "≫",
    "hbar": "ħ", "ell": "ℓ", "prime": "′", "neg": "¬", "lnot": "¬", "land": "∧", "lor": "∨",
    "therefore": "∴", "because": "∵", "|": "‖",
}
_FUNC_NAMES = {
    "sin", "sen", "cos", "tan", "tg", "cot", "ctg", "sec", "csc", "cosec",
    "arcsin", "arcsen", "arccos", "arctan", "arctg", "sinh", "senh", "cosh", "tanh",
    "log", "ln", "lg", "exp", "lim", "max", "min", "det", "mod", "gcd", "dim", "ker", "sup", "inf",
}
_TEXT_CMDS = {
    "text", "textbf", "textit", "textrm", "textsf", "texttt",
    "mathrm", "mathbf", "mathit", "mathbb", "mathcal", "mathscr", "mathfrak", "mathsf", "mathtt",
    "operatorname", "vec", "hat", "bar", "overline", "underline", "dot", "ddot", "tilde",
    "widetilde", "widehat", "overrightarrow", "overleftarrow", "boldsymbol", "bm", "mbox", "hbox",
    "emph", "rm", "bf", "it", "cal", "Bbb",
}
_SPACE_CMDS = {
    ",", ";", ":", " ", "quad", "qquad", "\\",
    "thinspace", "medspace", "thickspace", "enspace", "space",
}
_NOOP_CMDS = {
    "!", "negthinspace", "negmedspace", "negthickspace",
    "displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle",
    "limits", "nolimits", "relax", "noindent",
}
_DELIM_SIZE_CMDS = {
    "left", "right", "middle",
    "big", "Big", "bigg", "Bigg",
    "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr",
    "bigm", "Bigm", "biggm", "Biggm",
}
_ESCAPED = set("{}%$&#_")

_CMD_RE = re.compile(r"\\([A-Za-z]+|.)", re.S)
_MATH_TRIGGER_RE = re.compile(r"[\\^_$]")
_DOLLAR_PAIR_RE = re.compile(r"\$\$(.+?)\$\$|\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)", re.S)


def _read_group(s: str, i: int):
    """Lee un grupo `{...}` balanceado que inicia en s[i]. Devuelve (contenido, índice_siguiente)."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j], j + 1
    return s[i + 1 :], len(s)


def _read_arg(s: str, i: int):
    """Lee un argumento LaTeX: grupo `{..}`, comando `\\x` o un solo carácter."""
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        return _read_group(s, i)
    if s[i] == "\\":
        m = re.compile(r"\\[A-Za-z]+|\\.").match(s, i)
        if m:
            return m.group(0), m.end()
    return s[i], i + 1


def _script(content: str, table: dict, mark: str) -> str:
    """Convierte contenido a super/subíndice Unicode; si no se puede, usa `^(..)` / `_(..)`."""
    if content and all(c in table for c in content):
        return "".join(table[c] for c in content)
    if len(content) == 1:
        return f"{mark}{content}"
    return f"{mark}({content})"


def _convert_latex(s: str) -> str:
    out: List[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            m = _CMD_RE.match(s, i)
            if not m:
                i += 1
                continue
            name = m.group(1)
            end = m.end()
            if name in ("frac", "dfrac", "tfrac"):
                a, end = _read_arg(s, end)
                b, end = _read_arg(s, end)
                out.append(f"({_convert_latex(a)}) / ({_convert_latex(b)})")
            elif name in ("binom", "dbinom", "tbinom"):
                a, end = _read_arg(s, end)
                b, end = _read_arg(s, end)
                out.append(f"C({_convert_latex(a)}, {_convert_latex(b)})")
            elif name == "sqrt":
                idx = ""
                if s.startswith("[", end):
                    close = s.find("]", end)
                    if close > 0:
                        idx = s[end + 1 : close]
                        end = close + 1
                a, end = _read_arg(s, end)
                prefix = "".join(_SUP_MAP.get(c, c) for c in idx) if idx else ""
                out.append(f"{prefix}√({_convert_latex(a)})")
            elif name in _TEXT_CMDS:
                a, end = _read_arg(s, end)
                out.append(_convert_latex(a))
            elif name in ("hspace", "vspace", "phantom", "hphantom", "vphantom"):
                _, end = _read_arg(s, end)
                out.append(" ")
            elif name in _DELIM_SIZE_CMDS:
                if end < n and s[end] == ".":
                    end += 1
            elif name in _SYMBOLS:
                out.append(_SYMBOLS[name])
            elif name in _FUNC_NAMES:
                out.append(name)
            elif name in _SPACE_CMDS:
                out.append(" ")
            elif name in _NOOP_CMDS:
                pass
            elif name in _ESCAPED:
                out.append(name)
            else:
                # Limpiar la diagonal invertida residual dejando el identificador limpio
                out.append(name if name != "\\" else "")
            i = end
        elif ch == "^" or ch == "_":
            is_sup = ch == "^"
            table = _SUP_MAP if is_sup else _SUB_MAP
            mark = "^" if is_sup else "_"
            j = i + 1
            if j < n and s[j] in "{\\":
                arg, end = _read_arg(s, j)
                out.append(_script(_convert_latex(arg), table, mark))
                i = end
                continue
            m_num = re.compile(r"-?\d+" if is_sup else r"\d+").match(s, j)
            tail = "".join(out)[-2:]
            prev = tail[-1:]
            prev2 = tail[-2:-1]
            if m_num and (is_sup or (prev and not prev2.isalpha() and (prev.isalnum() or prev in ")]}" or ord(prev) > 127))):
                out.append("".join(table[c] for c in m_num.group(0)))
                i = m_num.end()
            elif (
                j < n
                and s[j].isalpha()
                and (j + 1 >= n or not s[j + 1].isalnum())
                and (is_sup or (prev.isalpha() and not prev2.isalpha()))
                and s[j] in table
            ):
                out.append(table[s[j]])
                i = j + 1
            else:
                out.append(ch)
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def format_math_for_document(text: str) -> str:
    """
    Traduce expresiones LaTeX comunes a un formato cómodo y legible (Unicode) para PDF/Word:
      \\frac{a}{b} -> (a) / (b);  \\sqrt{x} -> √(x);  x^2 -> x²;  H_2O -> H₂O;
      \\alpha -> α;  \\int -> ∫;  \\leq -> ≤;  \\rightarrow -> →;  $...$ / $$...$$ -> sin delimitadores.
      Limpia por completo comandos de espaciado (\\,, \\;, \\:, \\!, \\quad, \\qquad),
      delimitadores (\\left, \\right), envoltorios de texto (\\text{...}, \\mathrm{...}, \\mathbf{...})
      y cualquier diagonal invertida \\ residual (ej. \\int 2x \\, dx -> ∫ 2x dx).
    """
    if not text:
        return "" if text is None else text
    s = str(text)
    if not _MATH_TRIGGER_RE.search(s):
        return s
    s = s.replace("\\$", "\x00")
    s = _DOLLAR_PAIR_RE.sub(lambda m: m.group(1) if m.group(1) is not None else m.group(2), s)
    s = s.replace("$$", "")
    s = s.replace("\\(", "").replace("\\)", "").replace("\\[", "").replace("\\]", "")
    s = _convert_latex(s)
    s = s.replace("\\", "")
    s = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")).strip()
    return s.replace("\x00", "$")


# ---------------------------------------------------------------------------
# Preguntas abiertas con varios incisos (a), b), c)) o saltos de línea
# ---------------------------------------------------------------------------
_LABEL_RE = re.compile(r"^\s*(\(?(?:[A-Za-z]|[ivxIVX]{2,4})\)|\d{1,2}\)|\d{1,2}\.(?=\s))\s*(.*)$", re.S)
_INLINE_MARK_RE = re.compile(r"(?<!\S)\(?([a-hA-H])\)\s*")


def split_stem_and_items(stem: str, sub_items=None):
    """
    Separa el enunciado en (texto_principal, incisos, auto_etiquetar).
    - Si hay `sub_items`, se usan tal cual.
    - Si el enunciado trae incisos corridos `a) ... b) ... c) ...` se parten en renglones.
    - Si trae saltos de línea, la primera línea es el enunciado y las demás son incisos.
    """
    stem = (stem or "").strip()
    items = [str(x).strip() for x in (sub_items or []) if str(x).strip()]
    if items:
        return stem, items, True

    matches = list(_INLINE_MARK_RE.finditer(stem))
    chain: list = []
    for m in matches:
        if not chain:
            if m.group(1).lower() == "a":
                chain = [m]
        elif m.group(1).lower() == chr(ord("a") + len(chain)):
            chain.append(m)
    if len(chain) >= 2:
        ends = [m.start() for m in chain[1:]] + [len(stem)]
        parts = [stem[m.end() : e].strip() for m, e in zip(chain, ends)]
        if all(parts):
            main = stem[: chain[0].start()].strip()
            letters = [m.group(1).lower() for m in chain]
            flat = [re.sub(r"\s*\n\s*", " ", p) for p in parts]
            return main, [f"{lt}) {p}" for lt, p in zip(letters, flat)], False

    lines = [ln.strip() for ln in stem.splitlines() if ln.strip()]
    if len(lines) > 1:
        first_labeled = next((k for k, ln in enumerate(lines) if _LABEL_RE.match(ln)), None)
        if first_labeled is not None:
            return "\n".join(lines[:first_labeled]), lines[first_labeled:], False
        return lines[0], lines[1:], False
    return stem, [], False


def stem_parts(q):
    """
    Devuelve (main_lines, items) listos para renderizar, con ecuaciones ya formateadas.
    items = lista de tuplas (etiqueta, texto), p. ej. ("a)", "Reduce el diagrama").
    Solo las preguntas abiertas se desglosan en incisos; las demás conservan sus saltos de línea.
    """
    stem = getattr(q, "stem", "") or ""
    if getattr(q, "type", None) == QuestionType.OPEN_QUESTION:
        main, raw_items, auto = split_stem_and_items(stem, getattr(q, "sub_items", None))
    else:
        main, raw_items, auto = stem.strip(), [], False

    main_lines = [format_math_for_document(ln.strip()) for ln in main.splitlines() if ln.strip()]
    items = []
    for idx, raw in enumerate(raw_items):
        m = _LABEL_RE.match(raw)
        if m:
            label, body = m.group(1), m.group(2)
        else:
            label, body = (f"{chr(97 + idx % 26)})" if auto else ""), raw
        items.append((label, format_math_for_document(body.strip())))
    return main_lines, items


# ---------------------------------------------------------------------------
# Imágenes en Base64 (compartido por PDF y Word)
# ---------------------------------------------------------------------------
def image_data_uri(b64: str) -> str:
    """Normaliza un Base64 puro o Data URI a Data URI válido para <img src>."""
    raw = (b64 or "").strip()
    if not raw:
        return ""
    return raw if raw.lower().startswith("data:") else f"data:image/png;base64,{raw}"


def load_image_bytes(b64: str):
    """
    Decodifica una imagen Base64 en memoria. Devuelve (bytes_png_o_jpg, ancho_px, alto_px)
    o None si no es una imagen legible. Formatos no soportados por ReportLab/Word
    (WebP, BMP raros, etc.) se convierten a PNG con Pillow.
    """
    if not b64 or not str(b64).strip():
        return None
    try:
        data = decode_base64_image(str(b64))
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(data)) as im:
            fmt = (im.format or "").upper()
            w, h = im.size
            if fmt in ("PNG", "JPEG", "GIF"):
                return data, w, h
            conv = io.BytesIO()
            im.convert("RGBA" if "A" in im.mode else "RGB").save(conv, format="PNG")
            return conv.getvalue(), w, h
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Fuente Unicode para símbolos matemáticos en ReportLab (Helvetica no los trae)
# ---------------------------------------------------------------------------
_MATH_FONT_NAME = "ExamMathSym"
_math_font_state: dict = {}
_PROBE_CHARS = "⁴₂√∫α≤→∑"


def _math_font_candidates() -> List[str]:
    cands = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]
    try:
        import matplotlib  # type: ignore

        cands.append(str(Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf" / "DejaVuSans.ttf"))
    except Exception:
        pass
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    cands += [str(win / n) for n in ("seguisym.ttf", "l_10646.ttf", "arial.ttf", "segoeui.ttf")]
    return cands


def _get_math_font() -> Optional[str]:
    """Registra (una sola vez) la mejor fuente TTF disponible con cobertura matemática."""
    if "name" in _math_font_state:
        return _math_font_state["name"]
    best_path, best_score = None, 0
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        for path in _math_font_candidates():
            if not os.path.isfile(path):
                continue
            try:
                font = TTFont(_MATH_FONT_NAME, path)
                score = sum(1 for c in _PROBE_CHARS if ord(c) in font.face.charToGlyph)
            except Exception:
                continue
            if score > best_score:
                best_path, best_score = path, score
            if score == len(_PROBE_CHARS):
                break
        if best_path and best_score >= 6:
            pdfmetrics.registerFont(TTFont(_MATH_FONT_NAME, best_path))
            _math_font_state["name"] = _MATH_FONT_NAME
            return _MATH_FONT_NAME
    except Exception:
        pass
    _math_font_state["name"] = None
    return None


_ASCII_ALT = {
    "√": "sqrt", "∫": "int", "∑": "sum", "∏": "prod", "≤": "<=", "≥": ">=", "≠": "!=", "→": "->",
    "←": "<-", "⇒": "=>", "⇔": "<=>", "↔": "<->", "∞": "inf", "≈": "~=", "≡": "==", "∂": "d",
    "∈": " in ", "−": "-", "⋯": "...", "…": "...", "∇": "nabla", "∠": "ang", "′": "'",
}
_ASCII_ALT.update({v: k for k, v in _GREEK.items()})
_ASCII_ALT.update({v: f"^{k}" for k, v in _SUP_MAP.items() if k != "−"})
_ASCII_ALT.update({v: f"_{k}" for k, v in _SUB_MAP.items() if k != "−"})


def _needs_symbol_font(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


def rl_markup(text: str, math: bool = True, line_breaks: bool = True) -> str:
    """
    Texto -> marcado seguro para Paragraph de ReportLab: traduce LaTeX, escapa XML,
    envuelve símbolos Unicode en la fuente matemática (o los degrada a ASCII si no hay fuente).
    """
    t = format_math_for_document(text) if math else (text or "")
    t = xml_escape(t)
    if line_breaks:
        t = t.replace("\r\n", "\n").replace("\n", "<br/>")
    if not any(_needs_symbol_font(c) for c in t):
        return t
    font = _get_math_font()
    out: List[str] = []
    run: List[str] = []

    def flush():
        if run:
            out.append(f"<font name='{font}'>{''.join(run)}</font>")
            run.clear()

    for c in t:
        if _needs_symbol_font(c):
            if font:
                run.append(c)
            else:
                out.append(_ASCII_ALT.get(c, "?"))
        else:
            flush()
            out.append(c)
    flush()
    return "".join(out)



_jinja_env.filters["math"] = format_math_for_document
_jinja_env.globals["stem_parts"] = stem_parts
_jinja_env.globals["img_uri"] = image_data_uri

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
        spaceAfter=3,
        keepWithNext=True,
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
    style_subitem = ParagraphStyle(
        "ExamSubItem",
        parent=style_option,
        leftIndent=34,
        firstLineIndent=-16,
        spaceAfter=2,
    )
    style_equation = ParagraphStyle(
        "ExamEquation",
        parent=style_normal,
        fontSize=11.5,
        leading=16,
        alignment=1,
        textColor=slate_dark,
    )
    style_note = ParagraphStyle(
        "ExamNote",
        parent=style_small,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )

    max_width = 88 * mm
    max_height = 36 * mm
    max_img_w = max_width
    max_img_h = max_height

    for q in case.questions:
        stem_flowables = []
        eq_flowables = []
        img_flowables = []
        caption_flowables = []
        answer_flowables = []

        main_lines, sub_items = stem_parts(q)
        stem_text = rl_markup("\n".join(main_lines), math=False)
        stem_markup = (
            f"{q.number}. {stem_text} "
            f"<font size='8' color='#64748B'>[{xml_escape(q.topic)}]</font>"
        )
        stem_flowables.append(Paragraph(stem_markup, style_stem))

        # Ecuación destacada y centrada
        equation = getattr(q, "equation_latex", None)
        if equation and str(equation).strip():
            eq_tbl = Table(
                [[Paragraph(rl_markup(str(equation).strip()), style_equation)]],
                colWidths=[usable_width * 0.8],
                hAlign="CENTER",
            )
            eq_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), bg_light),
                        ("BOX", (0, 0), (-1, -1), 0.6, slate_border),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            eq_flowables.extend([Spacer(1, 1.5), eq_tbl, Spacer(1, 3)])

        # Imagen / diagrama (Base64 en memoria) — dimensiones compactas para ahorrar papel
        img_data = load_image_bytes(getattr(q, "image_base64", None) or "")
        if img_data:
            raw_bytes, px_w, px_h = img_data
            try:
                ratio = min(max_width / px_w, max_height / px_h)
                img_flow = RLImage(io.BytesIO(raw_bytes), width=px_w * ratio, height=px_h * ratio)
                img_flow.hAlign = "CENTER"
                img_flowables.extend([Spacer(1, 1.5), img_flow, Spacer(1, 2)])
            except Exception:
                pass

        # Nota / texto complementario / pie de figura / lectura
        caption = getattr(q, "image_caption", None)
        if caption and str(caption).strip():
            note_tbl = Table(
                [[Paragraph(rl_markup(str(caption).strip()), style_note)]],
                colWidths=[usable_width - 0.6 * cm],
                hAlign="CENTER",
            )
            note_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                        ("LINEBEFORE", (0, 0), (0, -1), 3, celeste),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            caption_flowables.extend([note_tbl, Spacer(1, 3)])

        if q.type == QuestionType.MULTIPLE_CHOICE:
            for opt in q.options:
                opt_markup = f"<b>{opt.letter.lower()})</b> {rl_markup(opt.text)}"
                answer_flowables.append(Paragraph(opt_markup, style_option))
        elif q.type == QuestionType.TRUE_FALSE:
            answer_flowables.append(
                Paragraph(
                    "( &nbsp;&nbsp;&nbsp; ) <b>Verdadero</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "
                    "( &nbsp;&nbsp;&nbsp; ) <b>Falso</b>",
                    style_option,
                )
            )
        else:
            # Incisos a), b), c): cada uno en su propio renglón con sangría
            for label, body in sub_items:
                label_html = f"<b>{xml_escape(label)}</b>&nbsp;&nbsp;" if label else ""
                answer_flowables.append(Paragraph(f"{label_html}{rl_markup(body, math=False)}", style_subitem))
            for _ in range(q.open_lines):
                answer_flowables.append(
                    KeepTogether(
                        [
                            Spacer(1, 10),
                            HRFlowable(
                                width="96%",
                                thickness=0.6,
                                color=colors.HexColor("#94A3B8"),
                                dash=(2, 2),
                            ),
                        ]
                    )
                )

        has_image = bool(img_flowables)
        has_caption = bool(caption_flowables)
        is_multi_open = q.type == QuestionType.OPEN_QUESTION and (bool(sub_items) or getattr(q, "open_lines", 0) > 1)

        if has_image or has_caption or is_multi_open:
            # Agrupar en KeepTogether solo el encabezado + primer elemento visual,
            # dejando incisos, lectura o renglones punteados fluir en la hoja actual.
            head_flowables = list(stem_flowables) + list(eq_flowables)
            tail_flowables = []
            if has_image:
                head_flowables.extend(img_flowables)
                tail_flowables.extend(caption_flowables)
                tail_flowables.extend(answer_flowables)
            elif has_caption:
                if not eq_flowables and len(str(caption).strip()) <= 240:
                    head_flowables.extend(caption_flowables)
                else:
                    tail_flowables.extend(caption_flowables)
                tail_flowables.extend(answer_flowables)
            else:
                if answer_flowables:
                    head_flowables.append(answer_flowables[0])
                    tail_flowables.extend(answer_flowables[1:])
            story.append(KeepTogether(head_flowables))
            story.extend(tail_flowables)
            story.append(Spacer(1, 6))
        else:
            q_flow = stem_flowables + eq_flowables + answer_flowables + [Spacer(1, 6)]
            story.append(KeepTogether(q_flow))
    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buf.getvalue()


def _key_cell_markup(q) -> str:
    """Criterio de evaluación + incisos a resolver (solo preguntas abiertas) para la Hoja Maestra."""
    markup = rl_markup(q.correct_text or "")
    if q.type == QuestionType.OPEN_QUESTION:
        _, sub_items = stem_parts(q)
        if sub_items:
            rows = "".join(
                f"<br/><font size='8' color='#475569'><b>{xml_escape(lb)}</b> {rl_markup(bd, math=False)}</font>"
                for lb, bd in sub_items
            )
            markup += f"<br/><font size='8' color='#475569'><i>Incisos a resolver:</i></font>{rows}"
    return markup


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
                    Paragraph(_key_cell_markup(q), style_cell),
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


# Alias de compatibilidad con el nombre del motor nativo ReportLab
_generate_exam_pdf_reportlab = _render_exam_reportlab
