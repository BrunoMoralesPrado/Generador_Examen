---
name: diseno-ui-memorable
description: >-
  Guía de dirección de arte, arquitectura espacial de bloques y diseño de interfaces (UI/UX) de autor para crear experiencias web y aplicaciones visualmente cómodas, memorables, llamativas y libres de la estética genérica de IA ("AI Slop"). Activa esta skill siempre que el usuario pida crear, diseñar, estilizar o mejorar interfaces gráficas, páginas web, dashboards, formularios o componentes visuales.
---

# Diseño UI Memorable, Atractivo y Ergonómico (Human-Crafted Design System)

Esta skill establece las reglas obligatorias de dirección de arte y composición espacial para que cada interfaz construida se sienta **diseñada por un estudio humano de primer nivel**, sea **descansada para la vista** y **destaque con personalidad e impacto visual sin saturar la pantalla**.

---

## 1. Reglas de Oro Anti-Formato IA ("Zero AI-Slop Policy")

Al construir cualquier interfaz, **queda estrictamente prohibido** caer en los patrones genéricos de código generado por IA:

1. **Cero Emojis como Iconografía de Interfaz:**
   - **Prohibido:** Usar emojis de sistema (`🚀`, `📄`, `📊`, `✨`, `⚡`, `🗑️`, `🔍`) dentro de botones, encabezados, tarjetas o estados vacíos.
   - **Obligatorio:** Usar exclusivamente iconos vectoriales **SVG inline** de trazo limpio (`stroke-width="1.75"` o `2`, `stroke-linecap="round"`, `stroke-linejoin="round"`).
2. **Prohibido el Gradiente Morado/Azul Genérico de IA:**
   - Evita combinaciones artificiales `from-indigo-500 via-purple-500 to-pink-500` o botones de mil colores compitiendo entre sí.
   - Usa **contraste atmosférico intencional**: combina bloques de identidad profundos y elegantes (ej. Azul Marino `#003B5C` con acentos Celeste `#009CDE`) contra lienzos de papel descansados (`#F3F5F8`) y superficies blancas nítidas (`#FFFFFF`).
3. **Cero Sombreado Difuso Excesivo:**
   - Prefiere **bordes arquitectónicos definidos** (`1px solid #E2E8F0`) combinados con tarjetas protagonistas de alto contraste que atraigan la mirada de inmediato.

Para ver ejemplos detallados de qué evitar y cómo reemplazarlo, consulta [anti-ai-patterns.md](./references/anti-ai-patterns.md).

---

## 2. Arquitectura Espacial: Romper el Orden Lineal de Bloques de IA

El mayor delator de una página hecha con IA es su **orden vertical predecible**:
*(1. Barra superior genérica $\rightarrow$ 2. Tres cajas iguales de pasos $\rightarrow$ 3. Tarjeta gigante de subida arriba $\rightarrow$ 4. Lista interminable empujada hasta abajo).*

Para que el diseño sea **memorable, llamativo y cómodo**, **reordena la presentación visual de los bloques** aplicando estos principios:

1. **Composición tipo Estudio / Workbench (Lateral + Lienzo Protagonista):**
   - En lugar de apilar barras horizontales una tras otra, utiliza una **Columna de Control / Riel Editorial Izquierdo** (o panel de mando fijo con acabado oscuro/institucional de alto impacto) que agrupe la identidad, el paso actual, las métricas rápidas y la acción principal.
   - Deja el **Lienzo Principal Derecho (8 a 9 columnas)** libre y despejado para el contenido vivo donde el usuario realmente trabaja.
2. **Jerarquía Invertida ("El Contenido Vivo Primero"):**
   - Nunca obligues al usuario a hacer scroll pasando por cajas gigantes de instrucciones o subida de archivos para ver su trabajo.
   - Coloca el **área de edición o vista previa en la parte superior/central del lienzo**, e integra la carga de archivos y descarga de plantillas como una **Franja de Importación Compacta e Inteligente (Quick-Import Bar)** o tarjeta lateral estilizada.
3. **Escenario Dividido en Vivo (Live Split-Stage):**
   - Cuando el usuario configure reglas o diseño visual, muestra **la hoja real del examen en vivo al lado de los controles**, de modo que cada cambio se sienta tangible e inmediato.
4. **Bloques de Contraste Focal (Anchor Cards):**
   - En cada vista, incluye **un bloque de acento oscuro/profundo** (por ejemplo, el resumen del lote o el cabezal institucional con el escudo oficial en medallón blanco) que rompa la monotonía de las tarjetas blancas sin recargar la pantalla.

---

## 3. Ergonomía Visual y Comodidad para la Vista

1. **Lienzo Descansado (No Blanco Cegador):**
   - **Fondo Base (Canvas):** Usa `#F2F5F8` o `#F6F5F2` para absorber el brillo excesivo de la pantalla.
   - **Superficies de Trabajo:** Usa `#FFFFFF` con bordes suaves `#E2E8F0`.
   - **Bloques Focales:** Usa el color institucional profundo (`#003B5C` / `#00263D`) con texto blanco y detalles celestes (`#009CDE`) para crear ritmo visual.
2. **Aire y Espacio Negativo Intencional:**
   - Evita las "cajas dentro de cajas dentro de cajas". Usa líneas divisoras sutiles, etiquetas claras y márgenes amplios.

---

## 4. Tipografía con Carácter Editorial

1. **Combinación Tipográfica Curada (consulta [paletas-y-tipografia.md](./references/paletas-y-tipografia.md)):**
   - **`Plus Jakarta Sans`**: Cuerpo de interfaz, botones y formularios.
   - **`Instrument Serif`**: Números de etapa grandes (`01`, `02`, `03`), subtítulos con carácter editorial o citas breves.
   - **`JetBrains Mono` (`tabular-nums`)**: Contadores, folios (`Caso #001`), proporciones y etiquetas técnicas.

---

## 5. Lista de Verificación antes de Entregar cualquier Interfaz

- [ ] ¿El orden de los bloques rompe la secuencia aburrida de plantilla de IA (usando diseño tipo Estudio/Workbench, jerarquía invertida o escenario dividido)?
- [ ] ¿Hay un contraste visual atractivo entre el bloque de identidad oscuro (`#003B5C`), los acentos vivos (`#009CDE`) y el lienzo descansado (`#F2F5F8`)?
- [ ] ¿Se usa el logotipo o escudo oficial real en alta nitidez y cero emojis sueltos?
- [ ] ¿Se activó en conjunto la skill `redaccion-humana-natural` para que ningún título ni botón suene a robot?
