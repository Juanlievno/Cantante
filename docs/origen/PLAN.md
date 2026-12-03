# Contrato del laboratorio de ruteo

## Ajuste autorizado: audio y pausas (2026-09-26)

Corregir la conservación de las rutas al iniciar/refrescar/cargar perfil, dejando
visibles y no aplicables los dispositivos ausentes o ambiguos. Conservar la
sesión local durante las pausas sin enviar audio de relleno. Revisar el recorrido
de voz con pruebas locales acotadas; la escucha y transcripción del micrófono real
requieren prueba humana. No cambiar personalidad, modelo, VAD, MIDI ni interfaz
visual en esta intervención. No implementar recuperación de turnos ni reconexión
automática en este bloque.

Nueva copia autorizada el 2026-09-22: `Cantante-Lab-Ruteo`, basada en `Cantante-Lab-Integrado`. El laboratorio integrado queda congelado; su manifiesto de 186 archivos está en `docs/frozen-lab-source.json`. Entorno y datos propios, sin enlaces a la referencia.

Alcance actual: conservar la misma sesión de voz entre Conversación y SHOW; liberar dispositivos de voz antes de abrir la entrada SHOW; cerrar SHOW antes de recuperar voz; animar desde el modo activo. No tocar MIDI, personalidad, proveedor, VAD ni la cola en el recorrido normal de conversación. El cambio explícito a SHOW cancela audio/cola pendientes y termina una entrada en curso. Esa política de corte es la opción asumida mientras se espera preferencia del usuario.

Comprobación: mensajes/dispositivos simulados, controles Qt y regresión local; ningún puerto de prueba ni consulta a Gemini. Validación física pendiente del usuario. Mantener el botón Desconectar disponible cuando hay una sesión abierta, aunque esté en SHOW.

## Contrato histórico de la base copiada

Base selectiva: 0.4.6 para Qt, biblioteca/estados/SHOW/MIDI; laboratorio final para voz. Originales intactos. Sin modelos offline, grabaciones, cachés ni respaldos históricos.

1. Copia aislada y manifiesto de fuentes. Entorno propio con dependencias existentes, sin descargas inicialmente.
2. Recuperar cierre de voz del laboratorio y conservar adaptador Qt. Conservar primer error, puerto local asignado por el sistema. Corrección solicitada: destinatario elegido antes de conectar e instrucciones incluidas una sola vez en la personalidad de esa conexión. Sin mensajes adicionales por turno.
3. Detectar audio y canales, distinguir ausencia/apertura/señal. Sin sustitución silenciosa. SHOW admite solo MIDI. ASIO solo si backend lo ofrece, sin prometer soporte no comprobado.
4. Inicio en Biblioteca. Perfiles explícitos con ajustes, personaje/estados, SHOW, mapeos MIDI/teclas y pantalla. Guardar/cargar en inactivo; aplicar estados temporalmente no cambia datos guardados.
5. Controles de dispositivos y pantalla real; una sola pantalla conserva escenario en ventana o pantalla completa. Controles momentáneos MIDI/teclas usan las acciones del catálogo de biblioteca.
6. Pruebas de regresión, inspección visual offline, comprobación de integridad y revisión final. Prueba humana requerida para audio/MIDI físico y respuesta de servicio.

Decisión de alcance: simplificar el recorrido de uso y quitar bifurcaciones de conversación obsoletas del laboratorio; conservar los módulos históricos que requiere el código reutilizado. No reescribirlos por estética ni añadir plugins, servidores web o modelos.

Evidencia de aceptación: cola y fin de audio iguales al laboratorio; perfiles aislados; override sin escritura; dispositivos ausentes rechazados; pantalla única; SHOW sin audio; controles reflejan conexión real; módulos conservados sin regresiones.

Estado 2026-09-22: implementación y comprobación local completadas. 199 pruebas correctas y ensayo real acotado de dos turnos Gemini completado. Ver ESTADO.md para límites. Pendiente aceptación humana con audio/MIDI físico; no se declara alfa aún.
