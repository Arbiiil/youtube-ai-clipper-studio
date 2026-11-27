# Panduan Cepat Menjalankan di Laptop/PC Lokal

Berbasis [NaufalRizqullah/opensource-clipping](https://github.com/NaufalRizqullah/opensource-clipping) (MIT) dengan tambahan:
- **Gemini Auto-Fallback Otomatis:** `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.6-flash` (otomatis pindah jika `503`/`429`/`404`).
- **Cek Status Model Gemini** langsung dari halaman **Settings**.
- **Web Studio terintegrasi (1 server di port 8000)** dengan progres unduhan real-time, filter cookie YouTube otomatis di browser, AI Voice-Over (`edge-tts`), dan watermark teks.
- **Perbaikan unduhan YouTube:** Auto-deteksi runtime Node.js untuk `yt-dlp`, paksa IPv4, dan prioritas stream HTTPS (menghindari format HLS raksasa).

## Prasyarat
1. **Python 3.10–3.12**
2. **Node.js 18+** (untuk build tampilan React)
3. **FFmpeg** tersedia di `PATH`
   - Windows: `winget install Gyan.FFmpeg`
   - macOS: `brew install ffmpeg`
   - Ubuntu/Debian: `sudo apt install ffmpeg`

## Cara Menjalankan

### Windows
```bat
git clone <URL_REPO_ANDA>
cd youtube-ai-clipper-studio
start_web.bat
```

### macOS / Linux
```bash
git clone <URL_REPO_ANDA>
cd youtube-ai-clipper-studio
chmod +x start_web.sh
./start_web.sh
```

Lalu buka **http://127.0.0.1:8000** di browser Anda:
1. Masuk ke **Settings** → masukkan **Google Gemini API Key** Anda → klik **Simpan Settings** (tersimpan otomatis di `outputs/.runtime_settings.json`).
2. Masuk ke **New Job** → tempel URL YouTube → pilih resolusi (720p/1080p), jumlah klip, efek subtitle/hook → klik **Mulai Clipping**.

*(Jika ingin memakai mode Podcast Split-Screen / Camera Switch atau YOLOv8, install juga `torch`, `torchaudio`, `pyannote.audio`, `ultralytics` dari `requirements.txt`.)*
