<div align="center">

# J.A.R.V.I.S.

**Asisten suara lokal dan offline untuk booth SMK Nurul Jadid**

Expo Pendidikan dan Bazar UMKM 2027 · Haul Masyayikh dan Harlah ke-78 · 1–4 Januari 2027

[![Offline 100%](https://img.shields.io/badge/offline-100%25-0E7490?style=flat-square&labelColor=0F172A)](#keamanan-dan-privasi)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0E7490?style=flat-square&labelColor=0F172A)](#kebutuhan-sistem)
[![Linux dan Windows](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-0E7490?style=flat-square&labelColor=0F172A)](#kebutuhan-sistem)
[![Lisensi MIT](https://img.shields.io/badge/lisensi-MIT-0E7490?style=flat-square&labelColor=0F172A)](LICENSE)

`faster-whisper small int8` · `Ollama gemma3:4b` · `Piper id_ID-news_tts-medium` · `FastAPI + WebSocket`

<img src="Docs/Screen1.png" alt="Tampilan HUD J.A.R.V.I.S." width="720">

</div>

J.A.R.V.I.S. melayani pengunjung booth **SMK Nurul Jadid** pada **Expo Pendidikan dan Bazar UMKM 2027** dalam rangka **Haul Masyayikh dan Harlah ke-78 Pondok Pesantren Nurul Jadid** (1–4 Januari 2027). Pengunjung menahan tombol **Spasi** (atau menyentuh orb di layar), mengajukan pertanyaan, lalu J.A.R.V.I.S. menjawab dengan suara dan teks di HUD futuristik.

Seluruh pemrosesan berjalan di komputer booth: **faster-whisper small (int8)** untuk STT, **Ollama** (`gemma3:4b` secara bawaan) untuk LLM, dan **Piper** (`id_ID-news_tts-medium`) untuk TTS. Tidak ada CDN, API cloud, atau koneksi internet yang dibutuhkan saat beroperasi.

## Daftar Isi

| Untuk operator | Untuk pengembang |
| --- | --- |
| [Mulai Cepat](#mulai-cepat-instalasi-otomatis) | [Arsitektur](#arsitektur) |
| [Fitur Utama](#fitur-utama) | [Konfigurasi](#konfigurasi) |
| [Kebutuhan Sistem](#kebutuhan-sistem) | [Knowledge Base Lokal SMK](#knowledge-base-lokal-smk-knowledgejson) |
| [Instalasi dan Model Offline](#instalasi-dan-model-offline) | [Melatih Pengetahuan Umum Global](#melatih-pengetahuan-umum-global-global_knowledge) |
| [Menjalankan](#menjalankan) | [Pembelajaran & Crawler Online](#pembelajaran--crawler-online-opsional) |
| [Menu CLI & Shortcut Kontrol](#menu-cli--shortcut-kontrol-run-restart-stop-crawler-dashboard) | [Protokol WebSocket](#protokol-websocket-ws) |
| [Kamera dan Kontrol Tangan](#kamera-dan-kontrol-tangan) | [Mode Kiosk dan Autostart](#mode-kiosk-dan-autostart) |
| [SOP Operasional Booth](#sop-operasional-booth) | [Pengujian](#pengujian) |
| [Troubleshooting](#troubleshooting) | [Kinerja Terukur](#kinerja-terukur) |
| [Keamanan dan Privasi](#keamanan-dan-privasi) | [Struktur Proyek](#struktur-proyek) |
| [Lisensi](#lisensi) | |

## Mulai Cepat (Instalasi Otomatis)

Panduan langkah demi langkah yang lebih ringkas untuk operator ada di [`INSTALL.md`](INSTALL.md). Untuk pengguna teknis, perintah berikut sudah menyiapkan Python environment, dependensi, Ollama, model AI, dan shortcut Desktop:

**Linux**
```bash
git clone https://github.com/areybra/JarvisLocal.git && cd JarvisLocal
chmod +x install.sh && ./install.sh
```

**Windows 10/11 (64-bit):** klik dua kali `install.bat`, atau dari PowerShell:
```powershell
git clone https://github.com/areybra/JarvisLocal.git; cd JarvisLocal
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Setelah selesai, jalankan lewat ikon Desktop **J.A.R.V.I.S.** (atau `./start.sh` di Linux / `start.bat` di Windows). Opsi lengkap, instalasi manual, dan troubleshooting: [`INSTALL.md`](INSTALL.md).

> [!TIP]
> Kontrol server, crawler daemon, dan dashboard tersedia lewat `./menu.sh` (Linux) atau `menu.bat` (Windows). Lihat bagian [Menu CLI & Shortcut Kontrol](#menu-cli--shortcut-kontrol-run-restart-stop-crawler-dashboard).

## Fitur Utama

- **HUD Web layar penuh** (`static/`) dengan Canvas Core Orb reaktif audio dan latar `#050811` + aksen neon cyan `#00F0FF`.
- **Kamera layar penuh + kontrol tangan**: feed webcam tampil penuh di belakang HUD (tombol **KAMERA ON/OFF** di kanan atas; bila kamera tidak tersedia, HUD kembali ke latar gelap). MediaPipe HandLandmarker offline melacak hingga dua tangan: cubit untuk memilih/menggeser, dua tangan untuk zoom, dan **kepalkan tangan untuk bicara** (tahan kepalan untuk merekam, buka tangan untuk mengirim).
- **Empat status visual**: `IDLE` (siaga), `LISTENING` (mendengarkan), `THINKING` (menganalisis), `SPEAKING` (menjawab dengan orb biru/oranye dan subtitle tersinkron).
- **Push-to-talk**: tahan tombol Spasi, kepalkan tangan di depan kamera, tahan/jentikkan orb di layar sentuh, atau tombol USB eksternal yang dipetakan ke tombol Spasi. Lepas untuk mengirim.
- **Subtitle tersinkron dengan suara** di bagian bawah layar: pertanyaan pengunjung dan jawaban yang ditampilkan per kalimat tepat saat audio kalimat tersebut mulai diputar (tidak lagi teks mendahului suara).
- **Knowledge base lokal SMK** di `knowledge.json`: profil, enam program keahlian, kompetensi, prospek karier, laboratorium, ekstrakurikuler, prestasi, mitra industri, guru/staf, FAQ, alumni, serta info Expo/Haul/Harlah ke-78. Prompt hanya menyisipkan potongan yang relevan (`kb_max_chars`).
- **Pengetahuan umum global terpisah** di `global_knowledge/`: sumber `.txt/.md/.json/.jsonl/.csv` dilatih/diindeks dengan `scripts/train_global.py` menjadi `global_knowledge/global_knowledge.json`. Data global tidak tercampur dengan profil SMK dan disisipkan sebagai blok konteks tersendiri hanya saat relevan (`global_kb_max_chars`).
- **Pipeline streaming tersinkron**: token LLM dipecah per kalimat; sintesis Piper dipipeline agar token kalimat berikutnya tetap mengalir, lalu teks tiap kalimat (`assistant_delta` dengan `sync_audio: true`) dikirim berpasangan dengan PCM-nya. Klien menampilkan teks saat audio kalimat itu mulai diputar lewat Web Audio, sehingga teks dan suara muncul bersamaan.
- **Jalur cepat FAQ & cache jawaban**: semua FAQ di `knowledge.json` dipra-sintesis Piper di latar belakang saat startup; pertanyaan FAQ yang cocok diputar ulang langsung tanpa Ollama/Piper, dan jawaban LLM untuk pertanyaan berulang disimpan di cache LRU/TTL di memori. Pada mesin uji, pertanyaan FAQ/berulang merespons dalam ±2,8–3,1 dtk dari `ptt_stop` sampai audio pertama/final (terutama waktu STT).
- **Tahan gangguan**: audio mikrofon 16 kHz mono PCM16 direkam lewat `AudioWorklet` di audio thread (fallback `ScriptProcessorNode`) agar tidak terpotong saat hand tracking sibuk di main thread, batas 30 detik, gerbang RMS/energi, fallback sopan saat STT kosong, timeout `playback_done`, pemulihan F5 cepat ke `IDLE`.
- **Tanpa dependensi CDN**: font memakai font sistem/monospace, ikon berupa SVG lokal, audio memakai Web Audio API bawaan browser. Library kamera/tangan disimpan lokal di `static/vendor/` sehingga tetap berjalan 100% offline.

## Arsitektur

```
Browser HUD (Chromium layar penuh, Web Audio API)
   │  WebSocket ws://localhost:8000/ws
   │  PTT start/stop, PCM16 16 kHz ↑, PCM16 22.05 kHz ↓, event state
   ▼
FastAPI + Uvicorn (server.py, engine.py, utils.py)
   ├── faster-whisper small int8  (~0.5–0.9 GB RAM)  STT Bahasa Indonesia
   ├── Ollama /api/chat streaming (gemma3:4b, ~2.9 GB RAM)  LLM asisten booth
   └── Piper id_ID-news_tts-medium (~0.2 GB RAM)  TTS per kalimat

Sumber pengetahuan (dimuat terpisah):
   ├── knowledge.json                          → profil SMK, booth, Expo/Haul/Harlah
   └── global_knowledge/global_knowledge.json  → pengetahuan umum global hasil train_global.py
```

Berkas `client.py` lama (klien JACK) disimpan sebagai arsip dan **tidak dipakai lagi**; peran klien kini dijalankan oleh browser.

## Kebutuhan Sistem

- Linux 64-bit atau Windows 10/11 64-bit, dengan speaker dan mikrofon.
- Python **3.11 atau lebih baru** (disarankan 3.12, 64-bit); installer menyiapkan `.venv` otomatis. [`uv`](https://docs.astral.sh/uv/) dan `pip` didukung.
- [Ollama](https://ollama.com) terpasang dan berjalan di `http://127.0.0.1:11434` (installer Linux/Windows dapat memasangnya otomatis).
- Browser Chromium/Google Chrome/Edge (disarankan untuk mode kiosk). Firefox juga dapat membuka HUD.
- Ruang disk untuk model: faster-whisper small ±0,5 GB, Piper voice ±65 MB, model Ollama `gemma3:4b` ±3,4 GB (siapkan ±5 GB kosong).
- Target memori layanan JARVIS: < 6,5 GB. Server Python ±0,6–1,2 GB (termasuk cache FAQ/jawaban) + Ollama `gemma3:4b` ±2,9–3,8 GB (total layanan ±3,5–5,0 GB; sisanya sistem operasi dan browser kiosk).

## Instalasi dan Model Offline

### Cara otomatis (disarankan)

```bash
# Linux
./install.sh

# Windows (PowerShell) — atau klik dua kali install.bat
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Installer otomatis membuat `.venv`, memasang dependensi, memasang/menjalankan Ollama bila memungkinkan, mengunduh ketiga model, dan membuat shortcut Desktop (**JARVIS**, **JARVIS Kiosk**, **JARVIS Restart**, **JARVIS Stop**, **JARVIS Menu**). Opsi lengkap serta langkah manual ada di [`INSTALL.md`](INSTALL.md).

### Cara manual

```bash
# 1. Virtual environment dan dependensi Python (butuh Python 3.11+)
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
# atau: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# Windows PowerShell: py -3.12 -m venv .venv; .venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Pastikan Ollama aktif, lalu unduh semua model (butuh internet sekali saja)
.venv/bin/python scripts/setup_models.py
# Windows PowerShell: .venv\Scripts\python.exe scripts\setup_models.py
# Linux juga bisa lewat pembungkus lama: bash scripts/setup_models.sh
```

`scripts/setup_models.py` (dipanggil juga oleh `scripts/setup_models.sh`) mengunduh:

1. `Systran/faster-whisper-small` → `models/faster-whisper-small/`
2. `rhasspy/piper-voices` `id_ID-news_tts-medium.onnx` + `.onnx.json` → `voices/`
3. Model LLM dari `config.json` (`gemma3:4b`) melalui `ollama pull`

Setelah langkah ini selesai, **cabut koneksi internet** dan seluruh sistem tetap berjalan normal.

## Menjalankan

Cara cepat (server latar belakang + browser otomatis):

```bash
# Linux
./start.sh
./start.sh --kiosk      # mode layar penuh

# Windows (Command Prompt / PowerShell)
start.bat
start.bat --kiosk
```

Atau jalankan server langsung di foreground:

```bash
# Pastikan Ollama aktif (biasanya sudah sebagai service)
ollama list
ollama serve   # hanya jika belum berjalan sebagai service

# Linux — server JARVIS di http://localhost:8000
.venv/bin/python server.py

# Windows (PowerShell)
.venv\Scripts\python.exe server.py

# Opsional: port lain bila 8000 terpakai
.venv/bin/python server.py --port 8080
```

Hentikan server latar belakang dengan `./stop.sh` (Linux) atau `stop.bat` (Windows), atau restart dengan `./restart.sh` / `restart.bat`. Log server latar belakang ada di `.jarvis/server.log` (Linux) dan `.jarvis\server.err.log` (Windows).

### Menu CLI & Shortcut Kontrol (Run, Restart, Stop, Crawler, Dashboard)

Installer membuat shortcut **JARVIS** (run), **JARVIS Kiosk**, **JARVIS Restart**, **JARVIS Stop**, dan **JARVIS Menu** di Desktop Linux (`JARVIS*.desktop`) serta Desktop/Start Menu Windows (`JARVIS*.lnk`). Semua shortcut menjalankan skrip kontrol yang sama dengan perintah berikut:

| Tindakan | Linux | Windows |
| --- | --- | --- |
| Menu interaktif | `./menu.sh` | `menu.bat` |
| Jalankan server + browser | `./start.sh` | `start.bat` |
| Restart server | `./restart.sh` | `restart.bat` |
| Hentikan server | `./stop.sh` | `stop.bat` |
| Status semua layanan | `./menu.sh status` | `menu.bat status` |

Menu interaktif `./menu.sh` / `menu.bat` berisi:

1. **J.A.R.V.I.S. server** — Run, Run Kiosk, Restart, Stop, Status.
2. **Crawler & dashboard** — Run daemon crawler dengan interval, Run daemon tanpa `--interval` (memakai setelan `crawler_sources.json`), Run sekali (`--once`), buka Dashboard, Restart/Stop crawler daemon, Restart/Stop dashboard, dan Status.
3. **Status semua layanan** — server, crawler daemon, dan dashboard sekaligus.

Perintah langsung tanpa menu (cocok untuk skrip/terminal):

```bash
# Server
./menu.sh server run            # atau: ./start.sh
./menu.sh server run --kiosk    # atau: ./start.sh --kiosk
./menu.sh server restart        # atau: ./restart.sh
./menu.sh server stop           # atau: ./stop.sh
./menu.sh server status

# Crawler ilmiah/ensiklopedia daemon (berjalan di latar belakang)
./menu.sh crawler run                    # pakai crawl_interval_hours dari crawler_sources.json
./menu.sh crawler run --interval 3600    # interval kustom dalam detik
./menu.sh crawler once                   # satu siklus lalu keluar
./menu.sh crawler restart
./menu.sh crawler stop
./menu.sh crawler status

# Dashboard crawler (http://localhost:8001)
./menu.sh crawler dashboard              # start bila belum, lalu buka browser
./menu.sh crawler dashboard --no-browser
./menu.sh crawler dashboard-restart
./menu.sh crawler dashboard-stop
```

Di Windows, ganti `./menu.sh` dengan `menu.bat` (atau jalankan `.venv\Scripts\python.exe scripts\jarvis_cli.py ...`).

- **Dengan interval**: `crawler run --interval 3600` (menu juga menerima `30m`, `1h`, `1d`) — daemon mengulang siklus tiap interval tersebut.
- **Tanpa `--interval`**: `crawler run` tetap berupa daemon dan memakai `settings.crawl_interval_hours` di `crawler_sources.json` (bawaan 24 jam). Bila ingin satu siklus saja, pilih **Run crawler sekali (`--once`)**.
- State dan log layanan latar belakang disimpan di `.jarvis/` (di-gitignore): `server.pid`, `server.log`, `crawler.json`, `crawler.log`, `dashboard.json`, `dashboard.log`. Server, crawler daemon, dan dashboard tetap berjalan setelah menu ditutup; hentikan lewat menu atau `stop`/`dashboard-stop`.
- Stop server mencari proses `server.py` milik folder proyek ini, jadi tetap bekerja meski server dijalankan manual tanpa `.jarvis/server.pid`.

Buka `http://localhost:8000` di browser, izinkan akses mikrofon, lalu tekan **F11** untuk layar penuh (atau gunakan `scripts/start_kiosk.sh`).

Saat pertama kali dimuat, server memuat faster-whisper dan Piper (±4 detik), lalu melakukan *warm-up* Ollama di latar belakang agar jawaban pertama lebih cepat. Periksa kesiapan:

```bash
curl -s http://localhost:8000/api/health
```

Contoh respons: `stt_loaded: true`, `tts_loaded: true`, `llm_warmed_up: true`, `llm_reachable: true`, `knowledge: "SMK Nurul Jadid"`, `global_knowledge_entries: 0` (atau jumlah entri global yang dimuat), beserta `rss_mb` dan `system_used_mb`.

> **Penting:** akses mikrofon browser hanya diizinkan pada origin aman. `http://localhost` dan `http://127.0.0.1` dianggap aman; membuka lewat IP LAN (`http://192.168.x.x`) dapat memblokir `getUserMedia`. Gunakan mesin booth itu sendiri atau port-forward SSH.

## Konfigurasi

Salin `config.json` menjadi `.config.json` untuk override lokal tanpa mengubah berkas default; server memprioritaskan `.config.json` bila ada.

| Key | Default | Keterangan |
| --- | --- | --- |
| `host` | `0.0.0.0` | Alamat bind server. Gunakan `127.0.0.1` bila hanya untuk mesin lokal. |
| `port` | `8000` | Port HTTP + WebSocket. Dapat ditimpa `--port`. |
| `model_name` | `gemma3:4b` | Nama model Ollama. `qwen3:*` otomatis mendapat `/no_think` dan `think: false`. |
| `ollama_url` | `http://127.0.0.1:11434` | Endpoint Ollama lokal. |
| `voice` | `voices/id_ID-news_tts-medium.onnx` | Berkas suara Piper (relatif terhadap folder proyek). |
| `piper_length_scale` | `1.05` | Kecepatan bicara Piper (>1 lebih lambat). |
| `stt_model` | `models/faster-whisper-small` | Direktori model faster-whisper lokal (`local_files_only`). |
| `stt_compute_type` | `int8` | Kuantisasi faster-whisper. |
| `stt_language` | `id` | Bahasa STT. |
| `stt_beam_size` | `1` | Ukuran beam search faster-whisper (`1` = tercepat, tanpa beam). |
| `stt_cpu_threads` | `6` | Jumlah thread CPU untuk STT (otomatis dibatasi jumlah inti tersedia). |
| `history_length` | `1` | Jumlah pasangan tanya-jawab terakhir yang diingat per sesi. `0` = tanpa riwayat. |
| `history_max_chars` | `280` | Batas karakter tiap pesan riwayat agar prompt tetap ringkas. |
| `max_response_tokens` | `60` | Batas token jawaban LLM (target maksimal 2 kalimat pendek). |
| `num_ctx` | `2048` | Ukuran konteks Ollama. |
| `temperature` | `0.25` | Kreativitas jawaban (rendah = konsisten). |
| `num_threads` | `12` | Jumlah thread CPU Ollama (`0` = otomatis). Sesuaikan dengan inti CPU booth. |
| `keep_alive` | `-1` | Model tetap termuat di RAM selama booth beroperasi (hindari muat ulang). |
| `kb_max_chars` | `420` | Batas karakter konteks lokal SMK yang disisipkan ke prompt per pertanyaan (potongan FAQ/fakta paling relevan diprioritaskan). |
| `global_kb_max_chars` | `250` | Batas karakter konteks pengetahuan global yang disisipkan per pertanyaan. |
| `max_audio_seconds` | `30` | Batas durasi rekaman per pertanyaan; lebihan dipotong. |
| `knowledge_file` | `knowledge.json` | Berkas knowledge base lokal SMK & booth. |
| `global_knowledge_file` | `global_knowledge/global_knowledge.json` | Berkas indeks pengetahuan umum global. |
| `global_knowledge_enabled` | `true` | Aktif/nonaktifkan penyisipan pengetahuan global. |
| `faq_cache_enabled` | `true` | Pra-sintesis audio semua FAQ di `knowledge.json` saat startup; pertanyaan yang cocok langsung diputar ulang tanpa Ollama/Piper. |
| `answer_cache_enabled` | `true` | Cache LRU/TTL jawaban LLM untuk pertanyaan berulang (kunci dinormalisasi: huruf kecil, tanpa tanda baca, urutan kata diabaikan). |
| `answer_cache_entries` | `64` | Kapasitas maksimum cache jawaban LLM. |
| `answer_cache_ttl_s` | `3600` | Umur cache jawaban dalam detik (`0` = tanpa kedaluwarsa). |
| `booth_name` | `SMK Nurul Jadid · Expo Harlah & Haul ke-78` | Label booth pada HUD (bila `knowledge.json` tidak memuat `name`). |
| `system_prompt` | persona J.A.R.V.I.S. | Prompt mode lokal ringkas (maks. 2 kalimat pendek, kalimat pertama langsung inti maks. 12 kata) dengan placeholder `{knowledge_name}` dan `{knowledge_info}`. |
| `global_system_prompt` | persona J.A.R.V.I.S. | Prompt mode global terpisah (tanpa konteks SMK) dengan placeholder `{global_info}`. |

## Knowledge Base Lokal SMK (`knowledge.json`)

Isi `knowledge.json` disusun dari sumber utama `databasesmknj.sql` serta pelengkap `smknj.sch.id` dan `nuruljadid.net`. Struktur utamanya:

```json
{
  "name": "SMK Nurul Jadid",
  "short_name": "SMKNJ",
  "tagline": "SMK Bisa & SMK Hebat",
  "description": "Profil singkat sekolah.",
  "booth": {
    "name": "Booth SMK Nurul Jadid",
    "event": "Expo Pendidikan dan Bazar UMKM 2027",
    "occasion": "Haul Masyayikh dan Harlah ke-78 Pondok Pesantren Nurul Jadid",
    "theme": "Meneguhkan Tradisi, Melanjutkan Kebermanfaatan",
    "dates": "1 sampai 4 Januari 2027",
    "peak": "Ahad, 3 Januari 2027; Haul Masyayikh pukul 08.00 WIB dan Harlah ke-78 pukul 20.00 WIB",
    "venue": "Pondok Pesantren Nurul Jadid, Karanganyar, Paiton, Probolinggo",
    "description": "Deskripsi kehadiran booth."
  },
  "identity": {
    "npsn": "20553240",
    "nsm": "322052022001",
    "accreditation": "B (90)",
    "founded": "2005",
    "operated": "2008",
    "address": "Alamat lengkap",
    "phone": "+62-822-6468-2385",
    "whatsapp": "0812-5907-5405",
    "email": "smknurja.paiton@gmail.com",
    "website": "https://www.smknj.sch.id",
    "psb_website": "https://psb.nuruljadid.net/"
  },
  "vision": "Visi sekolah.",
  "missions": ["Misi pertama.", "Misi kedua."],
  "school_stats": { "students": 244, "teachers_staff": 42, "programs": 6 },
  "programs": [
    {
      "code": "RPL",
      "name": "Rekayasa Perangkat Lunak",
      "description": "Deskripsi program.",
      "competencies": [{ "name": "Kompetensi", "detail": "Penjelasan." }],
      "careers": [{ "role": "Prospek karier", "detail": "Penjelasan." }],
      "partners": ["Nama mitra industri"]
    }
  ],
  "facilities": [{ "name": "Laboratorium", "program": "TKJ", "description": "Deskripsi.", "equipment": ["Peralatan"] }],
  "services": [{ "name": "Layanan", "description": "Deskripsi." }],
  "extracurriculars": [{ "name": "Pramuka", "type": "Wajib", "coach": "Pembina" }],
  "achievements": [{ "title": "Prestasi", "year": "2026", "description": "Deskripsi." }],
  "alumni": [{ "name": "Nama Alumni", "job": "Pekerjaan", "message": "Pesan." }],
  "staff": [{ "name": "Nama Guru", "role": "Jabatan" }],
  "faq": [{ "question": "Pertanyaan umum?", "answer": "Jawabannya." }],
  "notes": ["Catatan tambahan."]
}
```

Panduan menyunting:

- **Tulis angka, tahun, dan singkatan jurusan dengan nama lengkap** agar mudah diucapkan Piper; LLM juga diminta menuliskan angka dengan kata.
- Data lokal hanya untuk topik SMK Nurul Jadid, program keahlian, fasilitas, pendaftaran, prestasi, Expo, Haul, dan Harlah ke-78. Sebelum deployment, ganti/periksa data contoh Expo/Haul/Harlah (tanggal, tema, lokasi, jadwal) di `knowledge.json` dengan informasi resmi terbaru.
- `knowledge_chunks()` memecah data menjadi potongan terstruktur (profil, acara, identitas, visi/misi, statistik, tiap program, kompetensi, karier, mitra, fasilitas, ekskul, prestasi, alumni, guru, FAQ).
- `retrieve_context()` memberi skor kemiripan kata + bonus niat (mis. `kepala sekolah` → profil kepala sekolah, `ekskul` → ekstrakurikuler, `karier` → prospek karier, `expo/kapan` → jadwal acara, `biaya/kontak` → FAQ), lalu menyisipkan potongan dalam batas `kb_max_chars`.
- Nama jurusan, singkatan, dan istilah acara otomatis dipakai sebagai `initial_prompt` faster-whisper agar istilah khas lebih mudah dikenali.
- Setelah menyunting `knowledge.json` atau `.config.json`, **restart server** (Ctrl+C lalu jalankan ulang). Tidak perlu menghapus model.

## Melatih Pengetahuan Umum Global (`global_knowledge/`)

Karena mesin booth tanpa GPU, "melatih" model di sini dilakukan dengan **pipeline retrieval/RAG** yang terpisah dari profil SMK — bukan fine-tuning bobot LLM. Dokumen pengetahuan umum dikumpulkan, dipecah menjadi potongan, diduplikasi, lalu diindeks ke `global_knowledge/global_knowledge.json`. Saat pengunjung bertanya topik umum yang relevan, potongan global disisipkan ke prompt sebagai blok **Pengetahuan umum global** yang terpisah dari **Informasi booth dan SMK**.

```bash
# 1. Tambahkan dokumen sumber ke folder khusus (jangan campur dengan data SMK)
cp dokumen_geografi.md global_knowledge/sources/
cp tanya_jawab_umum.jsonl global_knowledge/sources/

# 2. Bangun/ulang indeks global
.venv/bin/python scripts/train_global.py

# Opsi: file/folder tertentu, ukuran chunk, atau output lain
.venv/bin/python scripts/train_global.py global_knowledge/sources/geografi.md
.venv/bin/python scripts/train_global.py --source data_lain/ --chunk-size 500
.venv/bin/python scripts/train_global.py --output /tmp/global_uji.json

# 3. Restart server agar indeks global baru dimuat
.venv/bin/python server.py
```

Format yang didukung: `.txt`, `.md`/`.markdown`, `.json`, `.jsonl`, dan `.csv`. Field yang dikenali: `title`/`judul`/`topic`/`topik`/`question`/`pertanyaan`, `text`/`content`/`isi`/`description`/`deskripsi` atau pasangan `question`+`answer`, opsional `keywords`/`kata_kunci` dan `source`. Detail lengkap dan contoh ada di [`global_knowledge/README.md`](global_knowledge/README.md); contoh file ada di `global_knowledge/examples/` (tidak otomatis dimuat).

Perilaku pencarian:

- Jika `global_knowledge/sources/` kosong, skrip menghasilkan indeks kosong yang valid dan server tetap berjalan. Pertanyaan pengetahuan umum tidak diberi konteks SMK; jika tidak ada entri global yang cocok, jawaban bergantung pada pengetahuan bawaan model atau pernyataan jujur bahwa informasi belum tersedia.
- Untuk pertanyaan murni global (mis. "Apa ibu kota Prancis?"), server memakai prompt mode global (`global_system_prompt`) yang sama sekali tidak memuat profil lokal SMK; data global dan lokal tetap terpisah. Untuk pertanyaan lokal SMK, prompt mode lokal yang dipakai dan entri global hanya ikut bila relevan.
- `global_knowledge_enabled: false` menonaktifkan seluruh blok pengetahuan global tanpa menghapus berkas.
- Setelah menambah/mengubah sumber atau `global_knowledge.json`, restart server agar dimuat ulang.
- Judul beberapa entri global awal dipakai sebagai kosakata tambahan STT.

Untuk mencoba contoh tanpa mengubah indeks utama:

```bash
.venv/bin/python scripts/train_global.py --source global_knowledge/examples \
  --output /tmp/global_contoh.json
```

## Pembelajaran & Crawler Online (Opsional)

Di luar operasional booth offline, tersedia dua alat pengumpul pengetahuan yang membutuhkan internet dan menulis sumber ke `global_knowledge/sources/` (hasil crawler `web_crawl.jsonl` sudah di-gitignore):

```bash
# 1. Pelajar berkelanjutan: RSS/berita global + situs SMK & Nurul Jadid
.venv/bin/python scripts/continuous_learn.py --once

# 2. Crawler ilmiah/ensiklopedia (Wikipedia, OpenAlex, arXiv, dll.)
.venv/bin/python scripts/scientific_crawler.py --once
.venv/bin/python scripts/scientific_crawler.py --interval 3600
.venv/bin/python scripts/scientific_crawler.py --dashboard   # dashboard http://localhost:8001

# 3. Latih ulang indeks global lalu restart server
.venv/bin/python scripts/train_global.py
```

Konfigurasi sumber ada di `learning_sources.json` (learner) dan `crawler_sources.json` (crawler ilmiah). Untuk mengelola crawler ilmiah dan dashboard-nya sebagai daemon latar belakang (Run dengan/tanpa interval, sekali jalan, dashboard, restart, stop), gunakan `./menu.sh` → **Crawler & dashboard** atau perintah `./menu.sh crawler ...` seperti dijelaskan pada bagian [Menu CLI & Shortcut Kontrol](#menu-cli--shortcut-kontrol-run-restart-stop-crawler-dashboard). Saat booth beroperasi 100% offline, jangan jalankan kedua daemon ini. Contoh unit systemd learner tersedia di `scripts/jarvis-learner.service`.

## Kamera dan Kontrol Tangan

Saat HUD dimuat, browser meminta izin kamera dan menampilkan feed webcam secara penuh (dicerminkan) di belakang HUD. Kamera dapat dinyalakan/dimatikan lewat tombol **KAMERA ON/OFF** di kanan atas. Bila kamera ditolak atau tidak ada, HUD tetap berjalan dengan latar `#050811` seperti sebelumnya. Pelacak tangan (MediaPipe HandLandmarker) dimuat dari `static/vendor/` — tanpa internet.

| Aksi | Kontrol tangan | Mouse / sentuh / keyboard |
| --- | --- | --- |
| Bicara (push-to-talk) | Tahan kepalan tangan di depan kamera (2 frame konfirmasi), buka tangan untuk mengirim | Tahan **Spasi** atau tahan orb/area PTT, lepas untuk mengirim |
| Geser JARVIS | Cubit (jempol + telunjuk) di atas orb, lalu gerakkan tangan | Seret tombol `✥` di tepi orb, atau **Shift + seret** orb |
| Zoom JARVIS | Dua tangan direnggangkan/dirapatkan | Scroll roda mouse |
| Reset posisi/zoom JARVIS | — | Klik dua kali tombol `✥` |
| Pilih menu / tombol | Cubit saat kursor tangan berada di tombol (**Kamera**, dsb.) | Klik biasa |

- Kursor tangan (lingkaran cyan/oranye) dan kerangka tangan digambar di lapisan atas HUD; chip **TANGAN** menampilkan status (`TANGAN SIAP`, `KEPALKAN TANGAN · BICARA`, `GESER JARVIS`, `CUBIT`, `2 TANGAN · ZOOM JARVIS`).
- Kepalan tangan butuh dua frame berturut-turut untuk mulai/berhenti bicara, sehingga satu frame jitter atau kehilangan deteksi sesaat tidak memicu rekaman palsu atau memotong kalimat. Membuka tangan atau kehilangan tangan mengakhiri rekaman dan mengirim pertanyaan.
- Rekaman mikrofon berjalan di `AudioWorklet` (`static/mic-worklet.js`) pada audio thread; bila browser tidak mendukung, HUD otomatis memakai `ScriptProcessorNode`. Rekaman audio tetap utuh walau main thread sibuk menjalankan hand tracking.
- Mode kiosk (`start.bat --kiosk` / `bash scripts/start_kiosk.sh` / `run_jarvis.ps1 -Kiosk`) memakai `--use-fake-ui-for-media-stream` sehingga izin mikrofon dan kamera diterima otomatis. Di browser manual, izinkan kamera dan mikrofon saat diminta (atau klik **KAMERA ON/OFF** untuk mencoba lagi).
- Posisi dan zoom JARVIS disimpan di `localStorage` browser agar bertahan setelah restart.
- Untuk verifikasi otomatis/kiosk, `window.__jarvis` menyediakan diagnostik: `cameraActive`, `handTrackerReady`, `handTrackerPaused`, `handsDetected`, `handFistActive`, `handTalking`, `micMode`, `lastPttSeconds`, `orb`, serta `simulateHands(hands)` untuk menyuntikkan landmark tangan sintetis (tetap berfungsi meski kamera dimatikan, cocok untuk lingkungan tanpa webcam).

## Protokol WebSocket (`/ws`)

Klien HUD dan server bertukar pesan JSON dan frame biner PCM16 little-endian mono di `ws://localhost:8000/ws`.

**Klien → Server**

| Pesan | Arti |
| --- | --- |
| `{"type":"ptt_start"}` | Mulai merekam; server membalas state `LISTENING`. |
| *frame biner* | PCM16 mono 16 kHz (maks. `max_audio_seconds`). |
| `{"type":"ptt_stop"}` | Selesai bicara; server memproses giliran (`THINKING`). |
| `{"type":"ptt_cancel"}` | Batalkan rekaman sebelum diproses; kembali ke `IDLE`. |
| `{"type":"playback_done"}` | Konfirmasi browser selesai memutar audio; server kembali ke `IDLE`. |
| `{"type":"ping"}` | Cek koneksi; server membalas `pong`. |

**Server → Klien**

| Pesan | Arti |
| --- | --- |
| `config` | `booth_name`, `knowledge_name`, sample rate klien (16000), batas audio, caption idle. |
| `state` | `IDLE` / `LISTENING` / `THINKING` / `SPEAKING`. |
| `transcript` | Hasil STT pertanyaan pengunjung. |
| `assistant_delta` | Teks jawaban per kalimat. Bila `sync_audio: true`, klien menahan teks dan menampilkannya saat audio kalimat yang menyusul mulai diputar; tanpa flag (mis. TTS gagal) teks langsung ditampilkan. |
| `assistant_final` | Teks jawaban lengkap. |
| `audio_format` | `sample_rate` (22050), `channels: 1`, `encoding: pcm_s16le`. |
| *frame biner* | Potongan PCM16 jawaban TTS untuk diputar Web Audio. |
| `speaking_end` | Semua audio sudah dikirim; server menunggu `playback_done` (timeout ±durasi audio + 3 dtk). |
| `notice` / `error` | Pesan singkat untuk toast di HUD. |

**Respons HTTP**

- `GET /` — HUD layar penuh.
- `GET /api/health` — status STT/TTS/LLM, `knowledge`, `booth_name`, `global_knowledge_entries`, statistik `cache` (`faq_total`, `faq_cached`, `faq_hits`, `answer_cache_entries`, `answer_cache_hits`, `answer_cache_stores`), memori, dan `load_error`.

**Alur satu giliran**

```
IDLE → ptt_start → LISTENING → (audio biner) → ptt_stop → THINKING
     → STT
     → cocok FAQ & sudah dipra-sintesis? ──ya──→ replay PCM FAQ → SPEAKING
     → pertanyaan berulang ada di cache? ──ya──→ replay PCM cache → SPEAKING
     → tidak: prompt ringkas + retrieval lokal/global → stream token Ollama
       → pecah per kalimat → Piper (pipeline)
       → state SPEAKING + audio_format + assistant_delta + audio biner per kalimat
     → assistant_final → speaking_end → tunggu playback_done → IDLE
```

`assistant_delta` dan frame audio biner untuk satu kalimat dikirim berpasangan; klien menjadwalkan teks muncul pada waktu mulai audio kalimat itu di Web Audio.

**Jalur cepat FAQ dan cache jawaban**

- Saat startup, tugas latar belakang memanggil Piper untuk semua FAQ di `knowledge.json` (`cache.faq_cached` mencapai `cache.faq_total`, terlihat di `/api/health`). Jawaban FAQ yang cocok langsung memutar ulang PCM tanpa memanggil Ollama atau Piper lagi; bila pertanyaan FAQ datang sebelum pra-sintesis selesai, jawaban dirender sesuai permintaan lalu disimpan.
- Pencocokan FAQ menormalkan huruf kecil, tanda baca, sinonim ringan (`jurusan`→`program`, `ekskul`→`ekstrakurikuler`, `spp`→`biaya`, dll.), dan mengabaikan nama umum (`smk`, `nurul jadid`, `sekolah`). Pertanyaan yang tidak cukup cocok atau terlalu umum tetap ke jalur LLM.
- Jawaban LLM yang selesai penuh dengan semua audio kalimat tersimpan di cache LRU/TTL berdasarkan kunci pertanyaan yang dinormalisasi; pertanyaan berikutnya yang setara melewati Ollama dan Piper. Jawaban fallback, jawaban terpotong, atau jawaban yang TTS-nya gagal tidak di-cache.
- Keduanya hanya bekerja di memori proses (tidak menulis disk); restart server mengosongkan cache jawaban dan memicu pra-sintesis FAQ ulang. Setelah `knowledge.json` berubah dan dimuat ulang otomatis, cache FAQ dan jawaban di-refresh.

Bila tidak ada suara/energi cukup, STT kosong, atau durasi < 0,25 dtk, server memutar jawaban sopan bawaan tanpa memanggil LLM. Bila LLM gagal, tersedia pesan fallback. Giliran diproses berurutan (`turn_lock`) dan `ptt_start` saat sibuk dijawab dengan `notice`.

## Pengujian

```bash
# Unit test (tanpa memuat model AI): konfigurasi, retrieval lokal & global,
# prompt, cache FAQ/jawaban, pelatih indeks global, pembersih teks, protokol server
.venv/bin/python -m unittest discover -s tests -v

# Uji browser HUD (headless Chrome/Edge + paket websockets; otomatis dilewati
# bila browser atau websockets tidak tersedia): kamera on/off, pause tracker,
# pinch tombol kamera, simulateHands tanpa kamera, target zoom dua tangan
.venv/bin/python -m unittest tests.test_hud_browser -v

# Uji end-to-end nyata: Piper → WS → faster-whisper → Ollama → Piper
.venv/bin/python scripts/smoke_test.py --url ws://127.0.0.1:8000/ws
.venv/bin/python scripts/smoke_test.py --url ws://127.0.0.1:8000/ws \
  --question "Apa saja program keahlian di SMK Nurul Jadid?" \
  --question "Kapan Expo Pendidikan dan Bazar UMKM 2027 dilaksanakan?"
```

`smoke_test.py` mensintesis pertanyaan bahasa Indonesia dengan Piper, mengalirkannya sebagai PCM16 16 kHz ke `/ws`, lalu memverifikasi urutan state (`THINKING → SPEAKING → IDLE`), transkrip, jawaban, byte audio, dan mencetak latensi. Pastikan server dan Ollama sudah berjalan.

Pemeriksaan cepat kesehatan dan memori:

```bash
watch -n 5 'curl -s http://localhost:8000/api/health; echo'
```

## Kinerja Terukur

Pengukuran pada mesin pengembangan CPU bersama (AMD Ryzen 5 5600U, 6 inti/12 thread, tanpa GPU, model `gemma3:4b` + faster-whisper small int8 + Piper medium; ada proses lain yang berbagi CPU sehingga angka dapat bervariasi):

| Tahap | Terukur |
| --- | --- |
| Muat STT + Piper saat startup | ±1,8 dtk; warm-up Ollama 2–21 dtk tergantung model sudah termuat/beban mesin |
| Pra-sintesis 10 FAQ di latar belakang | ±22,8 dtk pada uji ini (server HTTP/WS sudah siap sebelum pra-sintesis selesai) |
| Memori server (RSS) | ±590 MB setelah muat; ±1,04 GB setelah pra-sintesis FAQ; ±1,20 GB setelah beberapa giliran uji (masih jauh di bawah batas 6,5 GB) |
| Memori Ollama `gemma3:4b` | ±2,9–3,8 GB |
| STT | ±2,7–3,0 dtk untuk klip 3,4 dtk pada beban normal; dapat melonjak saat CPU dipakai proses berat lain |
| FAQ pra-render (dari `ptt_stop` sampai audio pertama/final) | ±2,8–3,0 dtk (hanya STT; PCM sudah tersedia, `source=faq`) |
| Pertanyaan LLM berulang (cache jawaban) | ±3,0–3,1 dtk (hanya STT; `source=answer`) |
| Pertanyaan LLM baru (dari `ptt_stop`) | token pertama ±15,4 dtk, audio pertama ±25,7 dtk, final ±28,6 dtk (`source=llm`) |
| Siklus penuh termasuk simulasi pemutaran audio di `smoke_test.py` | FAQ ±19,5 dtk (audio 16,6 dtk); jawaban LLM baru ±48,6 dtk (audio 23,1 dtk) |

**Catatan jujur tentang target 2–4 detik:** kombinasi **Opsi A** (prompt sistem dipendekkan dari ±2,3 ribu menjadi ±0,8 ribu karakter, `history_length=1` dengan potongan 280 karakter, `max_response_tokens=60`, `kb_max_chars=420`, `global_kb_max_chars=250`, `stt_beam_size=1`, 6 thread STT) dan **Opsi C** (pra-render FAQ + cache jawaban) membuat **waktu respons pertanyaan FAQ dan pertanyaan berulang turun menjadi ±2,8–3,1 dtk dari `ptt_stop` sampai audio pertama/teks final**, sehingga target 2–4 dtk tercapai untuk jalur tersebut. Sisanya hampir seluruhnya waktu STT (±2,7–3,0 dtk) di mesin uji ini.

Untuk pertanyaan **baru** yang harus melewati LLM, target total 2–4 dtk **belum tercapai di CPU bersama ini**: prefill dan generasi `gemma3:4b` masih memakan belasan hingga puluhan detik. Di booth:

- Jalankan di CPU modern yang tidak dibagi proses berat lain, atau gunakan GPU (Ollama `num_gpu`); `gemma3:4b` jauh lebih cepat dengan akselerasi GPU.
- Sesuaikan `num_threads` dengan inti fisik CPU booth dan pastikan `keep_alive: -1` agar model tidak dimuat ulang.
- Pertahankan `kb_max_chars` 420, `global_kb_max_chars` 250, `history_length` 1, `max_response_tokens` 60, dan jawaban maksimal 2 kalimat pendek; jangan nonaktifkan cache FAQ/jawaban.
- Perkaya FAQ di `knowledge.json` untuk pertanyaan booth yang sering muncul agar lebih banyak pertanyaan masuk jalur pra-render.
- Ukur ulang dengan `scripts/smoke_test.py` di perangkat booth akhir dan catat hasilnya di SOP.

## Mode Kiosk dan Autostart

Cara termudah setelah menjalankan installer:

- **Linux:** klik ikon Desktop **J.A.R.V.I.S. Kiosk** atau jalankan `./start.sh --kiosk`; tambahkan `--autostart` saat `./install.sh` agar kiosk terbuka otomatis saat login.
- **Windows:** klik shortcut Desktop **JARVIS Kiosk** atau jalankan `start.bat --kiosk`; jalankan installer dengan `-AutoStart` agar kiosk terbuka otomatis saat login.

Skrip peluncur kiosk Linux juga dapat dipakai langsung:

```bash
bash scripts/start_kiosk.sh                    # default http://localhost:8000
bash scripts/start_kiosk.sh http://localhost:8080
```

Skrip memilih `chromium`, `chromium-browser`, atau `google-chrome`, lalu menjalankan mode `--kiosk`, autoplay audio, dan (default) `--use-fake-ui-for-media-stream` agar izin mikrofon tidak memunculkan dialog di booth tanpa keyboard. Set `JARVIS_KIOSK_MIC_AUTOCONFIRM=0` bila ingin dialog izin manual. Di Windows, peluncur kiosk memakai Microsoft Edge atau Google Chrome yang terpasang.

Untuk autostart tingkat sistem di Linux, contoh unit systemd tersedia di `scripts/jarvis.service` (server), `scripts/jarvis-kiosk.service` (browser), dan `scripts/jarvis-learner.service` (learner online). Sesuaikan `User`, `WorkingDirectory`, dan path di dalamnya dengan mesin booth, lalu:

```bash
sudo cp scripts/jarvis.service scripts/jarvis-kiosk.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now jarvis.service
sudo systemctl enable --now jarvis-kiosk.service
journalctl -u jarvis.service -f      # pantau log
```

Pastikan service Ollama aktif lebih dulu (`systemctl status ollama` atau `ollama serve`), dan user grafis memiliki akses ke `DISPLAY`/`XAUTHORITY` untuk unit kiosk.

## SOP Operasional Booth

### Persiapan pembukaan (H-10 menit)

1. Nyalakan komputer, pastikan tidak ada koneksi internet yang diperlukan; cek `ollama ps` menampilkan `gemma3:4b`.
2. Jalankan server: `.venv/bin/python server.py` (atau `systemctl start jarvis.service`).
3. Tunggu `curl -s http://localhost:8000/api/health` menunjukkan `stt_loaded`, `tts_loaded`, `llm_reachable` bernilai `true`; tunggu `llm_warmed_up: true`. Cek juga `knowledge: "SMK Nurul Jadid"`, jumlah `global_knowledge_entries` sesuai indeks terbaru, dan `cache.faq_cached` = `cache.faq_total` (pra-sintesis FAQ selesai).
4. Jalankan kiosk: `bash scripts/start_kiosk.sh`; pastikan HUD penuh menampilkan orb dan caption **"SISTEM SIAGA — TAHAN SPASI UNTUK BERTANYA"** serta status **TERHUBUNG LOKAL**.
5. Uji satu pertanyaan dengan menahan Spasi: pastikan status berubah `MENDENGARKAN → MENGANALISIS → MENJAWAB → SISTEM SIAGA`, suara keluar dari speaker, dan subtitle tampil.
6. Cek volume speaker, kebersihan mikrofon, dan tidak ada aplikasi berat lain yang berjalan.

### Selama operasional booth

- Pengunjung **menahan Spasi** (atau menahan orb sentuh / tombol USB yang dipetakan ke Spasi) sambil bertanya, lalu melepasnya.
- Selama `MENDENGARKAN` orb hijau berdenyut mengikuti suara; saat `MENGANALISIS` orb cyan berputar; saat `MENJAWAB` orb biru/oranye dan subtitle jawaban muncul di bawah.
- Suara bising saat `IDLE` diabaikan; mikrofon hanya merekam saat tombol ditahan.
- Jangan menekan Spasi saat status masih `MENJAWAB`; server akan menampilkan toast untuk menunggu.
- Pemantauan berkala tiap 2–4 jam: `curl -s http://localhost:8000/api/health` dan `free -m`. RSS server yang stabil setelah beberapa giliran (±1,0–1,2 GB setelah pra-sintesis FAQ) menandakan tidak ada kebocoran memori; buffer audio dibatasi 30 detik dan riwayat percakapan dipangkas ke `history_length`. Cek juga `cache.faq_cached` = `cache.faq_total` dan hitungan `faq_hits`/`answer_cache_hits`.

### Pemulihan cepat

- **Layar macet / ingin reset tampilan:** tekan **F5**. HUD memuat ulang cepat dan kembali ke `IDLE`; sesi WebSocket lama dibatalkan server, giliran berjalan dihentikan dengan aman.
- **Tidak ada suara jawaban:** pastikan koneksi lokal `TERHUBUNG LOKAL`, tekan dan tahan Spasi sekali (memicu *unlock* AudioContext), periksa volume sistem.
- **Mikrofon tidak dikenali:** izinkan mikrofon di browser, atau jalankan kiosk dengan skrip yang menyertakan flag izin otomatis; periksa perangkat input di pengaturan sistem.
- **Server tidak merespons:** restart `.venv/bin/python server.py` atau `sudo systemctl restart jarvis.service`, lalu F5 browser.
- **Ollama tidak menjawab:** cek `ollama ps` dan `journalctl -u ollama`; pastikan model ada (`ollama list`). Jika RAM penuh, tutup aplikasi lain lalu muat ulang model.
- **Pengetahuan global baru belum muncul:** pastikan sudah menjalankan `scripts/train_global.py` dan me-restart server; cek `global_knowledge_entries` di `/api/health`.

### Penutupan

1. Tekan Alt+F4 atau hentikan `jarvis-kiosk.service` / server.
2. Tidak ada data pengunjung yang dikirim keluar; tidak ada berkas audio yang disimpan ke disk (audio hanya berada di memori sesi).
3. Catat keluhan atau latensi luar biasa di buku operasional untuk ditindaklanjuti teknisi.

### Checklist UAT ringkas

- [ ] Halaman tampil offline penuh, latar `#050811`, aksen cyan, orb Canvas bereaksi audio.
- [ ] Status `IDLE` menampilkan caption "SISTEM SIAGA — TAHAN SPASI UNTUK BERTANYA".
- [ ] Menahan Spasi/touch orb mengubah status ke `LISTENING` (hijau) dan melepasnya memproses pertanyaan.
- [ ] `THINKING` menampilkan animasi analisis; `SPEAKING` menampilkan orb biru/oranye berdenyut + subtitle tersinkron dengan suara.
- [ ] Jawaban Bahasa Indonesia, maksimal 2 kalimat pendek, angka/singkatan dieja, menyebut informasi SMK/Expo/Haul/Harlah yang benar.
- [ ] Pertanyaan di luar data yang tersedia dijawab jujur belum ada di basis pengetahuan, tanpa mengarang.
- [ ] Pertanyaan pengetahuan umum yang tersedia di indeks global dijawab dari blok global dan tidak dicampur dengan profil SMK.
- [ ] Mikrofon tidak merekam saat idle; suara latar tidak memicu jawaban.
- [ ] F5 mengembalikan HUD ke `IDLE` dan sesi dapat langsung menerima pertanyaan baru.
- [ ] Memori stabil selama operasi panjang; `scripts/smoke_test.py` dan unit test lulus.

## Troubleshooting

| Gejala | Penyebab umum | Solusi |
| --- | --- | --- |
| `FileNotFoundError: faster-whisper model directory not found` | Model belum diunduh | Jalankan `.venv/bin/python scripts/setup_models.py` (Windows: `.venv\Scripts\python.exe scripts\setup_models.py`) atau ulangi `./install.sh` / `install.bat`. |
| `Piper voice model not found` | Berkas `.onnx` tidak ada | Jalankan `scripts/setup_models.py` seperti di atas; pastikan `voices/id_ID-news_tts-medium.onnx` ada. |
| `Ollama HTTP 404` / model tidak ditemukan | Nama model di config belum di-pull | `ollama pull gemma3:4b`, cocokkan `model_name`. |
| `llm_reachable: false` | Ollama belum berjalan | Linux: `ollama serve` atau `sudo systemctl start ollama`. Windows: buka aplikasi Ollama dari Start Menu. |
| `Address already in use` saat start | Port 8000 dipakai proses lain | Cek port dengan `ss -ltnp | grep 8000` (Linux); buat `.config.json` berisi `{"port": 8080}` lalu jalankan ulang `start.sh`/`start.bat`, atau jalankan `server.py --port 8080`. |
| Installer Windows/PowerShell diblokir | Kebijakan eksekusi skrip | Klik dua kali `install.bat`, atau jalankan `powershell -ExecutionPolicy Bypass -File .\install.ps1`. |
| Shortcut Desktop Linux tidak bisa diklik | Ikon belum ditandai tepercaya | Klik kanan ikon → **Allow Launching**, atau jalankan `./start.sh` dari terminal. |
| Browser tidak meminta/mengizinkan mikrofon | Origin bukan `localhost`/HTTPS atau izin ditolak | Akses lewat `http://localhost:8000`; reset izin situs; gunakan `scripts/start_kiosk.sh`. |
| Tidak ada suara padahal subtitle muncul | AudioContext terkunci sebelum interaksi / volume | Tahan Spasi sekali untuk membuka kunci audio; cek volume sistem dan speaker. |
| STT sering salah dengar | Noise latar, mikrofon jauh, atau istilah tidak dikenal | Dekatkan mikrofon, tambahkan nama jurusan/istilah ke `knowledge.json`, atau tambahkan judul topik global ke `global_knowledge/sources/` lalu latih ulang. |
| Jawaban terlalu panjang/lambat | Model atau `max_response_tokens` terlalu besar | Pertahankan 60 token; pastikan `kb_max_chars` 420 dan `global_kb_max_chars` 250, `history_length` 1; cek cache FAQ/jawaban di `/api/health`; untuk pertanyaan baru yang tetap lambat, coba GPU. |
| FAQ/pertanyaan berulang masih lambat | Pra-sintesis FAQ belum selesai, cache dinonaktifkan, atau pertanyaan tidak cocok | Tunggu `cache.faq_cached` = `cache.faq_total` di `/api/health`; pastikan `faq_cache_enabled`/`answer_cache_enabled` bernilai `true`; lihat hitungan `faq_hits`/`answer_cache_hits`. |
| Jawaban umum tidak memakai data global yang baru ditambahkan | Indeks global belum dilatih ulang, kosong, atau entri kurang relevan | Tambahkan dokumen ke `global_knowledge/sources/`, jalankan `scripts/train_global.py`, restart server, cek `global_knowledge_entries` di `/api/health`. |
| Jawaban global malah menyebut SMK | Sumber global tercampur atau `global_knowledge_enabled` dimatikan | Pastikan data SMK tetap di `knowledge.json` dan data umum di `global_knowledge/sources/`; aktifkan `global_knowledge_enabled`; restart server. `global_knowledge_enabled: false` menonaktifkan seluruh blok global tanpa menghapus berkas. |
| Server error saat start | RAM tidak cukup untuk model | Tutup aplikasi lain; pastikan RAM tersedia ≥ 6 GB; cek `load_error` di health. |
| HUD tidak kembali ke IDLE | Browser menutup/pause di tengah pemutaran | Server punya timeout `playback_done`; refresh F5 untuk memulai ulang. |

## Struktur Proyek

```
.
├── server.py                 # FastAPI + WebSocket + state machine giliran
├── engine.py                 # WhisperSTT, PiperTTS, OllamaLLM, ResponseCache, JarvisEngine
├── utils.py                  # Config, retrieval lokal/global, prompt, pencocok FAQ, pembersih teks
├── config.json               # Konfigurasi bawaan
├── knowledge.json            # Knowledge base lokal SMK Nurul Jadid & booth
├── global_knowledge/
│   ├── global_knowledge.json # Indeks pengetahuan umum global (5.833 entri, hasil latih)
│   ├── README.md             # Panduan format & cara melatih data global
│   ├── sources/              # Dokumen sumber global (.txt/.md/.json/.jsonl/.csv)
│   └── examples/             # Contoh format (tidak otomatis dimuat)
├── install.sh                # Installer otomatis Linux
├── install.bat / install.ps1 # Installer otomatis Windows (PowerShell)
├── start.sh / restart.sh / stop.sh / menu.sh   # Shortcut Linux: run, restart, stop, menu CLI
├── start.bat / restart.bat / stop.bat / menu.bat # Shortcut Windows
├── INSTALL.md                # Panduan instalasi ringkas Linux & Windows
├── learning_sources.json     # Sumber learner online (opsional)
├── crawler_sources.json      # Sumber crawler ilmiah (opsional)
├── requirements.txt
├── static/
│   ├── index.html            # HUD layar penuh + kamera, tombol kamera, area PTT
│   ├── style.css             # Tema #050811 / #00F0FF, state styling, chip tangan
│   ├── app.js                # Canvas orb, Web Audio, WebSocket, PTT, kamera, gestur tangan
│   ├── handtrack.js          # Pelacak tangan MediaPipe (modul ES, offline)
│   ├── mic-worklet.js        # Perekam mikrofon AudioWorklet (audio thread)
│   ├── vendor/               # MediaPipe Tasks Vision + wasm + hand_landmarker.task (lihat LICENSES.md)
│   └── favicon.svg
├── scripts/
│   ├── setup_models.py       # Unduh model STT, TTS, LLM (lintas platform)
│   ├── setup_models.sh       # Pembungkus Linux untuk setup_models.py
│   ├── run_jarvis.sh / .ps1  # Jalankan server + browser/kiosk
│   ├── restart_jarvis.sh / .ps1 # Restart server
│   ├── stop_jarvis.sh / .ps1 # Hentikan server latar belakang
│   ├── jarvis_cli.py         # Menu CLI server, crawler daemon, dan dashboard
│   ├── train_global.py       # Latih/bangun indeks pengetahuan umum global
│   ├── continuous_learn.py   # Learner online SMK + berita global
│   ├── scientific_crawler.py # Crawler ilmiah/ensiklopedia (opsional)
│   ├── crawler_dashboard.py  # Dashboard progres crawler
│   ├── smoke_test.py         # Uji end-to-end WebSocket dengan model nyata
│   ├── start_kiosk.sh        # Jalankan Chromium mode kiosk (Linux)
│   ├── jarvis.service        # Contoh unit systemd server
│   ├── jarvis-kiosk.service  # Contoh unit systemd kiosk
│   └── jarvis-learner.service # Contoh unit systemd learner online
├── tests/
│   ├── test_utils.py
│   ├── test_global.py
│   ├── test_cache.py
│   ├── test_learner.py
│   ├── test_jarvis_cli.py
│   └── test_server.py
├── models/                   # (gitignored) faster-whisper-small
├── voices/                   # (gitignored) Piper id_ID-news_tts-medium
├── databasesmknj.sql         # (gitignored, lokal) dump database berisi data sensitif
└── client.py                 # Arsip klien JACK lama (tidak dipakai)
```

## Keamanan dan Privasi

- Semua audio dan teks diproses di mesin lokal; tidak ada telemetri atau panggilan jaringan eksternal saat operasi offline.
- Frame kamera dan landmark tangan diproses sepenuhnya di dalam browser dan tidak dikirim ke server maupun disimpan ke disk; hanya landmark tangan sesaat yang dipakai untuk gestur.
- Audio pengunjung tidak ditulis ke disk; hanya disimpan sementara di memori sesi (maks. 30 dtk) dan dihapus setelah giliran selesai atau koneksi terputus.
- Server bawaan mengikat `0.0.0.0:8000` agar mudah diakses dari mesin booth; bila tidak diperlukan akses jaringan, atur `"host": "127.0.0.1"` di `.config.json` dan jangan buka port ke internet publik.
- Ollama berjalan di `127.0.0.1:11434` secara bawaan.
- Dump database lokal `databasesmknj.sql` (berisi tabel akun, sesi, dan data pribadi) tidak disertakan di repositori publik dan sudah masuk `.gitignore`; data yang dipakai asisten hanya ringkasan di `knowledge.json`.

## Lisensi

Mengikuti `LICENSE` repositori ini.

Aset pihak ketiga yang dibundel di `static/vendor/` tetap mengikuti lisensinya masing-masing — MediaPipe Tasks Vision dan model Hand Landmarker (Apache-2.0). Teks lisensi dan atribusinya ada di [`static/vendor/LICENSES.md`](static/vendor/LICENSES.md).
