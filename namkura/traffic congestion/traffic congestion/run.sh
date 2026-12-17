#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ -x ".venv/Scripts/python.exe" ]; then
  PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python"
fi

if [ ! -f "data/generated/chennai_traffic_6m.csv" ]; then
  echo "[1/4] Generating 6-month synthetic Chennai traffic dataset..."
  "$PY" -m data.generate
fi

if [ ! -f "data/cache/chennai_drive.graphml" ]; then
  echo "[2/4] Downloading & caching Chennai District OSMnx road network..."
  "$PY" -m data.network
fi

if [ ! -f "model/artifacts/traffic_models.joblib" ]; then
  echo "[3/4] Training LightGBM models & generating SHAP plots..."
  "$PY" -m model.train
fi

echo "[4/4] Starting FastAPI backend (port 8000) and Vite frontend (port 5173)..."
"$PY" -m uvicorn api.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

trap 'kill "$API_PID" 2>/dev/null || true' EXIT

cd "$ROOT_DIR/web"
if [ ! -d "node_modules" ]; then
  npm install
fi
npm run dev
