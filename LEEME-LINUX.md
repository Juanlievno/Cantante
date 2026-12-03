# Cantante — versión Linux

Copia independiente de Cantante 0.4.8 adaptada para ejecutarse en Linux.
Los originales de Windows (`Cantante-v0.4.8`) permanecen intactos.

## 1. Dependencias del sistema (Debian/Ubuntu)

```bash
sudo apt update
sudo apt install -y \
  python3 python3-venv python3-dev python3-pip \
  libportaudio2 libasound2 libasound2-dev \
  espeak-ng \
  libegl1 libgl1 libglib2.0-0 libfontconfig1 libfreetype6 \
  libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3
```

Fedora:
```bash
sudo dnf install python3 python3-devel portaudio-devel alsa-lib espeak-ng \
  mesa-libEGL mesa-libGL glib2 fontconfig freetype libxkbcommon libxkbcommon-x11 dbus
```

Arch:
```bash
sudo pacman -S python portaudio alsa-lib espeak-ng \
  mesa glib2 fontconfig freetype2 libxkbcommon xkeyboard-config dbus
```

## 2. Entorno Python propio

```bash
cd "Cantante-linux"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-linux.txt
```

## 3. Arrancar

```bash
./Abrir_Cantante.sh
```

## 4. Diferencias respecto a la versión Windows

| Aspecto | Windows | Linux |
|---------|---------|-------|
| Arranque | `Abrir_Cantante.bat` | `Abrir_Cantante.sh` |
| intérprete | `.venv/Scripts/python.exe` | `.venv/bin/python` (ya soportado en `streaming/host.py`) |
| Backend de audio | WASAPI / DirectSound / ASIO | ALSA / PulseAudio / PipeWire / JACK vía PortAudio |
| Inventario MIDI | WinMM (`windows_inventory.py`) | `pygame.midi` directo (secuenciador ALSA) |
| Fuente de la interfaz | Segoe UI | DejaVu/Liberation/Noto Sans |
| TTS de reserva | espeak-ng local | espeak-ng (paquete del sistema) |

## 5. Notas de audio y MIDI en Linux

- **Audio:** PortAudio expone los dispositivos del sistema. Si usas PipeWire o
  PulseAudio, aparecen como tales; con JACK puro, las aplicaciones se conectan
  por ruteo. No se fija ningún nombre de dispositivo: se descubren al enumerar.
- **MIDI:** pygame.midi usa el secuenciador ALSA. Los puertos que otras
  aplicaciones publiquen (DAW, teclados virtuales, `snd-virmidi`) se listan
  como entradas. Verifica con `aconnect -l` que el puerto exista.
- **Permisos:** el usuario necesita pertenecer al grupo `audio` para acceso a
  dispositivos de sonido en algunas distribuciones.

## 6. Verificación antes de validar en el equipo

1. `./Abrir_Cantante.sh` abre la ventana sin errores.
2. Configuración → Voz e IA: pega tu clave Gemini y guarda.
3. Audio/MIDI: revisa que aparezcan tus entradas y salidas reales.
4. Conversación → Conectar voz y prueba el micrófono.

Esta versión es una adaptación de código, no una validación en hardware.
La aceptación física en el equipo Linux queda pendiente, igual que en Windows.