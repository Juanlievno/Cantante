# Laboratorio de ruteo de Cantante

- Trabajar únicamente en Cantante-Lab-Ruteo. Cantante-Lab-Integrado es ahora la referencia congelada: no modificarla, ejecutarla ni instalar en ella. Tampoco modificar los históricos, 0.4.6, 0.4.7 o el laboratorio de voz anterior.
- Cambio autorizado: conservar la sesión Gemini al alternar Conversación/SHOW. Cambiar la captura y reproducción locales según el modo, con confirmación real del cierre de dispositivos. Biblioteca y Desconectar voz siguen cerrando la sesión. No cambiar personalidad, VAD, cierre de turnos, MIDI ni modelos por iniciativa propia.
- Autoridad: conversación del usuario y PLAN.md. No es una entrega numerada ni alfa aprobada aún.
- Reutilizar voz progresiva/VAD/cola del laboratorio final, biblioteca y estados históricos. Sin redescribir protocolos ni temporizadores nuevos.
- Inicio en Biblioteca/configuración, perfiles completos, detección real de audio/MIDI/pantallas. Dos modos activos: Conversación y SHOW; dos destinatarios de conversación.
- MIDI/teclas momentáneos restauran apariencia sin escribir el perfil base. No fijar dispositivos, canales MIDI, pantallas ni assets específicos en código.
- Pruebas locales breves primero, separar simulaciones de hardware y servicio real. No publicar ni activar facturación. Claves privadas no se muestran.
- Todos los procesos y entornos de ejecución pertenecen a esta carpeta. Sin enlaces a originales. Mantener evidencia y progreso en docs.
