"""
Activos Institucionales BUAP y Banco de Reactivos de Demostración.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path
from typing import Dict, List
from PIL import Image, ImageDraw

from backend.models.schemas import QuestionItem, QuestionType

BUAP_NAVY_HEX = "#003B5C"
BUAP_CELESTE_HEX = "#009CDE"
BUAP_NAVY_RGB = (0, 59, 92)
BUAP_CELESTE_RGB = (0, 156, 222)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
OFFICIAL_LOGO_PNG_PATH = ASSETS_DIR / "logo_buap.png"
OFFICIAL_LOGO_SVG_PATH = ASSETS_DIR / "logo_buap.svg"


@lru_cache(maxsize=1)
def get_buap_shield_png_bytes() -> bytes:
    """
    Retorna el escudo oficial de la BUAP en formato PNG con disco blanco circular
    de alto contraste para que luzca nítido tanto sobre fondos Azul Marino (#003B5C)
    en PDF/Word como sobre fondos claros.
    """
    if OFFICIAL_LOGO_PNG_PATH.exists():
        raw_bytes = OFFICIAL_LOGO_PNG_PATH.read_bytes()
        try:
            src = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
            pad = 28
            w, h = src.size
            size = max(w, h) + pad * 2
            canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
            draw = ImageDraw.Draw(canvas)
            # Círculo blanco puro con borde celeste institucional fino
            draw.ellipse(
                [(4, 4), (size - 5, size - 5)],
                fill=(255, 255, 255, 255),
                outline=BUAP_CELESTE_RGB + (255,),
                width=6,
            )
            offset = ((size - w) // 2, (size - h) // 2)
            canvas.paste(src, offset, src)
            out = io.BytesIO()
            canvas.save(out, format="PNG")
            return out.getvalue()
        except Exception:
            return raw_bytes

    # Respaldo en caso de que el archivo no exista en disco
    img = Image.new("RGBA", (240, 240), (255, 255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@lru_cache(maxsize=1)
def get_buap_shield_raw_png_bytes() -> bytes:
    """Retorna el PNG transparente original del escudo oficial BUAP."""
    if OFFICIAL_LOGO_PNG_PATH.exists():
        return OFFICIAL_LOGO_PNG_PATH.read_bytes()
    return get_buap_shield_png_bytes()


@lru_cache(maxsize=1)
def get_buap_shield_data_uri() -> str:
    """Retorna el escudo oficial BUAP con medallón blanco como Data URI Base64 PNG."""
    b64 = base64.b64encode(get_buap_shield_png_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


@lru_cache(maxsize=1)
def get_buap_shield_raw_data_uri() -> str:
    """Retorna el escudo oficial BUAP transparente original como Data URI Base64 PNG."""
    b64 = base64.b64encode(get_buap_shield_raw_png_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def decode_base64_image(data_uri_or_b64: str) -> bytes:
    """Decodifica una cadena Base64 o Data URI de imagen a bytes puros en RAM."""
    raw = data_uri_or_b64.strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    return base64.b64decode(raw)


def _computacion_base_bank() -> List[QuestionItem]:
    """
    Retorna un banco de preguntas académico de demostración de la Facultad de Ciencias de la Computación BUAP
    con 18 reactivos distribuidos en 3 temas y las 3 modalidades (Opción Múltiple, Verdadero/Falso y Abierta).
    """
    return [
        # --- TEMA 1: Sistemas Operativos (6 reactivos) ---
        QuestionItem(
            id="q-so-1",
            topic="Sistemas Operativos",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Cuál algoritmo de planificación de CPU asigna el procesador al proceso con la ráfaga de CPU restante más corta y es apropiativo?",
            options=[
                "FCFS (First-Come, First-Served)",
                "SRTF (Shortest Remaining Time First)",
                "Round Robin con quantum fijo",
                "Planificación por Lotes Secuenciales",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-so-2",
            topic="Sistemas Operativos",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Qué estructura de datos mantiene el kernel para describir el estado, registros, prioridad y espacio de direcciones de cada proceso activo?",
            options=[
                "Tabla de Inodos Maestro (MIT)",
                "Bloque de Control de Proceso (PCB)",
                "Vector de Interrupciones de Usuario",
                "Segmento de Pila Compartida",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-so-3",
            topic="Sistemas Operativos",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Cuál de las siguientes NO es una de las cuatro condiciones necesarias de Coffman para que ocurra un interbloqueo (Deadlock)?",
            options=[
                "Exclusión mutua",
                "Retención y espera (Hold and Wait)",
                "Espera circular",
                "Paginación por demanda",
            ],
            correct_answer="D",
            points=1.0,
        ),
        QuestionItem(
            id="q-so-4",
            topic="Sistemas Operativos",
            type=QuestionType.TRUE_FALSE,
            stem="Un hilo (thread) dentro de un mismo proceso comparte el segmento de código y datos globales con los demás hilos del proceso, pero posee su propia pila (stack) y contador de programa.",
            options=["Verdadero", "Falso"],
            correct_answer="Verdadero",
            points=1.0,
        ),
        QuestionItem(
            id="q-so-5",
            topic="Sistemas Operativos",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="En un sistema de memoria virtual paginada, ¿cómo se denomina el fenómeno en el que el sistema invierte más tiempo intercambiando páginas entre RAM y disco que ejecutando instrucciones útiles?",
            options=[
                "Fragmentación interna",
                "Hiperpaginación (Thrashing)",
                "Inversión de prioridad",
                "Spooling asíncrono",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-so-6",
            topic="Sistemas Operativos",
            type=QuestionType.OPEN_QUESTION,
            stem="Explique la diferencia técnica entre un semáforo binario y un monitor de concurrencia, e indique un caso práctico de sincronización.",
            options=[],
            correct_answer="Debe mencionar que el semáforo utiliza operaciones atómicas wait/signal de bajo nivel propensas a errores de orden, mientras que el monitor encapsula variables compartidas, procedimientos y variables de condición garantizando exclusión mutua implícita.",
            open_lines=4,
            points=2.0,
        ),
        # --- TEMA 2: Arquitectura de Computadoras (6 reactivos) ---
        QuestionItem(
            id="q-arq-1",
            topic="Arquitectura de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Qué componente de la Unidad Central de Procesamiento (CPU) se encarga de decodificar las instrucciones y generar las señales de control hacia el camino de datos?",
            options=[
                "Unidad Aritmético-Lógica (ALU)",
                "Unidad de Control (CU)",
                "Buffer de Traducción Anticipada (TLB)",
                "Controlador de Acceso Directo a Memoria (DMA)",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-arq-2",
            topic="Arquitectura de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="En una arquitectura segmentada (pipeline) RISC clásica de 5 etapas, ¿cuál es el orden correcto de ejecución de una instrucción?",
            options=[
                "IF -> ID -> EX -> MEM -> WB",
                "ID -> IF -> MEM -> EX -> WB",
                "IF -> EX -> ID -> WB -> MEM",
                "WB -> MEM -> EX -> ID -> IF",
            ],
            correct_answer="A",
            points=1.0,
        ),
        QuestionItem(
            id="q-arq-3",
            topic="Arquitectura de Computadoras",
            type=QuestionType.TRUE_FALSE,
            stem="La memoria caché L1 tiene mayor capacidad de almacenamiento pero mayor latencia de acceso que la memoria caché L3.",
            options=["Verdadero", "Falso"],
            correct_answer="Falso",
            points=1.0,
        ),
        QuestionItem(
            id="q-arq-4",
            topic="Arquitectura de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Qué principio de localidad aprovecha la memoria caché cuando trae un bloque completo de palabras contiguas tras ocurrir un fallo de caché (cache miss)?",
            options=[
                "Localidad espacial",
                "Localidad temporal",
                "Localidad secuencial de E/S",
                "Localidad de registros",
            ],
            correct_answer="A",
            points=1.0,
        ),
        QuestionItem(
            id="q-arq-5",
            topic="Arquitectura de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Cuál es la representación en complemento a dos (8 bits) del número decimal negativo -18?",
            options=[
                "11101110",
                "10010010",
                "11101101",
                "00010010",
            ],
            correct_answer="A",
            points=1.0,
        ),
        QuestionItem(
            id="q-arq-6",
            topic="Arquitectura de Computadoras",
            type=QuestionType.OPEN_QUESTION,
            stem="Describa qué es un riesgo de datos (Data Hazard) en un procesador con pipeline y cómo la técnica de adelantamiento (Forwarding / Bypassing) evita detener el cauce.",
            options=[],
            correct_answer="Un riesgo de datos ocurre cuando una instrucción depende del resultado de una instrucción previa que aún no ha llegado a la etapa WB. El forwarding redirige el resultado directamente desde la salida de la ALU/MEM hacia la entrada de la etapa EX de la instrucción dependiente.",
            open_lines=4,
            points=2.0,
        ),
        # --- TEMA 3: Redes de Computadoras (6 reactivos) ---
        QuestionItem(
            id="q-red-1",
            topic="Redes de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿En qué capa del modelo de referencia OSI operan los enrutadores (routers) para tomar decisiones de encaminamiento basadas en direcciones lógicas IP?",
            options=[
                "Capa 2 - Enlace de Datos",
                "Capa 3 - Red",
                "Capa 4 - Transporte",
                "Capa 7 - Aplicación",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-red-2",
            topic="Redes de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Cuál es la secuencia de mensajes utilizada por el protocolo TCP durante el establecimiento de conexión (Three-Way Handshake)?",
            options=[
                "SYN -> SYN-ACK -> ACK",
                "ACK -> SYN -> FIN",
                "HELLO -> ESTABLISH -> DATA",
                "SYN -> ACK -> FIN-ACK",
            ],
            correct_answer="A",
            points=1.0,
        ),
        QuestionItem(
            id="q-red-3",
            topic="Redes de Computadoras",
            type=QuestionType.TRUE_FALSE,
            stem="El protocolo UDP garantiza la entrega ordenada de segmentos y retransmite automáticamente los paquetes perdidos en la red.",
            options=["Verdadero", "Falso"],
            correct_answer="Falso",
            points=1.0,
        ),
        QuestionItem(
            id="q-red-4",
            topic="Redes de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="Dada la subred IPv4 192.168.10.0/26, ¿cuántas direcciones IP utilizables para hosts existen en dicha subred?",
            options=[
                "62 hosts utilizables",
                "64 hosts utilizables",
                "30 hosts utilizables",
                "126 hosts utilizables",
            ],
            correct_answer="A",
            points=1.0,
        ),
        QuestionItem(
            id="q-red-5",
            topic="Redes de Computadoras",
            type=QuestionType.MULTIPLE_CHOICE,
            stem="¿Qué protocolo de red se encarga de resolver una dirección IPv4 conocida en su correspondiente dirección física MAC dentro de una red de área local?",
            options=[
                "DNS (Domain Name System)",
                "ARP (Address Resolution Protocol)",
                "ICMP (Internet Control Message Protocol)",
                "DHCP (Dynamic Host Configuration Protocol)",
            ],
            correct_answer="B",
            points=1.0,
        ),
        QuestionItem(
            id="q-red-6",
            topic="Redes de Computadoras",
            type=QuestionType.OPEN_QUESTION,
            stem="Explique el funcionamiento del protocolo DNS cuando un navegador solicita resolver un dominio por primera vez y diferencie entre consulta recursiva e iterativa.",
            options=[],
            correct_answer="En la consulta recursiva el cliente pide al resolver local la respuesta final; en la iterativa el resolver consulta jerárquicamente a los servidores raíz, TLD y autoritativos recibiendo referencias hasta obtener el registro A/AAAA.",
            open_lines=4,
            points=2.0,
        ),
    ]



# ---------------------------------------------------------------------------
# Bancos de ejemplo por materia (Punto 2 de la revisión)
# ---------------------------------------------------------------------------
def _mc(qid: str, topic: str, stem: str, options: List[str], correct: str, **extra) -> QuestionItem:
    return QuestionItem(
        id=qid, topic=topic, type=QuestionType.MULTIPLE_CHOICE, stem=stem,
        options=options, correct_answer=correct, points=1.0, **extra,
    )


def _tf(qid: str, topic: str, stem: str, correct: str, **extra) -> QuestionItem:
    return QuestionItem(
        id=qid, topic=topic, type=QuestionType.TRUE_FALSE, stem=stem,
        options=["Verdadero", "Falso"], correct_answer=correct, points=1.0, **extra,
    )


def _oq(qid: str, topic: str, stem: str, guide: str, sub_items: List[str], **extra) -> QuestionItem:
    return QuestionItem(
        id=qid, topic=topic, type=QuestionType.OPEN_QUESTION, stem=stem,
        options=[], correct_answer=guide, sub_items=sub_items,
        open_lines=extra.pop("open_lines", 6), points=extra.pop("points", 3.0), **extra,
    )


# Datos extra (incisos / ecuaciones) para los reactivos originales de Computación
_COMPUTACION_EXTRAS: Dict[str, Dict[str, object]] = {
    "q-so-6": {
        "sub_items": [
            "a) Define qué es un semáforo binario.",
            "b) Define qué es un monitor de concurrencia.",
            "c) Describe un caso práctico de sincronización donde usarías uno de los dos.",
        ],
        "open_lines": 6,
        "points": 3.0,
    },
    "q-arq-6": {
        "sub_items": [
            "a) Explica qué es un riesgo de datos (Data Hazard).",
            "b) Explica cómo funciona el adelantamiento (Forwarding).",
            "c) Muestra con un ejemplo de dos instrucciones cuándo se necesita.",
        ],
        "open_lines": 6,
        "points": 3.0,
    },
    "q-red-6": {
        "sub_items": [
            "a) Describe los pasos de una resolución DNS por primera vez.",
            "b) Diferencia entre consulta recursiva e iterativa.",
            "c) Indica qué papel tiene la caché del resolver.",
        ],
        "open_lines": 6,
        "points": 3.0,
    },
    "q-red-4": {"equation_latex": "2^{6} - 2 = 62"},
    "q-arq-5": {"equation_latex": "-18_{10} = ?_{2}"},
}


def _computacion_bank() -> List[QuestionItem]:
    bank = []
    for q in _computacion_base_bank():
        extras = _COMPUTACION_EXTRAS.get(q.id)
        bank.append(q.model_copy(update=extras) if extras else q)
    return bank


def _matematicas_bank() -> List[QuestionItem]:
    a, c, g = "Álgebra", "Cálculo Diferencial e Integral", "Trigonometría y Geometría"
    return [
        _mc("q-mat-1", a, "¿Cuál es la solución de la ecuación lineal 2x + 6 = 14?",
            ["x = 3", "x = 4", "x = 5", "x = 10"], "B", equation_latex="2x + 6 = 14"),
        _mc("q-mat-2", a, "¿Cuáles son las raíces de la ecuación cuadrática indicada?",
            ["x = 1 y x = 6", "x = 2 y x = 3", "x = -2 y x = -3", "x = 5 y x = 6"], "B",
            equation_latex="x^{2} - 5x + 6 = 0"),
        _tf("q-mat-3", a, "La igualdad (a + b)² = a² + b² es válida para cualesquiera números reales a y b.", "Falso",
            equation_latex="(a + b)^{2} = a^{2} + b^{2}"),
        _oq("q-mat-4", a, "Resuelve el siguiente sistema de ecuaciones lineales.",
            "x = 4, y = 3. Se suman las ecuaciones: 2x = 8; luego y = 7 - 4 = 3.",
            ["a) Despeja una variable de la primera ecuación.",
             "b) Sustituye en la segunda ecuación y encuentra los valores de x y de y.",
             "c) Comprueba tu resultado en ambas ecuaciones."],
            equation_latex="x + y = 7 ;  x - y = 1"),
        _mc("q-mat-5", c, "¿Cuál es la derivada de la función f(x)?",
            ["6x + 2", "3x + 2", "6x² + 2", "3x² + 2x"], "A", equation_latex="f(x) = 3x^{2} + 2x"),
        _mc("q-mat-6", c, "Calcula la integral indefinida indicada.",
            ["x² + C", "2x² + C", "2 + C", "x + C"], "A", equation_latex="\\int 2x \\, dx"),
        _tf("q-mat-7", c, "La derivada de una función constante es siempre igual a cero.", "Verdadero",
            equation_latex="\\frac{d}{dx}(k) = 0"),
        _oq("q-mat-8", c, "Analiza la función dada.",
            "f'(x) = 3x² - 3; puntos críticos x = -1 y x = 1; f''(x) = 6x: máximo local en x = -1 y mínimo local en x = 1.",
            ["a) Obtén la primera derivada f'(x).",
             "b) Encuentra los puntos críticos.",
             "c) Clasifícalos como máximos o mínimos con la segunda derivada."],
            equation_latex="f(x) = x^{3} - 3x"),
        _mc("q-mat-9", g, "¿Cuál identidad trigonométrica fundamental es correcta?",
            ["sen θ + cos θ = 1", "sen² θ + cos² θ = 1", "sen² θ - cos² θ = 1", "tan θ = cos θ / sen θ"], "B",
            equation_latex="\\sin^{2}\\theta + \\cos^{2}\\theta = 1"),
        _mc("q-mat-10", g, "Un triángulo rectángulo tiene catetos de 3 cm y 4 cm. ¿Cuánto mide su hipotenusa?",
            ["5 cm", "7 cm", "12 cm", "25 cm"], "A", equation_latex="c^{2} = a^{2} + b^{2}"),
        _tf("q-mat-11", g, "En un triángulo rectángulo, la hipotenusa es siempre el lado de mayor longitud.", "Verdadero"),
        _oq("q-mat-12", g, "Un círculo tiene radio r = 5 cm.",
            "a) A = 25π cm² ≈ 78.54 cm²; b) P = 10π cm ≈ 31.42 cm; c) Sector de 90°: 25π/4 ≈ 19.63 cm².",
            ["a) Calcula su área.",
             "b) Calcula su perímetro (circunferencia).",
             "c) Calcula el área de un sector circular de 90°."],
            equation_latex="A = \\pi r^{2}"),
    ]


def _quimica_bank() -> List[QuestionItem]:
    e, r, t = "Estequiometría", "Reacciones Químicas", "Estructura Atómica y Tabla Periódica"
    return [
        _mc("q-qui-1", e, "¿Cuál es la masa molar del agua (H₂O)? (H = 1 g/mol, O = 16 g/mol)",
            ["16 g/mol", "18 g/mol", "20 g/mol", "34 g/mol"], "B", equation_latex="M(H_2O) = 2(1) + 16"),
        _mc("q-qui-2", e, "¿Cuántos moles hay en 36 g de agua (M = 18 g/mol)?",
            ["1 mol", "2 mol", "3 mol", "4 mol"], "B", equation_latex="n = \\frac{m}{M}"),
        _tf("q-qui-3", e, "En una reacción química balanceada se conserva la masa total de los reactivos y productos.", "Verdadero"),
        _oq("q-qui-4", e, "Se hacen reaccionar 4 mol de hidrógeno con oxígeno suficiente para formar agua.",
            "a) 2 mol de O₂; b) 4 mol de H₂O; c) 4 mol × 18 g/mol = 72 g de agua.",
            ["a) ¿Cuántos moles de O₂ se necesitan?",
             "b) ¿Cuántos moles de H₂O se producen?",
             "c) ¿Qué masa de agua se obtiene?"],
            equation_latex="2 H_2 + O_2 \\rightarrow 2 H_2O"),
        _mc("q-qui-5", r, "La reacción CH₄ + 2 O₂ → CO₂ + 2 H₂O es una reacción de:",
            ["Síntesis", "Descomposición", "Combustión", "Doble desplazamiento"], "C",
            equation_latex="CH_4 + 2 O_2 \\rightarrow CO_2 + 2 H_2O"),
        _mc("q-qui-6", r, "¿Cuál es el pH de una disolución de HCl 0.001 M (ácido fuerte)?",
            ["1", "3", "7", "11"], "B", equation_latex="pH = -\\log[H^+]"),
        _tf("q-qui-7", r, "Un ácido fuerte se disocia completamente al disolverse en agua.", "Verdadero"),
        _oq("q-qui-8", r, "Considera la oxidación del hierro con oxígeno del aire.",
            "a) 4 Fe + 3 O₂ → 2 Fe₂O₃; b) Síntesis; c) El Fe se oxida (pierde e⁻) y el O₂ se reduce (gana e⁻).",
            ["a) Balancea la ecuación química.",
             "b) Clasifica el tipo de reacción.",
             "c) Identifica qué especie se oxida y cuál se reduce."],
            equation_latex="Fe + O_2 \\rightarrow Fe_2O_3"),
        _mc("q-qui-9", t, "El número atómico (Z) de un elemento indica la cantidad de:",
            ["Neutrones", "Protones", "Protones más neutrones", "Electrones de valencia"], "B"),
        _mc("q-qui-10", t, "Los gases nobles se ubican en el grupo:",
            ["1", "17", "18", "2"], "C"),
        _tf("q-qui-11", t, "El enlace iónico se forma por la transferencia de electrones entre un metal y un no metal.", "Verdadero"),
        _oq("q-qui-12", t, "Analiza el sodio (Z = 11) y el cloro (Z = 17).",
            "a) Na: 1s² 2s² 2p⁶ 3s¹; Cl: 1s² 2s² 2p⁶ 3s² 3p⁵; b) Iónico; c) El Na cede 1 e⁻ y el Cl lo acepta para completar su octeto.",
            ["a) Escribe la configuración electrónica de ambos.",
             "b) ¿Qué tipo de enlace forman en el NaCl?",
             "c) Explica cómo se forma ese enlace."]),
    ]


def _fisica_bank() -> List[QuestionItem]:
    k, d, s = "Cinemática", "Dinámica y Energía", "Sistemas de Control"
    return [
        _mc("q-fis-1", k, "Un móvil con MRU viaja a 20 m/s durante 5 s. ¿Qué distancia recorre?",
            ["4 m", "25 m", "100 m", "400 m"], "C", equation_latex="d = v \\cdot t"),
        _mc("q-fis-2", k, "Un objeto cae libremente desde el reposo (g = 10 m/s²). ¿Qué velocidad tiene a los 2 s?",
            ["10 m/s", "20 m/s", "40 m/s", "5 m/s"], "B", equation_latex="v = g \\cdot t"),
        _tf("q-fis-3", k, "En un movimiento rectilíneo uniformemente acelerado (MRUA) la aceleración es constante.", "Verdadero"),
        _oq("q-fis-4", k, "Un auto parte del reposo con aceleración constante de 2 m/s² durante 10 s.",
            "a) v = 20 m/s; b) d = 100 m; c) velocidad media = 10 m/s.",
            ["a) Calcula su velocidad final.",
             "b) Calcula la distancia recorrida.",
             "c) Calcula su velocidad media."],
            equation_latex="d = v_0 t + \\frac{1}{2} a t^{2}"),
        _mc("q-fis-5", d, "¿Qué fuerza neta se requiere para acelerar una masa de 5 kg a 3 m/s²?",
            ["8 N", "15 N", "1.67 N", "2 N"], "B", equation_latex="F = m \\cdot a"),
        _mc("q-fis-6", d, "El enunciado «a toda acción corresponde una reacción igual y opuesta» es la:",
            ["Primera ley de Newton", "Segunda ley de Newton", "Tercera ley de Newton", "Ley de la gravitación"], "C"),
        _tf("q-fis-7", d, "La energía cinética de un cuerpo es proporcional al cuadrado de su velocidad.", "Verdadero",
            equation_latex="E_c = \\frac{1}{2} m v^{2}"),
        _oq("q-fis-8", d, "Un bloque de 2 kg descansa sobre una superficie sin fricción y se empuja con una fuerza de 10 N.",
            "a) Diagrama con peso, normal y fuerza aplicada; b) a = 5 m/s²; c) v = 20 m/s.",
            ["a) Dibuja el diagrama de cuerpo libre.",
             "b) Calcula la aceleración del bloque.",
             "c) Calcula su velocidad después de 4 s."]),
        _mc("q-fis-9", s, "La función de transferencia de un sistema lineal se define (condiciones iniciales cero) como:",
            ["Y(s) / X(s)", "X(s) / Y(s)", "Y(s) · X(s)", "Y(s) − X(s)"], "A",
            equation_latex="G(s) = \\frac{Y(s)}{X(s)}"),
        _mc("q-fis-10", s, "Dos bloques G₁(s) y G₂(s) conectados en serie equivalen a un solo bloque:",
            ["G₁ + G₂", "G₁ · G₂", "G₁ / G₂", "G₁ − G₂"], "B"),
        _tf("q-fis-11", s, "En un lazo cerrado con retroalimentación negativa, la función de transferencia es T = G / (1 + G·H).", "Verdadero",
            equation_latex="T(s) = \\frac{G(s)}{1 + G(s)H(s)}"),
        _oq("q-fis-12", s,
            "Observa el diagrama de bloques: G₁ y G₂ están en serie en el camino directo y H(s) realimenta la salida con signo negativo.",
            "a) Se combinan G₁ y G₂ en serie: G = G₁G₂; b) T(s) = G₁G₂ / (1 + G₁G₂H); c) Un solo bloque G₁G₂ en el camino directo con H en la realimentación.",
            ["a) Reduce el diagrama de bloques.",
             "b) Saca la función de transferencia T(s) = Y(s)/R(s).",
             "c) Redibújalo en su forma equivalente."],
            equation_latex="T(s) = \\frac{G_1 G_2}{1 + G_1 G_2 H}",
            image_caption="Diagrama: R(s) → [G₁] → [G₂] → Y(s), con realimentación negativa H(s) de Y(s) hacia el sumador."),
    ]


_LECTURA_AGUA = (
    "Lectura: «El agua es esencial para la vida. Sin embargo, el 97 % del agua del planeta es salada y solo una "
    "pequeña parte está disponible como agua dulce. Por ello, cuidar cada gota es una responsabilidad de todos.»"
)


def _espanol_bank() -> List[QuestionItem]:
    c, o, r = "Comprensión Lectora", "Ortografía y Gramática", "Redacción Académica"
    return [
        _mc("q-esp-1", c, "Según la lectura, ¿cuál es la idea principal del texto?",
            ["El agua salada es mejor que la dulce.",
             "Es necesario cuidar el agua dulce porque es escasa.",
             "El planeta tiene poca agua en total.",
             "El agua solo es importante para las plantas."], "B", image_caption=_LECTURA_AGUA),
        _mc("q-esp-2", c, "En la lectura, la palabra «responsabilidad» puede sustituirse por:",
            ["Deseo", "Obligación", "Privilegio", "Costumbre"], "B", image_caption=_LECTURA_AGUA),
        _tf("q-esp-3", c, "De acuerdo con la lectura, la mayor parte del agua del planeta es dulce.", "Falso",
            image_caption=_LECTURA_AGUA),
        _oq("q-esp-4", c, "Con base en la lectura, responde lo que se pide.",
            "a) Cuidar el agua dulce porque es escasa; b) 97 % es salada y solo una pequeña parte es dulce; c) Respuesta libre coherente con el texto.",
            ["a) Escribe con tus palabras la idea principal.",
             "b) Menciona dos datos del texto que la respaldan.",
             "c) Redacta una conclusión propia de dos o tres renglones."],
            image_caption=_LECTURA_AGUA),
        _mc("q-esp-5", o, "¿Cuál de las siguientes palabras está escrita correctamente con tilde?",
            ["cancion", "canción", "cáncion", "cancíon"], "B"),
        _mc("q-esp-6", o, "En la oración «Los estudiantes leyeron el artículo», ¿cuál es el sujeto?",
            ["el artículo", "leyeron", "Los estudiantes", "leyeron el artículo"], "C"),
        _tf("q-esp-7", o, "El pretérito perfecto simple (por ejemplo, «escribió») expresa acciones ya terminadas.", "Verdadero"),
        _oq("q-esp-8", o, "Lee la oración: «Ayer nosotros fuimos a la biblioteca y busque los libro necesarios.»",
            "a) «busque» (debe ser «busqué») y «los libro» (debe ser «los libros»); b) «Ayer fuimos a la biblioteca y busqué los libros necesarios.»; c) Concordancia de número y conjugación en primera persona.",
            ["a) Identifica los errores de la oración.",
             "b) Reescríbela correctamente.",
             "c) Explica la regla gramatical aplicada."]),
        _mc("q-esp-9", r, "En un ensayo, la tesis es:",
            ["Un resumen de las fuentes consultadas",
             "La postura principal que el autor defiende",
             "La lista de referencias",
             "El título del trabajo"], "B"),
        _mc("q-esp-10", r, "¿Qué conector expresa causa?",
            ["sin embargo", "porque", "además", "en cambio"], "B"),
        _tf("q-esp-11", r, "Toda cita textual en un trabajo académico debe indicar su fuente.", "Verdadero"),
        _oq("q-esp-12", r, "Redacta un párrafo argumentativo sobre el uso de la inteligencia artificial en la escuela.",
            "Debe incluir una tesis clara, al menos dos argumentos y una conclusión con conector lógico.",
            ["a) Enuncia tu tesis en una oración.",
             "b) Desarrolla dos argumentos que la apoyen.",
             "c) Cierra con una conclusión que use un conector (por lo tanto, en consecuencia...)."],
            open_lines=8),
    ]


@lru_cache(maxsize=1)
def _muestra_diagram_data_uri() -> str:
    """Diagrama limpio de bloques (Entrada → CPU ⇄ Memoria → Salida) como PNG en Data URI Base64."""
    from PIL import ImageFont

    w, h = 760, 300
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    font = None
    for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            font = ImageFont.truetype(name, 20)
            break
        except Exception:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=20)
        except Exception:
            font = ImageFont.load_default()

    def block(x: int, y: int, bw: int, bh: int, label: str, fill: tuple) -> None:
        d.rounded_rectangle((x, y, x + bw, y + bh), radius=12, fill=fill, outline=BUAP_NAVY_RGB, width=3)
        tw = d.textlength(label, font=font)
        d.text((x + (bw - tw) / 2, y + bh / 2 - 12), label, fill="white" if fill == BUAP_NAVY_RGB else BUAP_NAVY_RGB, font=font)

    def arrow(x1: int, y1: int, x2: int, y2: int) -> None:
        d.line((x1, y1, x2, y2), fill=BUAP_NAVY_RGB, width=4)
        if x2 > x1:
            d.polygon([(x2, y2), (x2 - 14, y2 - 8), (x2 - 14, y2 + 8)], fill=BUAP_NAVY_RGB)
        elif x2 < x1:
            d.polygon([(x2, y2), (x2 + 14, y2 - 8), (x2 + 14, y2 + 8)], fill=BUAP_NAVY_RGB)
        elif y2 > y1:
            d.polygon([(x2, y2), (x2 - 8, y2 - 14), (x2 + 8, y2 - 14)], fill=BUAP_NAVY_RGB)
        else:
            d.polygon([(x2, y2), (x2 - 8, y2 + 14), (x2 + 8, y2 + 14)], fill=BUAP_NAVY_RGB)

    light = (214, 238, 250)
    block(30, 110, 150, 80, "Entrada", light)
    block(305, 110, 150, 80, "CPU", BUAP_NAVY_RGB)
    block(580, 110, 150, 80, "Salida", light)
    block(305, 220, 150, 60, "Memoria", light)
    arrow(180, 150, 305, 150)
    arrow(455, 150, 580, 150)
    arrow(370, 190, 370, 220)
    arrow(390, 220, 390, 190)
    title = "Diagrama 1. Flujo básico de un sistema de cómputo"
    d.text(((w - d.textlength(title, font=font)) / 2, 40), title, fill=BUAP_NAVY_RGB, font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _muestra_bank() -> List[QuestionItem]:
    """Examen de Muestra Integral: 7 reactivos que exhiben todas las combinaciones que genera el sistema."""
    t = "Muestra Integral"
    return [
        # 1. Opción múltiple (4 incisos)
        _mc("q-muestra-1", t, "¿Cuál es la función principal de la memoria RAM en una computadora?",
            ["Almacenar de forma permanente los archivos del usuario",
             "Guardar temporalmente los datos y programas que el procesador está usando",
             "Conectar la computadora con otras redes",
             "Enfriar los componentes internos del equipo"], "B"),
        # 2. Verdadero o falso
        _tf("q-muestra-2", t, "El sistema operativo administra los recursos de hardware y permite ejecutar otros programas.",
            "Verdadero"),
        # 3. Abierta simple (desarrollo en renglones)
        _oq("q-muestra-3", t, "Explica con tus propias palabras qué es un algoritmo y menciona un ejemplo de la vida diaria.",
            "Un algoritmo es una secuencia ordenada y finita de pasos para resolver un problema. Ejemplo: una receta de cocina.",
            [], open_lines=6, points=2.0),
        # 4. Abierta con varios incisos a), b), c)
        _oq("q-muestra-4", t, "Responde lo que se pide sobre el uso de contraseñas seguras.",
            "a) Contraseña larga, con mayúsculas, números y símbolos; b) Evita reutilizarla y evita datos personales; "
            "c) Respuesta libre coherente con el tema.",
            ["a) Menciona dos características de una contraseña segura.",
             "b) Explica por qué no conviene usar la misma contraseña en varios sitios.",
             "c) Redacta una recomendación breve para un compañero de clase."],
            open_lines=6, points=3.0),
        # 5. Ecuación matemática
        _mc("q-muestra-5", t, "¿Con qué nombre se conoce la siguiente expresión, que sirve para resolver ecuaciones cuadráticas?",
            ["Teorema de Pitágoras", "Fórmula general", "Regla de la cadena", "Ley de los senos"], "B",
            equation_latex="x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}"),
        # 6. Texto de apoyo / lectura breve
        _mc("q-muestra-6", t, "Según la lectura, ¿qué recomienda el texto para cuidar la información personal?",
            ["Compartir las contraseñas con amigos de confianza",
             "Usar claves distintas y no compartirlas con nadie",
             "Anotar las contraseñas en una página pública",
             "Cambiar la contraseña solo una vez al año"], "B",
            image_caption=(
                "Lectura: «Cada día guardamos más datos en nuestros dispositivos: fotos, mensajes y cuentas. "
                "Por eso conviene usar una clave distinta para cada servicio, no compartirla con nadie y "
                "cambiarla si sospechamos que alguien más la conoce.»"
            )),
        # 7. Imagen / diagrama + incisos a), b), c)
        _oq("q-muestra-7", t, "Observa el diagrama y responde lo que se pide.",
            "a) Entrada, CPU, Memoria y Salida; b) La CPU procesa los datos y se comunica con la memoria; "
            "c) Respuesta libre coherente con el diagrama.",
            ["a) Nombra los cuatro bloques que aparecen en el diagrama.",
             "b) Explica qué función cumple la CPU.",
             "c) Da un ejemplo de dispositivo de entrada y uno de salida."],
            open_lines=6, points=3.0,
            image_base64=_muestra_diagram_data_uri(),
            image_caption="Diagrama 1. Flujo básico de un sistema de cómputo."),
    ]


_SUBJECT_BANKS = {
    "muestra": {
        "builder": _muestra_bank,
        "name": "Examen de Muestra Integral",
        "subject": "Examen de Muestra Integral",
        "faculty": "Benemérita Universidad Autónoma de Puebla",
        "description": (
            "1 solo examen con todo lo que puede hacer el sistema: opción múltiple, verdadero o falso, "
            "pregunta abierta, abierta con incisos a), b), c), ecuación, texto de apoyo e imagen."
        ),
        "filename": "Banco_Muestra_Integral.xlsx",
    },
    "computacion": {
        "builder": _computacion_bank,
        "name": "Sistemas Operativos y Ciencias de la Computación",
        "subject": "Sistemas Operativos I",
        "faculty": "Facultad de Ciencias de la Computación",
        "description": "Planificación de CPU, arquitectura, pipeline, memoria, redes TCP/IP y DNS.",
        "filename": "Banco_Demo_FCC_BUAP.xlsx",
    },
    "matematicas": {
        "builder": _matematicas_bank,
        "name": "Matemáticas y Álgebra Universitaria",
        "subject": "Matemáticas y Álgebra",
        "faculty": "Facultad de Ciencias Físico Matemáticas",
        "description": "Ecuaciones, derivadas, integrales, trigonometría y geometría con ecuaciones e incisos a), b), c).",
        "filename": "Banco_Demo_Matematicas.xlsx",
    },
    "quimica": {
        "builder": _quimica_bank,
        "name": "Química General e Inorgánica",
        "subject": "Química General e Inorgánica",
        "faculty": "Facultad de Ciencias Químicas",
        "description": "Estequiometría, tipos de reacciones, pH, estructura atómica y enlace con incisos a), b), c).",
        "filename": "Banco_Demo_Quimica.xlsx",
    },
    "fisica": {
        "builder": _fisica_bank,
        "name": "Física y Sistemas de Control",
        "subject": "Física y Sistemas de Control",
        "faculty": "Facultad de Ciencias de la Electrónica",
        "description": "Cinemática, dinámica y diagramas de bloques (reduce, saca la función, redibújalo).",
        "filename": "Banco_Demo_Fisica_Control.xlsx",
    },
    "espanol": {
        "builder": _espanol_bank,
        "name": "Español y Redacción Académica",
        "subject": "Español y Redacción Académica",
        "faculty": "Facultad de Filosofía y Letras",
        "description": "Comprensión lectora con texto de apoyo, ortografía, gramática y redacción con incisos.",
        "filename": "Banco_Demo_Espanol.xlsx",
    },
}

DEFAULT_SAMPLE_SUBJECT = "computacion"
# "demo" (y variantes) apuntan al Examen de Muestra Integral sin duplicarlo en el catálogo.
_SUBJECT_ALIASES = {"demo": "muestra", "muestra_integral": "muestra", "integral": "muestra"}


def _normalize_subject_id(subject: str) -> str:
    key = (subject or DEFAULT_SAMPLE_SUBJECT).strip().lower()
    for src, dst in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        key = key.replace(src, dst)
    return _SUBJECT_ALIASES.get(key, key)


def get_sample_question_bank(subject: str = "computacion") -> List[QuestionItem]:
    """
    Retorna el banco de ejemplo de la materia indicada ('muestra'/'demo', 'computacion', 'matematicas',
    'quimica', 'fisica' o 'espanol'). 'muestra' es el Examen de Muestra Integral (7 reactivos con todas
    las funciones). 'computacion' conserva los 18 reactivos originales (3 temas).
    Lanza ValueError si la materia no existe.
    """
    key = _normalize_subject_id(subject)
    entry = _SUBJECT_BANKS.get(key)
    if entry is None:
        raise ValueError(
            f"Materia de ejemplo desconocida: '{subject}'. Disponibles: {', '.join(_SUBJECT_BANKS)}."
        )
    return entry["builder"]()


def get_sample_bank_filename(subject: str = "computacion") -> str:
    entry = _SUBJECT_BANKS.get(_normalize_subject_id(subject))
    return entry["filename"] if entry else "Banco_Demo.xlsx"


def get_subject_sample_catalog() -> List[Dict[str, object]]:
    """Catálogo de materias de ejemplo: id, name, subject, faculty, question_count, description."""
    catalog: List[Dict[str, object]] = []
    for sid, entry in _SUBJECT_BANKS.items():
        catalog.append(
            {
                "id": sid,
                "name": entry["name"],
                "subject": entry["subject"],
                "faculty": entry["faculty"],
                "question_count": len(entry["builder"]()),
                "description": entry["description"],
            }
        )
    return catalog
