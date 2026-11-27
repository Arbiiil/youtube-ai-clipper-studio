@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Membuat virtual environment .venv...
  python -m venv .venv
  .venv\Scripts\pip install --upgrade pip
  .venv\Scripts\pip install "numpy==1.26.4" "mediapipe==0.10.21" "opencv-python==4.11.0.86" "protobuf>=4.25.3,<5" "yt-dlp[default]" "faster-whisper" "google-genai" "openai>=2.6,<3" "httpx>=0.27,<1" "jsonschema>=4.23,<5" "Pillow" "requests" "python-dotenv" "fastapi" "uvicorn[standard]" "python-multipart" "pydantic" "edge-tts" "gdown"
)

if not exist "web\dashboard\dist\index.html" (
  echo Building React Web Studio...
  pushd web\dashboard
  call npm install
  call npm run build
  popd
)

echo Menjalankan OpenSource Clipping Studio di http://127.0.0.1:8000
.venv\Scripts\uvicorn web.api.app:app --host 127.0.0.1 --port 8000
