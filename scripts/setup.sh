#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
export UV_CACHE_DIR="$PWD/.local/uv-cache"
export UV_PYTHON_INSTALL_DIR="$PWD/.local/python"
if [ -x .local/bin/uv ]; then
    UV="$PWD/.local/bin/uv"
elif command -v uv >/dev/null 2>&1; then
    UV=uv
else
    echo "Install uv first (on macOS: brew install uv)." >&2
    exit 1
fi
"$UV" sync --locked --python 3.12
if [ "$(uname -s)" = Darwin ]; then
    mkdir -p .local/bin .local/swift-cache
    xcrun swiftc -O -module-cache-path "$PWD/.local/swift-cache" scripts/vision.swift -o .local/bin/hushkoi-vision
elif ! command -v tesseract >/dev/null 2>&1; then
    echo "Tesseract is needed for OCR on this platform." >&2
fi
if [ "${1:-}" != --skip-model ]; then
    .venv/bin/python -m hushkoi.model download
fi
