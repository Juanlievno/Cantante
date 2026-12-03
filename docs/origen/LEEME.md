# Cantante · laboratorio de ruteo

Abre **Abrir_Cantante_Lab.bat en Cantante-Lab-Ruteo**. Es una copia independiente de Cantante-Lab-Integrado, que queda conservado sin cambios. La ventana nueva dice **CANTANTE / LAB RUTEO**. Configuración, personajes, assets y entorno son copias propias; los archivos temporales de ejecución empiezan vacíos. Los documentos y resultados heredados describen la copia anterior; consulta la sección actual de ESTADO.md.

## Cambio de Conversación a SHOW

Conecta la voz una vez en Conversación. Al seleccionar SHOW, se conserva esa conexión con Gemini y se libera el audio local de conversación antes de abrir la entrada SHOW que elegiste. La boca sigue la entrada SHOW o el MIDI, no el micrófono de conversación. Al volver, se cierra la entrada SHOW y se recuperan el micrófono y la salida de conversación; no se crea otra sesión de IA. Puedes usar dispositivos diferentes o turnar la misma interfaz entre modos.

Comportamiento inicial al entrar en SHOW: se corta la reproducción y se vacía la cola; una entrada que ya se estaba enviando se cierra para no mezclarla con la siguiente conversación. No se reproducen después las respuestas descartadas. Esta fue la opción asumida mientras se consultaba si el usuario prefiere terminar la frase.

**Desconectar voz**, cerrar la aplicación o entrar en **Biblioteca · inactivo** siguen cerrando la sesión. Cambiar/aplicar las rutas de audio o cargar otro perfil también conserva el reinicio explícito anterior. Desde el ajuste del 2026-09-26, una pausa no cierra el motor local por su antiguo timeout de cinco minutos. El proveedor o la conexión a internet todavía pueden cerrar la sesión; no hay reconexión automática ni garantía de conexión indefinida.

**Actualizar dispositivos** conserva la ruta elegida por nombre y API, aunque cambien sus índices. Si falta o es ambigua, aparece como **No disponible** y no permite Aplicar hasta elegir una ruta válida. Refrescar no abre audio ni cambia por sí solo la configuración guardada.

Para comprobar la escucha después del ajuste: abre esta versión de nuevo, revisa y aplica las rutas; usa **Probar micrófono** y comprueba que el medidor responde. Desactiva la prueba, selecciona Conversación y conecta voz. Mantén Hablar durante una frase, suelta y verifica transcripción y respuesta. Repite al volver de SHOW y tras una pausa de más de cinco minutos. Si falla, distingue si se movió el medidor, apareció tu frase o cambió el estado de conexión. Estas comprobaciones requieren tu equipo y voz reales.

Prueba breve pendiente con hardware: configura ambas entradas, conecta y conversa; cambia a SHOW y envía audio/MIDI; vuelve a Conversación y habla sin pulsar Conectar voz. Para evitar que dos copias compitan por el mismo dispositivo, cierra la aplicación anterior antes de abrir esta.

## Primer uso

1. Arranca en **Biblioteca · inactivo**. Revisa imágenes y estados; no conecta la voz automáticamente.
2. En **Audio / MIDI**, selecciona las entradas, sus canales y la salida. Pulsa **Aplicar audio / MIDI**, **Probar micrófono** y **Probar salida**. Para MIDI, comprueba que el indicador recibe mensajes reales al pulsar una nota/pedal; abrir un puerto no demuestra recepción.
3. Guarda tu configuración con **Guardar como…** en la fila Perfil. Los perfiles incluyen configuración visual, rutas, asignaciones y pantalla. Se guardan/cargan desde Biblioteca · inactivo.
4. Elige **Conversación**, el destinatario y **Conectar voz**. Mantén el botón o Espacio, habla y suelta. Puedes grabar la siguiente intervención mientras responde: espera su turno en cola.
5. Para **SHOW**, selecciona ese modo. Usa la entrada de audio elegida, MIDI o ambos. Puedes dejar la entrada SHOW sin dispositivo para trabajar solo con MIDI.

**Conversación directa:** responde a quien tenga el micrófono.

**Hablar al público:** recibe tu indicación y construye el mensaje para el público. Sus instrucciones se pueden editar desde Biblioteca. Elige el destinatario antes de conectar: esas instrucciones se incluyen una sola vez en la personalidad de la conexión. El selector queda bloqueado mientras se conecta o está conectado; desconecta para elegir otro. No se envían instrucciones adicionales antes de cada frase.

## Estados, MIDI y teclas

Configura imágenes, rangos de volumen y estados como «Coro final» desde los editores existentes. El estado puede usarse tanto en Conversación como en SHOW.

En Audio / MIDI, selecciona la acción y el comportamiento, y pulsa **Aprender control** para guardar la asignación. Acepta Program Change (incluido PC 0), CC, Note On y Note Off. No fuerza las asignaciones históricas a «mientras se mantiene».

| Comportamiento | Uso |
|---|---|
| Mientras se mantiene | Note On activa y Note Off suelta; CC distinto de cero activa y cero suelta. |
| Activar y dejar aplicado | Cada mensaje aprendido aplica la acción hasta que otra acción la sustituya o sueltes los controles. No escribe el perfil base. |
| Una vez por pulsación | Dispara una vez por pulsación de nota; Note Off prepara la siguiente. PC y el valor CC aprendido disparan cada vez que llegan. No crea una liberación automática. |
| Alternar · activar / soltar | El mismo mensaje activa y la siguiente pulsación suelta. |
| Dos mensajes · activar / soltar | Aprende primero la activación y después la liberación. Ejemplo: PC 10 cierra los ojos y PC 11 devuelve la apariencia anterior. |

Para Program Change momentáneo se necesitan dos mensajes, porque PC no incluye liberación. Si lo aprendes en «Mientras se mantiene», el editor pasa a «Dos mensajes» y espera el segundo. Puedes cancelar sin sustituir la asignación anterior. En los comportamientos distintos de mantener, aprende el valor CC exacto (incluido cero); dos valores del mismo CC pueden ejecutar acciones diferentes. Las notas distinguen On/Off, sin exigir la misma velocidad de pulsación.

Las pulsaciones cortas y largas se configuran en el pedal; Cantante aprende los mensajes resultantes. El [manual oficial de FootCtrlPlus](https://manualf.oss-cn-hongkong.aliyuncs.com/manual/Customer/PD41-Software-Instructions.pdf), páginas 5–6, describe pulsación simple, dos mensajes alternados, pisar/soltar, larga y corta/larga. No se añadió reconocimiento de gestos ni soporte SysEx. Las teclas conservan mantener/soltar.

Ejemplo: REAPER envía una nota por el canal 16 al puerto MIDI que elegiste. Esa nota activa «Coro final», con boca grande y ojos cerrados. Al terminar la nota, vuelve la apariencia anterior. El canal 16 es una elección tuya, no una reserva automática ni una forma de resolver que otro programa tenga ocupado el puerto.

**Soltar controles temporales** devuelve los ojos, la boca y el estado temporal al control anterior. No borra el estado base ni el perfil.

Si eliminas una imagen, la confirmación enumera los estados y perfiles guardados afectados. Al confirmar, se quitan esas referencias; se conserva el PNG original que importaste.

## Escenario y dispositivos

Puedes abrir el escenario en ventana o a pantalla completa en la pantalla seleccionada. No necesitas un segundo monitor. La ventana de configuración tiene desplazamiento para acceder a todos los controles en pantallas pequeñas.

Las listas proceden del sistema. Una ruta guardada ausente no se sustituye por otra entrada de audio. Un dispositivo anunciado por Windows aún puede fallar al abrirse si está ocupado o el controlador no acepta la configuración: por eso están las pruebas de señal. Las distintas APIs pueden anunciar el mismo dispositivo varias veces.

Actualizar dispositivos conserva las selecciones todavía disponibles y no aplica otro perfil. La recepción MIDI se realiza fuera del hilo de la pantalla; el programa recibe los mensajes y ejecuta las asignaciones aprendidas. Una pulsación MIDI para hablar llama directamente a la voz y no cambia los controles visuales.

ASIO se habilita si el controlador y el motor lo ofrecen; no se ha probado aquí un driver ASIO físico. Seleccionar canales corresponde a las entradas; la salida de voz conserva la reproducción mono del laboratorio anterior.

## Prueba breve para aceptar este laboratorio

- Tres frases alternando ratón y Espacio; después graba otra mientras Cintia responde. Debe reproducirse una sola vez, sin cortar la respuesta anterior.
- Cambia entre conversación directa y público. Comprueba que el destinatario y el contenido sean adecuados.
- Activa un estado con tecla/pedal, mantenlo y suéltalo: debe volver al anterior sin cortar la voz. Repite en SHOW con tu audio de REAPER.
- Vuelve a Biblioteca, carga el perfil guardado y abre/cierra el escenario con tu pantalla actual.

Las pruebas automáticas y el ensayo real de Gemini están resumidos en ESTADO.md. La calidad de conversación, la latencia audible y el funcionamiento con tus dispositivos requieren esta comprobación.

Este entorno está preparado para este Windows; no es todavía un instalador portable ni una entrega Linux. No copies ni publiques config/gemini-private.json: contiene tu clave local. Los scripts de preparación de tools documentan la construcción y **no deben volver a ejecutarse sobre esta copia**.
