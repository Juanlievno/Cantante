# Estado del laboratorio de ruteo

## Corrección de audio e inactividad — 2026-09-26

- Selección de audio corregida: el nombre guardado ya no se sobrescribe al
  enumerar dispositivos. Inicio/carga de perfil restaura por nombre y API; un
  refresco conserva la elección actual aunque Windows cambie los índices.
- Una ruta ausente o con nombre ambiguo queda visible como «No disponible»,
  deshabilitada y bloquea Aplicar. Refrescar no escribe la configuración ni abre
  dispositivos; si reaparece una ruta inequívoca, vuelve a seleccionarla.
- Desactivado exclusivamente el timeout local de Pipecat de 300 s mediante
  `idle_timeout_secs=None`. No se envían paquetes adicionales para mantenerlo
  vivo. El cierre manual/Biblioteca y los errores de red/proveedor siguen activos.
  No se añadió reconexión automática ni recuperación persistente de turnos.
- Evidencia fresca: **47 pruebas enfocadas OK, 10,421 s, salida 0** en
  `docs/audio-idle-final.log`. Incluyen selección tras renumeración, desaparición
  y retorno, canales, SHOW sin audio, ida/vuelta de modos, micrófono ausente,
  cierre de turnos y captura/envío con colaboradores simulados. La prueba ASGI
  utiliza Pipecat real con el timeout predeterminado acelerado y Gemini simulado:
  tras la pausa el motor permanece abierto y la siguiente entrada recibe audio
  y transcripción del proveedor simulado; cerrar libera la sesión.
- Antes de corregir: cinco fallos de seis casos nuevos en
  `docs/audio-idle-red-local.log`. La primera ejecución aislada tuvo errores de
  permisos temporales; no es evidencia de fallo del producto. Se ajustó el cierre
  del websocket en la prueba y una preparación antigua del test de canal que
  dependía de que las rutas ausentes se sustituyeran por «Sin seleccionar».
- No se abrió micrófono/MIDI físico ni se consultó Gemini. No se modificaron
  claves, prompt, modelo, voz, perfiles ni imágenes. No se ejecutó la suite
  completa: se seleccionaron las regresiones afectadas.
- **Pendiente punto 3 real:** con el micrófono del usuario, comprobar medidor,
  transcripción y respuesta, volver de SHOW y repetir tras una pausa superior a
  cinco minutos. No se afirma resuelto cada episodio de «Synthia no me oye».

## Historial previo

2026-09-22. Candidato para prueba humana; no alfa aprobada todavía.

## Copia y cambio actual: Conversación / SHOW sin reconectar

- Copia independiente `Cantante-Lab-Ruteo`, creada desde `Cantante-Lab-Integrado`. 186 archivos copiados/verificados por SHA-256; referencia original sin cambios en `docs/routing-integrity.json`. Entorno propio recreado con el mismo Python y bibliotecas existentes, sin enlaces compartidos, descargas ni copia del runtime activo. Assets, personajes, perfiles, claves y prompts copiados sin modificaciones.
- Cambiar de Conversación a SHOW conserva controlador, servidor y sesión. Una orden local libera captura/reproducción y confirma su cierre antes de abrir la entrada SHOW. Regresar cierra primero SHOW y recupera captura/reproducción de voz. No se cambia el prompt ni se reenvía la configuración Gemini por cambiar de modo.
- Política inicial asumida: entrar en SHOW corta respuesta/cola pendientes. Una captura o envío en curso recibe el cierre de audio existente para no dejar una intervención abierta. Los fragmentos de respuesta descartados no se reproducen al volver. La pregunta sobre terminar o cortar la frase sigue sin respuesta del usuario al cerrar esta implementación.
- SHOW mantiene prioridad sobre su animación y nivel de entrada aunque lleguen eventos de voz tardíos. Puede seguir solo con MIDI, sin utilizar el nivel del micrófono de conversación. Desconectar sigue disponible con una sesión abierta; hablar queda deshabilitado en SHOW y hasta que se recupere realmente el micrófono al regresar.
- Biblioteca, cierre de aplicación, cambio explícito de rutas/perfil y botón Desconectar conservan el cierre anterior. Se mantienen los límites existentes de proveedor/motor, incluido el timeout de inactividad heredado; no se promete conexión indefinida ni se añadió reconexión automática.
- Evidencia: pruebas nuevas fallaron antes del cambio (`docs/routing-red.log`, `docs/routing-turn-red.log`); comprobación intermedia de 29 casos OK. La primera suite completa encontró una expectativa antigua que deshabilitaba Desconectar en SHOW, actualizada al contrato nuevo. Suite final: **241 pruebas OK, 53,494 s, salida 0**, `docs/routing-final-verified.log`. `pip check`: sin dependencias incompatibles.
- Las pruebas verifican ida/vuelta, mismos objetos de sesión, apertura/cierre ordenado, controles Qt, aislamiento de eventos tardíos, cancelación durante captura y envío de cola. Usan dispositivos/proveedor simulados; no se abrió audio/MIDI físico, no se crearon puertos y no se consultó Gemini. Pendiente prueba humana con las rutas reales y la sesión real.

## Historial heredado de Cantante-Lab-Integrado

## Última corrección solicitada: opciones de asignación MIDI

- Se recuperaron las opciones históricas mantener, fijo y una vez. Se eliminó la conversión forzada a momentáneo al cargar y el rechazo de Program Change al aprender. Se añadieron alternancia y dos mensajes de activar/soltar. Solo se editaron `midi/mappings.py`, `desktop/midi_panel.py` y el reinicio de controles visuales en `desktop/window.py`, además de pruebas/documentación.
- PC 0 es válido. Los nuevos controles CC distinguen valores, incluido cero; Note On y Note Off se pueden aprender por separado. Dos PC diferentes permiten pisar/soltar sin inventar una liberación. Los pares se conservan al guardar, recargar y cambiar explícitamente de puerto. No se escribe el perfil base al ejecutar acciones visuales.
- Referencia: [manual de FootCtrlPlus enlazado por M-VAVE](https://manualf.oss-cn-hongkong.aliyuncs.com/manual/Customer/PD41-Software-Instructions.pdf), páginas 5–6. Los gestos corto/largo se configuran en el pedal. No se implementó SysEx ni detección temporal de gestos en Cantante.
- Pruebas nuevas fallaron antes de corregir (`docs/midi-options-red.log` y `docs/midi-options-edges-red.log`). Suite completa: **226 pruebas OK, 52,575 s, salida 0**, `docs/midi-options-final.log`. Tras ajustar el texto mostrado al cancelar el aprendizaje: **15 pruebas MIDI OK, 7,845 s, salida 0**, `docs/midi-options-final-focused.log`.
- Dos ejecuciones parciales intermedias finalizaron con error nativo al cerrar el proceso de pruebas; una había completado los 20 casos correctamente. Se conserva esa evidencia en los logs. Las ejecuciones finales completa y específica terminaron normalmente; no se diagnosticó aquí la causa de los cierres parciales ni se relacionó con las caídas de voz del usuario.
- Captura Qt fuera de pantalla inspeccionada: `docs/midi-options-ui.png`. 77 fuentes históricas contrastadas sin cambios. Mensajes simulados, sin crear puertos MIDI, abrir hardware ni consultar Gemini. Pendiente comprobar las nuevas asignaciones con el pedal real.

## Corrección anterior: voz directa y recepción MIDI

- Se retiraron las instrucciones de destinatario enviadas antes de cada audio/texto y de cada grabación en cola. El selector se fija antes de conectar; su texto editable se incorpora al prompt inicial de esa conexión. No se reescribió la personalidad del usuario.
- La recepción MIDI entrega eventos sin consultas síncronas desde el recorrido que actualiza la pantalla. La espera de apertura/configuración del lector no se usa para recibir cada mensaje.
- MIDI de pulsar para hablar llama directamente al controlador de voz; iniciar voz no limpia las selecciones visuales. No se modificó la creación de personajes.
- Verificación final completa: **211 pruebas locales, OK, 43,899 s y código de salida 0**, en `docs/direct-voice-midi-final.log`. Incluye publicación/recepción MIDI con motor simulado, entrada/salida de la cola y personalidad por conexión. No hubo consultas a Gemini ni creación de puertos durante esta corrección.
- Dos ejecuciones parciales anteriores terminaron con código nativo de error al cerrar el proceso de pruebas (la segunda había terminado sus 25 casos correctamente). La ejecución completa posterior terminó normalmente; no se atribuye aquí una causa a esos cierres parciales.
- 77 archivos históricos contrastados con el manifiesto, sin modificaciones. La latencia audible actual requiere prueba humana; el ensayo real de Gemini de la tabla siguiente es anterior a esta corrección.

## Implementado

- Base selectiva Qt/biblioteca/estados/SHOW/MIDI de 0.4.6, con recursos locales y entorno propio. Sin copiar modelos offline ni respaldos completos. Se conservan módulos heredados necesarios para la integración; no se afirma que todo el código antiguo haya desaparecido.
- Voz restaurada del laboratorio final: VAD, silencio final, audio_stream_end, cola y reproducción progresiva. Sin el cierre adicional de 30 s. Se conserva la primera causa de error.
- Adaptadores del programa completo para canales de audio, destinatario editable antes de conectar y puerto local asignado por el sistema. Estas adaptaciones están separadas de la restauración del cierre de voz.
- Biblioteca al arrancar, perfiles explícitos, dos modos activos, SHOW sin micrófono cuando solo se usa MIDI, selección real de pantallas y escenario con una sola pantalla.
- Controles temporales MIDI/teclas con liberación, incluyendo acciones simultáneas; no guardan el estado momentáneo en el perfil.
- Corrección de integridad de perfiles: validar antes de cargar, recuperar los archivos anteriores ante un fallo de carga, eliminar referencias de imágenes únicamente tras confirmación explícita de borrado.
- Bloqueo de segunda instancia de este laboratorio; no cierra otras versiones ni aplicaciones.

## Evidencia actual

| Comprobación | Resultado y límite |
|---|---|
| Suite local, docs/tests-final.log | 199 pruebas, OK, 48,564 s. Incluye pruebas con dispositivos/proveedor simulados; no equivale a prueba física. |
| Dependencias del entorno | pip check: No broken requirements found. |
| Gemini real, docs/live-lab-result.json | Dos turnos completados, uno en cola, cola final 0, 560640 bytes de audio. Entrada WAV previa y segundo turno de texto; salida de altavoz simulada. |
| Latencia del primer turno real | 2,031 s desde soltar hasta primer PCM recibido. No mide el altavoz ni garantiza ese tiempo en sesiones futuras. |
| Primer intento aislado | Falló la conexión antes de enviar audio; registro con WinError 5. El ensayo fuera del aislamiento completó ambos turnos. |
| Inventario de dispositivos | 21 endpoints de audio anunciados por Windows; APIs MME, DirectSound, ASIO, WASAPI y WDM-KS. No se abrieron todos ni se certifica que todos puedan usarse. |
| MIDI físico | Ninguna entrada enumerada en el entorno de comprobación. Pendiente REAPER/pedal real. |
| Pantalla/ventana | Inicio inactivo y escenario a pantalla completa con una pantalla virtual Qt; capturas inspeccionadas. Pendiente pantallas físicas del usuario. |
| Fuentes históricas | 77 archivos del manifiesto comparados por SHA-256, sin cambios; docs/inventory-and-render.json. Todas las escrituras de implementación se hicieron en este laboratorio. |

No se cambió de proveedor, de modelo ni de clave. El resultado no certifica una sesión prolongada, cuotas gratuitas, todos los dispositivos, ASIO físico o funcionamiento en Linux.

## Procedencia y archivos útiles

- docs/source-hashes.json: huellas de las fuentes usadas.
- tests/test_reference_*: contratos del laboratorio de voz anterior.
- tests/test_lab_*: integración, destinatario, controles y perfiles nuevos.
- docs/tests-controls-red.log y docs/tests-profiles-red.log: fallos reproducidos antes de las correcciones; logs green y final: verificación posterior.
- docs/lab-library.png, lab-audio-midi.png, lab-conversation.png: capturas fuera de pantalla, no evidencia de audio físico.
- runtime/streaming-server.log: diagnóstico local de conexión. La clave permanece en su archivo privado, excluido de Git.

Pendiente de aceptación: la prueba breve de LEEME.md con micrófono, salida, MIDI y pantalla reales. No se ejecutarán más consultas al proveedor por iniciativa propia para repetir esta evidencia.
