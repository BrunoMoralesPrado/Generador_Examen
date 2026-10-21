# Sistema Web Generador de Exámenes Multi-Versión y Gestión de Reactivos (BUAP)

**Institución:** Benemérita Universidad Autónoma de Puebla (BUAP) — Proyecto de Servicio Social  
**Desarrolladores:**
- **Bruno Morales Prado**
- **Carlos Zárate Castillo**

**Arquitectura Base:** Vue.js 3 (Composition API) + Tailwind CSS + FastAPI (Python) + Docker (`Stateless / Zero-Server-Persistence`)

---

## 1. Descripción General

Plataforma web diseñada para automatizar la creación, variación combinatoria y maquetación tipográfica de evaluaciones académicas universitarias sin base de datos en el servidor (**Zero-Server-Persistence**):

1. **Ingesta Multi-Formato Inteligente (`POST /api/parse-file`)**:
   - **Tabular (`.xlsx`, `.csv`)**: Con `pandas` + `openpyxl` (columnas `Pregunta`, `Opcion A`..`Opcion D`, `Respuesta Correcta`, `Tema`).
   - **Texto Estructurado (`.docx`, `.txt`)**: Analizador léxico con Expresiones Regulares (`[Tema: Nombre]`, enunciados `1.` / `1)`, incisos con clave `*b)` y guía abierta `R:`).
2. **Clasificación Automática de Reactivos**:
   - Detecta automáticamente preguntas de **Opción Múltiple** (2 a 5 incisos), **Verdadero / Falso** y **Preguntas Abiertas** (con generación automática de renglones punteados de escritura).
3. **Motor Combinatorio Anti-Copia (`randomizer.py`)**:
   - Genera desde **1 hasta 100 versiones distintas** (`Caso #001 / Tipo A`, `Caso #002 / Tipo B`...) con muestreo estratificado por tema (`questions_per_topic`), permutación del orden de preguntas (`shuffle_questions`) y mezcla de incisos (`shuffle_options`) con re-mapeo automático de la **Hoja Maestra de Respuestas**.
4. **3 Modos de Plantilla Institucional**:
   - **Oficial BUAP (`buap`)**: Escudo oficial BUAP, cintillo Azul Marino (`#003B5C`) y Celeste (`#009CDE`), folio/versión y datos del alumno.
   - **Personalizada (`custom`)**: Carga de logotipo propio en Base64 desde el navegador y bordes formales.
   - **Modo Minimalista (`none`)**: Alto aprovechamiento de espacio, ahorro de tinta y papel.
5. **Lógica de Exportación Inteligente en Memoria RAM (`io.BytesIO`)**:
   - **Descarga Directa**: Si se solicita `1 versión`, `1 formato` y `sin Hoja Maestra` $\rightarrow$ entrega directamente `Examen_Generado.pdf` o `Examen_Generado.docx`.
   - **Paquete `.ZIP` Automático**: En cualquier otro caso $\rightarrow$ construye en memoria `Paquete_Examenes_BUAP.zip` con `/Examenes_PDF/`, `/Examenes_Word/` y `00_Clave_Maestra_Respuestas.pdf`.

---

## 2. Cómo Ejecutar el Proyecto (Bruno y Carlos)

El proyecto cuenta con **dos modalidades de ejecución** para que corra de inmediato en cualquier computadora (Windows, macOS o Linux):

### Opción A: Ejecución Local Rápida en 1 Clic (Sin requerir Docker ni Node.js)

#### En Windows:
Haz doble clic en **`iniciar_local.bat`** o ejecuta en PowerShell / CMD:
```powershell
.\iniciar_local.bat
```

#### En cualquier sistema operativo (Windows / macOS / Linux) por terminal:
```bash
python -m venv .venv
# En Windows:
.venv\Scripts\activate
# En macOS / Linux:
# source .venv/bin/activate

pip install -r backend/requirements.txt
python run.py
```
- **Interfaz Web Completa (Wizard Vue 3):** [http://localhost:8000](http://localhost:8000)
- **Documentación Interactiva Swagger / OpenAPI:** [http://localhost:8000/docs](http://localhost:8000/docs)

---

### Opción B: Ejecución con Docker Compose (Contenedores FastAPI + Vue 3 / Vite)

Si tienen **Docker Desktop** abierto:
```bash
docker compose up --build
```
- **Frontend (Vite + Vue 3):** [http://localhost:5173](http://localhost:5173)
- **Backend API (FastAPI + WeasyPrint):** [http://localhost:8000](http://localhost:8000)

---

## 3. Cómo Ejecutar las Pruebas Automatizadas (`pytest`)

Para verificar todos los módulos (Parser `.xlsx`/`.csv`/`.docx`/`.txt`, Motor Combinatorio, Plantillas PDF/Word y Prueba de Estrés de 55 casos en RAM):

```bash
pytest backend/tests/test_system.py -v
```

---

## 4. Estructura del Proyecto

```text
Generador_examen/
├── backend/
│   ├── Dockerfile                  # Imagen Python 3.11 + WeasyPrint + FastAPI
│   ├── requirements.txt            # Dependencias del backend y pruebas
│   ├── main.py                     # Aplicación FastAPI, endpoints y servidor SPA
│   ├── models/
│   │   └── schemas.py              # Contrato Estándar JSON (Pydantic v2)
│   ├── services/
│   │   ├── buap_assets.py          # Escudo BUAP en RAM, paleta oficial y banco demo
│   │   ├── parser_service.py       # Motor de lectura (.xlsx, .csv, .docx, .txt) + Autodetección
│   │   ├── randomizer.py           # Motor combinatorio (4 niveles) y re-mapeo de Hoja Maestra
│   │   ├── pdf_service.py          # Motor PDF (WeasyPrint + Jinja2 y ReportLab multiplataforma)
│   │   ├── docx_service.py         # Motor Word editable (python-docx en io.BytesIO)
│   │   └── export_service.py       # Lógica Descarga Directa vs Paquete_Examenes_BUAP.zip
│   ├── templates/
│   │   ├── exam_template.html      # Plantilla HTML5/CSS3 (@page) para exámenes
│   │   └── master_key_template.html# Plantilla HTML5/CSS3 para Hoja Maestra de Respuestas
│   └── tests/
│       └── test_system.py          # Suite de pruebas unitarias, integración y estrés (50+ casos)
├── frontend/
│   ├── Dockerfile                  # Contenedor Node 20 + Vite
│   ├── package.json                # Configuración de dependencias Vue 3 + Tailwind CSS
│   ├── vite.config.js              # Proxy de desarrollo hacia FastAPI
│   └── dist/
│       └── index.html              # SPA Vue 3 (Composition API) + Tailwind CSS (Wizard 3 Pasos)
├── docker-compose.yml              # Orquestación de servicios
├── iniciar_local.bat               # Script de arranque automático en Windows
├── run.py                          # Script de arranque multiplataforma
├── GUIA_COLABORACION.md            # Guía técnica de traspaso entre Bruno y Carlos
└── README.md                       # Documentación principal
```

