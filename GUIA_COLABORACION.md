# Guía de Colaboración y Traspaso Técnico
**Equipo:** Bruno Morales Prado y Carlos Zárate Castillo  
**Proyecto:** Sistema Web Generador de Exámenes Multi-Versión BUAP

---

## 1. Estado Actual de los Hitos del Cronograma (Sección 12 del PDF)

| Fase | Módulo de Desarrollo | Estado | Archivos Clave |
| :--- | :--- | :---: | :--- |
| **Fase 1** | Arquitectura Base y Motor Parser (`.xlsx`, `.csv`, `.docx`, `.txt`) | ✅ **100% Completado** | `backend/services/parser_service.py`, `backend/main.py` |
| **Fase 2** | Motor Combinatorio y Aleatorización (4 niveles + Clave Maestra) | ✅ **100% Completado** | `backend/services/randomizer.py` |
| **Fase 3** | Generadores Documentales (PDF y Word con 3 Plantillas) | ✅ **100% Completado** | `backend/services/pdf_service.py`, `backend/services/docx_service.py`, `backend/templates/` |
| **Fase 4** | Interfaz Wizard Vue 3 (3 Pasos) y `localStorage` | ✅ **100% Completado** | `frontend/dist/index.html` |
| **Fase 5** | Empaquetador `.ZIP` en RAM, Pruebas de Estrés (50+ casos) y Documentación | ✅ **100% Completado** | `backend/services/export_service.py`, `backend/tests/test_system.py` |

---

## 2. Cómo Compartir y Continuar el Proyecto en la Máquina de Carlos

### Vía Git / GitHub (Recomendado)
1. **Para subir cambios (Bruno o Carlos):**
   ```bash
   git init
   git add .
   git commit -m "feat: implementacion completa del Generador de Examenes Multi-Version BUAP"
   # Conectar al repositorio remoto de GitHub/GitLab:
   # git remote add origin <URL_DEL_REPO>
   # git push -u origin main
   ```
2. **Cuando Carlos (o Bruno) lo descargue en su máquina:**
   - Si usa Windows, basta con ejecutar `.\iniciar_local.bat` (el script crea automáticamente `.venv`, instala las librerías de `backend/requirements.txt` y abre `http://localhost:8000`).
   - Si prefiere usar Docker, basta con ejecutar `docker compose up --build`.

### Vía Carpeta Comprimida (`.zip`)
- Si se comparte por carpeta `.zip`, **no es necesario incluir la carpeta `.venv` ni `node_modules`**, ya que `iniciar_local.bat` recrea el entorno virtual automáticamente en la otra computadora en menos de 1 minuto.

---

## 3. Notas Técnicas Importantes para Modificaciones Futuras

1. **Doble Motor de PDF (`pdf_service.py`)**:
   - Cuando el backend corre en Docker (Linux), utiliza `WeasyPrint + Jinja2` con las plantillas `backend/templates/exam_template.html` y `backend/templates/master_key_template.html`.
   - Cuando corre directamente en Windows nativo (donde a menudo no están instaladas las librerías C de GTK3/Pango), `pdf_service.py` activa automáticamente el motor nativo en `ReportLab` (`_render_exam_reportlab` y `_render_master_key_reportlab`), garantizando que nunca falle en Windows.
2. **Persistencia en Navegador (`localStorage`)**:
   - Toda edición que el profesor haga en la tabla del Paso 1 o en los formularios del Paso 2 y 3 se guarda bajo la llave `buap_exam_generator_state_v1` en `localStorage`.
   - Si desean reiniciar el estado de prueba a los 18 reactivos originales de la BUAP, pueden usar el botón **"Reiniciar Sesión"** o **"⚡ Cargar Banco Demo BUAP"** en la barra superior.

