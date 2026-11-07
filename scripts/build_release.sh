#!/usr/bin/env bash
# Build a release ZIP with source code and docs only.
# Usage: ./scripts/build_release.sh [version]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ "${1:-}" != "" ]; then
  VERSION="$1"
elif [ -d .venv ]; then
  VERSION="$(.venv/bin/python -c 'import jobhunter; print(jobhunter.__version__)')"
else
  VERSION="$(python3 -c 'import jobhunter; print(jobhunter.__version__)')"
fi

mkdir -p dist
ZIP="dist/job-hunter-${VERSION}.zip"
rm -f "$ZIP"

if git rev-parse --git-dir >/dev/null 2>&1 && git rev-parse --verify HEAD >/dev/null 2>&1; then
  git archive --format=zip --prefix="job-hunter-${VERSION}/" -o "$ZIP" HEAD
else
  echo "Aviso: no hay repositorio Git con commits; se empaqueta el árbol actual." >&2
  zip -r "$ZIP" . \
    -x '.git/*' '.venv/*' 'venv/*' 'data/*' 'dist/*' \
       'config.yaml' 'cv.pdf' '.env' '*.log' '*.zip' \
       '__pycache__/*' '*.pyc' '.pytest_cache/*' '.ruff_cache/*'
fi

echo "Creado: $ZIP"
