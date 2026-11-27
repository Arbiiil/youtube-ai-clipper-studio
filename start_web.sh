#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "📦 Membuat virtual environment .venv..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip -q
  .venv/bin/pip install "numpy==1.26.4" "mediapipe==0.10.21" "opencv-python==4.11.0.86" \
    "protobuf>=4.25.3,<5" "yt-dlp[default]" "faster-whisper" "google-genai" \
    "openai>=2.6,<3" "httpx>=0.27,<1" "jsonschema>=4.23,<5" "Pillow" "requests" \
    "python-dotenv" "fastapi" "uvicorn[standard]" "python-multipart" "pydantic" \
    "edge-tts" "gdown"
fi

if [ ! -f "web/dashboard/dist/index.html" ]; then
  echo "🎨 Building React Web Studio..."
  (cd web/dashboard && npm install && npm run build)
fi

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

echo "🎬 Menjalankan OpenSource Clipping Studio di http://${HOST}:${PORT}"
exec "$ROOT_DIR/.venv/bin/uvicorn" web.api.app:app --host "$HOST" --port "$PORT"
