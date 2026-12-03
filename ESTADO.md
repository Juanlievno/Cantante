# Cantante 0.4.8 — interfaz actualizada

## Procedencia verificada

- 0.4.6: última aplicación numerada previa.
- 0.4.7: carpeta histórica de revisión previa, sin aplicación implementada; se conserva tal cual.
- Laboratorios: voz e integración, luego Cantante-Lab-Ruteo.
- 0.4.8: copia independiente del laboratorio de ruteo actual, creada el 26 de septiembre de 2026. No se reconstruye desde el código de 0.4.6 ni desde la revisión 0.4.7.

Se copiaron app, assets, personajes, configuración, prompts, pruebas, dependencias y licencias. Entorno propio reconstruido con Python existente y bibliotecas locales; sin descargas ni enlaces. No se copiaron grabaciones, runtime, cachés ni herramientas históricas de migración. La documentación de origen y dos resultados previos se conservan en docs/origen, expresamente como evidencia histórica.

El manifiesto docs/origen/manifest.json confirma 131 archivos de fuente copiados iguales y base de origen intacta. Después se cambiaron únicamente las etiquetas de versión en __main__.py, control.ui y window.py. Los motores y datos de usuario permanecen iguales.

## Incluido desde el laboratorio

- Corrección de selección de audio al actualizar/cargar; rutas ausentes o ambiguas no se sustituyen silenciosamente.
- Eliminación del timeout local de inactividad de cinco minutos. No implica conexión ilimitada de Gemini ni reconexión automática.
- Conversación y SHOW, cola de voz, biblioteca, estados, perfiles, MIDI y teclado existentes.

## Pendiente

- Bloque visual aplicado el 26 de septiembre: ver docs/UI-048.md. Pendiente aceptación humana de la nueva disposición en el equipo real.
- Comprobar con micrófono real los episodios de falta de escucha y la vuelta desde SHOW.
- No es una versión aprobada para producción. Las pruebas heredadas no son aceptación física de 0.4.8.

## Verificación propia de la nueva copia

Seis pruebas enfocadas correctas (6,366 s, salida 0): selección de audio, ausencia/retorno de rutas, canales, SHOW sin audio y sesión tras inactividad con proveedor simulado. Ver docs/base-verificada-final.log. El primer intento dentro del aislamiento falló por permisos de temporales; se conserva en docs/base-verificada.log y no se interpreta como fallo de producto. Sin hardware ni consultas a Gemini. Integridad final: base fuente intacta y únicamente tres archivos copiados distintos por etiquetas de versión.

## Interfaz aplicada — 2026-09-26

Tema morado y símbolo original de Cantante, Volta como marca general sin imponer magenta. Configuración y operación diferenciadas; controles de modo enlazados al selector existente; biblioteca compacta; estado en edición separado del aplicado; razones de bloqueo de voz según datos reales y diagnóstico desplegable. Vista Solo operación con personaje y controles de voz lado a lado.

Verificación: 64 regresiones locales correctas en 40,251 s (docs/ui-048-regression.log, salida 0). Tras el ajuste final de doble pulsación del modo activo, 8 comprobaciones de interfaz correctas en 6,336 s (docs/ui-048-final.log, salida 0). Capturas Qt reales fuera de pantalla en docs/ui-048. Sin audio/MIDI físico ni llamadas a Gemini.

Integridad: laboratorio fuente intacto, motores de audio/MIDI/voz sin cambios. Los ajustes y el personaje de esta copia ya tenían diferencias respecto a la copia inicial, guardadas a las 13:00, antes del primer ensayo de interfaz a las 13:02; se conservaron sin restaurarlos desde el histórico. Ver docs/ui-048-integrity.json.
