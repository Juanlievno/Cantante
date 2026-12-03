# Cantante (Linux)

Personaje virtual (Synthia) para espectáculos musicales: conversación por voz en
tiempo real con IA, boca animada por nivel de audio, control por MIDI y dos
modos de operación (Conversación y SHOW).

Volta es la marca general; Cantante el programa; Synthia el personaje.

## Instalación

```bash
git clone <url-del-repositorio>
cd Cantante-linux

# 1. Dependencias del sistema (Debian/Ubuntu).
#    PySide6 y numpy van desde los repositorios de la distro: las ruedas de PyPI
#    requieren instrucciones del CPU (SSE4.2) que no todos los equipos tienen.
su -c "apt install -y \
  python3 python3-venv python3-dev python3-pip \
  libportaudio2 libasound2 libasound2-dev espeak-ng \
  libegl1 libgl1 libglib2.0-0 libfontconfig1 libfreetype6 \
  libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 \
  python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets \
  python3-pyside6.qtuitools python3-pyside6.qttest python3-numpy"

# 2. Entorno Python propio que ve las librerías del sistema
python3 -m venv --system-site-packages .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-linux.txt

# 3. Arrancar
./Abrir_Cantante.sh
```

Fedora y Arch: ver `LEEME-LINUX.md` (sección de dependencias).

## Equipo sin entorno gráfico (servidor, SSH)

Si no hay escritorio, el lanzador crea un display virtual y publica el acceso:

```bash
su -c "apt install -y xvfb openbox x11vnc novnc websockify libxcb-cursor0 x11-utils"
./Abrir_Cantante-remoto.sh
# Cliente VNC:      <ip-del-equipo>:5900
# Desde navegador:  http://<ip-del-equipo>:6080/vnc.html
```

El lanzador crea el display virtual, arranca `openbox` (sin gestor de ventanas
la interfaz puede quedar en pantalla negra), publica VNC y noVNC, y espera a
que el display responda antes de abrir la aplicación.

Con sesión gráfica ya iniciada, `./Abrir_Cantante.sh` la usa tal cual.

## Primer uso

1. Abre la aplicación (se inicia en Biblioteca, modo inactivo).
2. **Configuración → Voz e IA**: pega tu clave de Gemini Live (empieza por
   `AIza...`, se obtiene en https://aistudio.google.com/apikey) y guarda.
3. **Configuración → Audio/MIDI**: revisa que aparezcan tu micrófono y salida
   reales, y aplica.
4. Selecciona **Conversación** y pulsa **Conectar voz**.
5. Mantén **Espacio** o el botón para hablar; suelta para enviar.

## Estructura

```
app/cantante/          Código de la aplicación
├── audio/             Captura, reproducción, envolvente de voz
├── conversation/      Conversación con el proveedor (Gemini Live)
├── desktop/           Interfaz Qt y paneles
├── face/              Animación del personaje
├── llm/               Cliente de lenguaje
├── midi/              Entrada y mapeo MIDI (secuenciador ALSA)
├── persona/           Personalidad del personaje
├── speech/            Síntesis y reconocimiento de voz
├── streaming/         Motor de voz local y cliente
└── telemetry.py       Telemetría de sesión
assets/ characters/    Bibliotecas de imágenes y personaje
config/ prompts/       Configuración y personalidad
runtime/               Registros, transcripciones y telemetría (no versionado)
tests/                 Pruebas automatizadas
```

## Pruebas

```bash
.venv/bin/pip install pytest pytest-qt
PYTHONPATH=app .venv/bin/pytest tests/ -q
```

## Telemetría

Cada sesión escribe eventos estructurados en `runtime/session-events.jsonl`
(arranque, cambios de modo, conexión de voz, latencia con percentiles, fallos
de audio, descartes de cola) con identificador de sesión. Claves y secretos
nunca se registran.

## Notas

- Los dispositivos de audio y MIDI se descubren en tiempo de ejecución: no se
  fija ningún nombre de dispositivo.
- MIDI usa el secuenciador ALSA; los puertos que publiquen otras aplicaciones
  se listan como entradas (`aconnect -l` para verlos).
- Esta versión es una adaptación para Linux del proyecto original; la
  aceptación en hardware real queda pendiente de validación en el equipo.

## Licencias

`LICENSE-ElatoAI.txt` y `THIRD_PARTY.md`.