# Procedencia

La aplicación Qt, biblioteca, personajes, estados, SHOW y MIDI proceden de la copia local Cantante 0.4.5. El motor de voz procede de Cantante-Lab-Voz, adaptado aquí para PTT manual, ciclo de vida y conexión con el programa completo.

El laboratorio tomó como referencia el servidor Python de [ElatoAI](https://github.com/akdeb/elatoai), commit `c6fcad9117b07035ccbb89cc02aaa38325b5a6e0`: `server/fastapi/gem_live_route.py`, `esp32_transport.py` y `bot.py`. Se conserva la licencia MIT en `LICENSE-ElatoAI.txt`. No se integra firmware ESP32, Supabase, Next.js ni un cliente web.

Pipecat 1.11.0 (BSD-2-Clause) y Google GenAI implementan el enlace con Gemini. La versión de Pipecat está fijada porque el adaptador usa métodos internos para inicio/final manual. Actualizarla requiere repetir las pruebas de protocolo y una prueba real acotada.

Las bibliotecas conservan sus metadatos/licencias en el entorno. Qt/PySide6 tiene condiciones LGPL/GPL/comerciales; esta carpeta de desarrollo no constituye un instalador redistribuible ya revisado. Los PNG pertenecen al proyecto local y no proceden de ElatoAI.
