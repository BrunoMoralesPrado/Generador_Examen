"""
Activos Institucionales BUAP y Banco de Reactivos de Demostración.
Autores: Bruno Morales Prado y Carlos Zárate Castillo - BUAP
"""
from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path
from typing import List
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


def get_sample_question_bank() -> List[QuestionItem]:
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
