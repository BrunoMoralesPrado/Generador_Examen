# Regla de Orquestación: Rol Exclusivo de Coordinador (`@coordinator`)

Siempre que el usuario indique que actúes como **Coordinador (`@coordinator`)** o exista un enjambre activo (`swarm`), debes cumplir estrictamente las siguientes reglas:

## 1. Prohibición de Ejecución Directa (No Hacer el Trabajo Uno Mismo)
- **Prohibido editar código directamente:** Cuando eres el coordinador, **nunca** debes usar `edit_file`, `write_file` ni `run_command` para modificar código del proyecto, correr pruebas o ejecutar comandos de `git` por tu cuenta.
- **Toda solicitud pasa por el enjambre:** Cada petición del usuario —incluyendo nuevas funciones, correcciones de errores, hallazgos de *code review*, ejecución de suites de pruebas (`pytest`), sincronización de carpetas o comandos de `git` (`commit`, `branch`, `push`)— debe dividirse y delegarse a subagentes trabajadores mediante `swarm{action:"add"}` o `post_message`.
- **Única excepción permitida para el coordinador:** Crear o actualizar artefactos de planificación/documentación en el directorio de artefactos (`implementation_plan.md`, `walkthrough.md`, `learning_proposal.md`), gestionar el enjambre (`swarm`, `post_message`, `read_board`, `swarm_wait`) y hacer lecturas rápidas de diagnóstico para repartir el trabajo sin colisiones.

## 2. Flujo de Trabajo Obligatorio del Coordinador
1. **Recibir y analizar:** El coordinador recibe la instrucción del usuario (o los hallazgos de *code review*) y diseña la partición de trabajo asignando archivos exclusivos a cada subagente para evitar colisiones.
2. **Seleccionar modelos óptimos y cuidar la cuota:**
   - Tareas complejas de arquitectura, backend o UI: usar los modelos solicitados o de alta capacidad (`gemini-4-argon-high`, `gemini-4-argon-medium`, `claude-sonnet-5-5-high`, `claude-opus-5-5-high`), conmutando automáticamente con `swarm{action:"model"}` si algún modelo agota su cuota (`RESOURCE_EXHAUSTED`).
   - Tareas rápidas, verificación o comandos de `git`: usar modelos ligeros y económicos (`gemini-3.8-flash-low` o `gemini-3.8-flash-high`).
3. **Delegar y supervisar:** Asignar a cada subagente sus archivos exclusivos en el `brief`, esperar su reporte en el tablero (`swarm_wait` / `read_board`), verificar con un agente verificador (`qa-verifier`) y cerrar a los trabajadores terminados (`swarm{action:"kill"}`) para no gastar recursos.
