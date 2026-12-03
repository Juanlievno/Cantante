#!/usr/bin/env bash
# Arranque de Cantante en equipo SIN entorno grafico (servidor, acceso por SSH).
#
# Crea un display virtual con Xvfb, le añade un gestor de ventanas mínimo
# (openbox) —sin él, Qt no siempre muestra la ventana por VNC— y publica el
# acceso por x11vnc y noVNC. Si ya hay una sesion grafica, la usa tal cual.
#
# Uso:
#   ./Abrir_Cantante-remoto.sh                  # display + openbox + VNC + navegador
#   CANTANTE_VNC=0 ./Abrir_Cantante-remoto.sh    # sin VNC (solo display virtual)
#
# Requiere (Debian/Ubuntu): xvfb openbox x11vnc novnc websockify libxcb-cursor0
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

# ── Display ────────────────────────────────────────────────────────────────
if [ -n "${DISPLAY:-}" ]; then
  echo "[remoto] usando la sesion grafica existente: DISPLAY=$DISPLAY"
else
  for tool in Xvfb openbox x11vnc ss; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "[remoto] Falta $tool. Instala con:"
      echo "        su -c \"apt install -y xvfb openbox x11vnc novnc websockify libxcb-cursor0 iproute2\""
      printf '%s' "Pulsa Enter para salir..."
      read -r _
      exit 1
    fi
  done
  echo "[remoto] iniciando display virtual :99 ($RESOLUTION)"
  Xvfb :99 -screen 0 "$RESOLUTION" -nolisten tcp &
  CHILDREN+=($!)
  export DISPLAY=:99
  DISPLAY_VIRTUAL=1
  # Esperar a que el display acepte conexiones antes de seguir.
  ready=0
  i=0
  while [ $i -lt 20 ]; do
    if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then ready=1; break; fi
    i=$((i + 1))
    sleep 0.5
  done
  if [ "$ready" != "1" ]; then
    echo "[remoto] El display virtual no responde. Revisa si Xvfb arranco."
    printf '%s' "Pulsa Enter para salir..."
    read -r _
    exit 1
  fi
  echo "[remoto] display listo"
fi

# ── Gestor de ventanas mínimo ──────────────────────────────────────────────
# Sin él, Qt puede no mostrar la ventana por VNC (pantalla negra).
if [ "${DISPLAY_VIRTUAL:-0}" = "1" ] && command -v openbox >/dev/null 2>&1; then
  echo "[remoto] iniciando openbox (gestor de ventanas minimo)"
  openbox &
  CHILDREN+=($!)
  sleep 1
fi

# ── Acceso remoto ─────────────────────────────────────────────────────────
# No abortar si un puerto quedó ocupado por una ejecución anterior: el VNC
# directo sigue siendo utilizable aunque noVNC no llegue a abrirse.
port_libre() {
  ss -ltn 2>/dev/null | grep -q ":$1 " && return 1
  return 0
}

if [ "$START_VNC" = "1" ] && command -v x11vnc >/dev/null 2>&1; then
  pkill -f 'websockify' 2>/dev/null || true
  sleep 1
  if port_libre "$RFB_PORT"; then
    echo "[remoto] VNC en el puerto $RFB_PORT (sin contrasena)"
    x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport "$RFB_PORT" &
    CHILDREN+=($!)
    sleep 1
    if command -v websockify >/dev/null 2>&1 && [ -d /usr/share/novnc ]; then
      if port_libre "$NOVNC_PORT"; then
        echo "[remoto] Navegador: http://<ip-de-este-equipo>:$NOVNC_PORT/vnc.html"
        websockify --web=/usr/share/novnc "$NOVNC_PORT" "localhost:$RFB_PORT" &
        CHILDREN+=($!)
      else
        echo "[remoto] puerto $NOVNC_PORT ocupado: noVNC no se inicia, usa un cliente VNC en $RFB_PORT"
      fi
    fi
  else
    echo "[remoto] puerto $RFB_PORT ocupado: no se inicia VNC. Liberalo con: pkill -f x11vnc"
  fi
fi

# ── Aplicacion ────────────────────────────────────────────────────────────
rm -f "$PWD/runtime/application.lock"
echo "[remoto] iniciando Cantante..."
".venv/bin/python" -B -m cantante &
APP_PID=$!
wait "$APP_PID"
status=$?
echo "[remoto] Cantante termino con codigo $status"
exit $status