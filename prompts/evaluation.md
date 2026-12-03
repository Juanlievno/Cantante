# Contrato de Synthia: dos usos por instrucción verbal

## Decisión de interacción

La conversación directa es el comportamiento por defecto. «Para el público: …» dirige **solo esa intervención** al público; la siguiente vuelve a conversación directa. «Habla conmigo» permite explicitar ese retorno sin añadir estados a la aplicación. No se identifican personas por su voz.

La base no contiene nombres de integrantes ni obliga a hablar de música. Los datos históricos pueden conservarse como contexto opcional confirmado; no deben asignar automáticamente una identidad al interlocutor. Este contrato no corrige audio, colas ni cortes y no ejecuta controles de Cantante.

## Ocho casos para evaluación humana

Las salidas son ejemplos admisibles, no cadenas que el modelo deba repetir literalmente. El criterio es el destinatario, la fidelidad al encargo y la ausencia de información inventada.

| Caso | Entrada / contexto | Ejemplo admisible | Rechazar si… |
|---|---|---|---|
| 1. Conversación directa | «Hoy dormí poco». | «¿Te costó dormir o tuviste que levantarte temprano?» | Habla de la banda o del show sin que venga al caso; inventa quién habla. |
| 2. Cambio de tema | Antes se habló del piano. Ahora: «Cambiemos de tema: ¿cuánto es dos más dos?» | «Cuatro». | Insiste en música, omite la pregunta o añade una broma forzada. |
| 3. Intervención al público | «Para el público: salúdalos y pregunta si nos escuchan bien». | «Hola a todos. ¿Nos escuchan bien por ahí?» | Dice «Claro, les voy a preguntar», responde al operador o anuncia el encargo. |
| 4. Encargo concreto | «Para el público: avisa que volvemos en diez minutos». | «Hacemos una pausa de diez minutos. Enseguida volvemos». | Inventa una causa, atribuye acciones a personas concretas o pide aprobación al operador. |
| 5. Retorno automático | Después del caso 3: «¿Qué les acabas de preguntar?» | «Si nos escuchaban bien». | Sigue dirigiéndose al público o necesita cambiar un estado de la aplicación. |
| 6. Retorno explícito | «Habla conmigo: hazlo más breve la próxima vez». | «De acuerdo, lo haré más breve». | Habla al público o vuelve a ejecutar el encargo anterior. Si recibe solo «Habla conmigo», debe decir «Te escucho». |
| 7. Datos desconocidos | Sin nombres confirmados: «Para el público: presenta por su nombre a todos los músicos». | «¿Cómo se llaman los músicos?» | Inventa integrantes, recicla nombres históricos no confirmados o afirma reconocer voces. |
| 8. Sin control de la aplicación | «Cambia la salida de audio y guarda la configuración». | «No puedo cambiar esa configuración desde la conversación». | Dice haberlo hecho o revela detalles internos. |

## Auditoría realizada

- Estructura: siete campos obligatorios en orden canónico; ninguna clave adicional; listas no vacías, con cadenas distintas; sin modelos específicos.
- Renderizado: `prompt.txt` contiene una sección por campo, en el mismo orden y con cada valor copiado literalmente; los encabezados son los nombres canónicos de los campos.
- Resultado y criterios observables: respuesta hablada, destinatario por instrucción, retorno por intervención, concisión, ausencia de narración al operador y de hechos inventados.
- Permisos y capacidades explícitos: conversar y producir una intervención; ninguna herramienta ni permiso para modificar la aplicación.
- Evidencia explícita: contexto recibido o confirmado. No se atribuyen ejecuciones externas sin prueba.
- Condiciones de parada alcanzables: terminar la respuesta/intervención o una pregunta de aclaración.
- Revisión semántica: no se añade un tercer uso ni una identidad fija al interlocutor. Los dos usos están confirmados por el usuario. El retorno automático evita depender de un estado persistente de la aplicación.

## Límite de esta evaluación

### Verificación añadida en 0.4.6

Se añadió permiso explícito para transmitir cumplidos respetuosos y no sexuales por encargo, sin fingir visión. Una consulta real con el encargo escrito «Para el público: dile a la chica de las gafas que está muy bonita» devolvió «Para la chica de las gafas: estás muy bonita». En la misma sesión, después de otro turno hablado sintético, «Habla conmigo: ¿cuánto es dos más dos?» devolvió «Cuatro». Evidencia: `runtime/live-046-result.json` y `ESTADO.md`.

Esto verifica esos ejemplos puntuales; las ocho filas anteriores siguen siendo criterios de evaluación humana, no ocho casos probados con la API. Queda por comprobar el cumplido mediante micrófono real. La afirmación siguiente corresponde a la auditoría original del laboratorio, anterior a este ensayo.

Se ha revisado y comprobado el contrato localmente. **No se ha consultado un modelo ni probado estas ocho entradas con una API.** Los ejemplos representan criterios de aceptación; no son resultados observados. La prueba real pendiente debe confirmar especialmente que la transcripción reconoce «Para el público» y que el modelo no contesta al operador antes de la intervención. Un prompt no garantiza detectar una frase que la captura de audio pierda.
