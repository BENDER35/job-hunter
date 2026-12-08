#!/usr/bin/env bash
# Termux CLI para sc_trab_1
# Uso: bash termux/sc-trab-1.sh [--install|--list|--run N] [argumentos...]
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python no encontrado. Ejecuta: pkg install python" >&2
  exit 1
fi
if [[ "${1:-}" == "--install" ]]; then
  pkg install -y python git 2>/dev/null || true
  [[ -f requirements.txt ]] && "$PY" -m pip install -r requirements.txt
  exit 0
fi
mapfile -t CANDS < <(
  {
    find . -maxdepth 1 -type f \( -name '*.py' -o -name '*.sh' \) \
      ! -name 'mirror*' ! -name 'verify*' ! -name 'setup.py' ! -name 'uninstall.py' -printf '%f\n'
    for m in */__main__.py; do [[ -f "$m" ]] && printf 'module:%s\n' "${m%/__main__.py}"; done
  } | sort -u
)
if [[ ${#CANDS[@]} -eq 0 ]]; then
  echo "No se encontraron programas ejecutables." >&2
  exit 1
fi
if [[ "${1:-}" == "--list" ]]; then printf '%s\n' "${CANDS[@]}"; exit 0; fi
CHOICE=""
if [[ "${1:-}" == "--run" ]]; then
  CHOICE="${2:-}"; shift 2 || true
else
  echo "== sc_trab_1 =="
  i=1
  for c in "${CANDS[@]}"; do printf '%2d) %s\n' "$i" "$c"; i=$((i+1)); done
  read -r -p "Elige [1-${#CANDS[@]}]: " CHOICE
fi
if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || (( CHOICE < 1 || CHOICE > ${#CANDS[@]} )); then
  echo "Opción inválida." >&2
  exit 2
fi
TARGET="${CANDS[$((CHOICE-1))]}"
case "$TARGET" in
  module:*) exec "$PY" -m "${TARGET#module:}" "$@" ;;
  *.py)     exec "$PY" "$TARGET" "$@" ;;
  *.sh)     exec bash "$TARGET" "$@" ;;
  *)        echo "Tipo no soportado: $TARGET" >&2; exit 3 ;;
esac
