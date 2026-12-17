#!/bin/bash
# Keep tool environments and large dependencies on the development SSD.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
STORAGE="${PERCEPTION_STORAGE:-/Volumes/Extreme-SSD-APFS/Development/PerceptionLab}"
if [ ! -d "$STORAGE" ]; then echo "Connect the development SSD first: $STORAGE"; exit 1; fi
mkdir -p "$STORAGE/desktop/web"
if [ ! -x "$STORAGE/venv/bin/python" ]; then uv venv "$STORAGE/venv"; fi
uv pip install --python "$STORAGE/venv/bin/python" -e "$REPO[desktop]"
cp "$REPO/desktop/web/package.json" "$REPO/desktop/web/package-lock.json" "$STORAGE/desktop/web/"
npm --prefix "$STORAGE/desktop/web" ci
if [ ! -e "$REPO/desktop/web/node_modules" ]; then
  ln -s "$STORAGE/desktop/web/node_modules" "$REPO/desktop/web/node_modules"
fi
# Xcode's SDK provides Vision; this builds a small command-line worker, not an app.
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Volumes/Extreme-SSD-APFS/Applications/Xcode.app/Contents/Developer}"
xcrun swiftc -O "$REPO/desktop/native/VisionWorker.swift" -o "$STORAGE/desktop/vision-worker"
npm --prefix "$REPO/desktop/web" run build
printf '\nReady. Launch with: %s/scripts/desktop\n' "$REPO"
