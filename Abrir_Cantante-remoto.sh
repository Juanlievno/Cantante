#!/usr/bin/env bash
# Arranque de Cantante en equipo SIN entorno grafico (servidor, SSH).
# Crea un display virtual con Xvfb y publica el acceso por VNC y noVNC.
# Si ya hay una sesion grafica (DISPLAY definido), la usa tal cual.
#
# Uso:
#   ./Abrir_Cantante-remoto.sh              # display virtual + VNC + noVNC
#   CANTANTE_VNC=0 ./Abrir_Cantante-remoto.sh   # solo display virtual (sin VNC)
#
# Requiere (Debian/Ubuntu): xvfb x11vnc novnc websockify
set -u

cd "$(dirname "$(readlink -f "$0")")"

export PYTHONPATH="$PWD/app"
export PYGAME_HIDE_SUPPORT_PROMPT=1
export PYTHONDONTWRITEBYTECODE=1

RFB_PORT="${RFB_PORT:-5900}"
NOVNC_PORT="${NOVNC_PORT:-6080}"
RESOLUTION="${RESOLUTION:-1280x800x24}"
START_VNC="${CANTANTE_VNC:-1}"

CHILDREN=()
cleanup() {
  echo "[remoto] deteniendo..."
  for pid in "${CHILDREN[@]:-}"; do
    [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

if [ -n "${DISPLAY:-}" ]; then
  echo "[remoto] usando la sesion grafica existente: DISPLAY=$DISPLAY"
else
  if ! command -v Xvfb >/dev/null 2>&1; then
    echo "[remoto] Falta Xvfb. Instala con:"
    echo "        su -c \"apt install -y xvfb x11vnc novnc websockify libxcb-cursor0\""
    printf '%s' "Pulsa Enter para salir..."
    read -r _
    exit 1
  fi
  echo "[remoto] iniciando display virtual :99 ($RESOLUTION)"
  Xvfb :99 -screen 0 "$RESOLUTION" -nolisten tcp &
  CHILDREN+=($!)
  export DISPLAY=:99
  sleep 2
fi

if [ "$START_VNC" = "1" ]; then
  if command -v x11vnc >/dev/null 2>&1; then
    echo "[remoto] VNC en el puerto $RFB_PORT (sin contrasena)"
    x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport "$RFB_PORT" &
    CHILDREN+=($!)
    sleep 1
    if command -v websockify >/dev/null 2>&1 && [ -d /usr/share/novnc ]; then
      echo "[remoto] Navegador: http://<ip-de-este-equipo>:$NOVNC_PORT/vnc.html"
      websockify --web=/usr/share/novnc "$NOVNC_PORT" "localhost:$RFB_PORT" &
      CHILDREN+=($!)
    fi
  else
    echo "[remoto] x11vnc no instalado: solo display virtual, sin acceso remoto"
  fi
fi

echo "[remoto] iniciando Cantante..."
exec ".venv/bin/python" -B -m cantante