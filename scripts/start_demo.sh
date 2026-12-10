#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
command -v java >/dev/null 2>&1 || { echo "❌ Java 17+ est introuvable."; exit 1; }
BASEX_INSTALL_DIR="${BASEX_INSTALL_DIR:-/opt/basex}"
[ -x "$BASEX_INSTALL_DIR/bin/basexserver" ] || { echo "❌ BaseX est introuvable. Configure BASEX_INSTALL_DIR."; exit 1; }
PYTHON=".venv/bin/python"
[ -x "$PYTHON" ] || PYTHON=python3
export BASEX_JVM="-Dorg.basex.path=$(pwd)/data/basex-instance"
if ! "$PYTHON" scripts/test_basex.py 2>/dev/null; then
  "$BASEX_INSTALL_DIR/bin/basexserver" -n127.0.0.1 "-p${BASEX_PORT:-1984}" &
  sleep 2
  "$PYTHON" scripts/test_basex.py
fi
exec "$PYTHON" -m backend.server
