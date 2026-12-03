#!/usr/bin/env bash
# Arranque de Cantante en Linux. Equivalente a Abrir_Cantante.bat.
set -u

cd "$(dirname "$(readlink -f "$0")")"

export CANTANTE_HOME="$PWD"
export PYTHONPATH="$PWD/app"
export PYGAME_HIDE_SUPPORT_PROMPT=1
export PYTHONDONTWRITEBYTECODE=1
# SD_ENABLE_ASIO solo existe en Windows; en Linux PortAudio usa ALSA/PulseAudio/JACK.

if [ ! -x ".venv/bin/python" ]; then
  echo "Falta el entorno Python propio (.venv/bin/python)."
  echo "Créalo con: python3 -m venv .venv && .venv/bin/pip install -r requirements-linux.txt"
  printf '%s' "Pulsa Enter para salir..."
  read -r _
  exit 1
fi

".venv/bin/python" -B -m cantante
status=$?
if [ $status -ne 0 ]; then
  echo
  echo "Cantante terminó con código $status."
  printf '%s' "Pulsa Enter para salir..."
  read -r _
fi
exit $status