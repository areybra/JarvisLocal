# Panduan Instalasi & Shortcut J.A.R.V.I.S.

Panduan ringkas untuk memasang, menjalankan, dan menghentikan asisten suara lokal **J.A.R.V.I.S. SMK Nurul Jadid** di **Linux** maupun **Windows**.

Satu perintah instalasi akan menyiapkan:

- Virtual environment Python (`.venv`) dan dependensi dari `requirements.txt`
- Ollama (bila belum ada) dan layanan lokalnya
- Model STT faster-whisper, suara Piper, dan model LLM Ollama
- Shortcut Desktop untuk run, restart, stop, mode kiosk, dan menu CLI kontrol server/crawler/dashboard

Setelah instalasi selesai, seluruh operasional booth berjalan **offline**.

---

## 1. Kebutuhan Perangkat

| Komponen | Keterangan |
| --- | --- |
| Sistem operasi | Linux 64-bit (Ubuntu/Debian/Fedora/Arch dsb.) atau Windows 10/11 64-bit |
| Python | **3.11 atau lebih baru**, 64-bit (disarankan **3.12**) |
| Memori (RAM) | Minimal 8 GB, disarankan 12 GB |
| Ruang disk | Sekitar 5 GB kosong untuk model dan dependensi |
| Perangkat | Speaker dan mikrofon; webcam (opsional untuk latar kamera penuh dan kontrol tangan) |
| Internet | Hanya saat instalasi pertama (unduh dependensi, model, dan Ollama) |
| Windows | PowerShell (bawaan Windows) dan `winget` (disarankan agar pemasangan otomatis berjalan mulus) |

> Booth tidak membutuhkan koneksi internet setelah semua model selesai diunduh.

---

## 2. Instalasi Cepat (Satu Perintah)

### Linux

```bash
git clone https://github.com/areybra/JarvisLocal.git
cd JarvisLocal
chmod +x install.sh
./install.sh
```

Yang terjadi saat `./install.sh` dijalankan:

1. Memeriksa Python 3.11+; bila belum ada, installer mencoba memasang `uv` untuk menyediakan Python 3.12.
2. Membuat `.venv` dan memasang dependensi Python.
3. Memasang Ollama dari installer resmi (jika belum ada) lalu menjalankan layanannya.
4. Mengunduh model faster-whisper, suara Piper, dan model `gemma3:4b`.
5. Membuat ikon **J.A.R.V.I.S.**, **J.A.R.V.I.S. Kiosk**, **J.A.R.V.I.S. Restart**, **J.A.R.V.I.S. Stop**, dan **J.A.R.V.I.S. Menu** di Desktop serta menu aplikasi.

Opsi tambahan:

| Opsi | Fungsi |
| --- | --- |
| `./install.sh --autostart` | Menjalankan mode kiosk otomatis saat login ke desktop |
| `./install.sh --no-shortcuts` | Tidak membuat shortcut Desktop/menu aplikasi |
| `./install.sh --shortcuts-only` | Hanya membuat ulang shortcut (tanpa memeriksa/mengunduh model) |
| `./install.sh --skip-ollama-install` | Tidak memasang Ollama otomatis (pasang manual lebih dulu) |
| `./install.sh --help` | Menampilkan bantuan |

> Di beberapa distro, pemasangan Ollama meminta izin `sudo`. Jika pemasangan otomatis gagal (misalnya tidak ada `curl` atau tidak ada akses internet), installer akan menampilkan langkah manualnya.

### Windows 10/11 (64-bit)

**Cara paling mudah:** buka folder proyek lalu **klik dua kali `install.bat`**.

Atau lewat PowerShell:

```powershell
git clone https://github.com/areybra/JarvisLocal.git
cd JarvisLocal
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Jika PowerShell memblokir skrip, gunakan `install.bat` (sudah menjalankan PowerShell dengan `-ExecutionPolicy Bypass`).

Yang terjadi saat instalasi Windows:

1. Memeriksa Python 3.11+ 64-bit; bila belum ada, installer mencoba memasang Python 3.12 lewat `winget`.
2. Membuat `.venv` dan memasang dependensi Python.
3. Memasang Ollama lewat `winget` atau membuka installer resmi (jika belum ada).
4. Mengunduh model STT, suara Piper, dan model `gemma3:4b`.
5. Membuat shortcut **JARVIS**, **JARVIS Kiosk**, **JARVIS Restart**, **JARVIS Stop**, dan **JARVIS Menu** di Desktop dan Start Menu.

Opsi PowerShell:

| Opsi | Fungsi |
| --- | --- |
| `-AutoStart` | Menjalankan mode kiosk otomatis saat login Windows |
| `-NoShortcuts` | Tidak membuat shortcut Desktop/Start Menu |
| `-ShortcutsOnly` | Hanya membuat ulang shortcut (tanpa memeriksa/mengunduh model) |
| `-SkipOllamaInstall` | Hanya unduh model STT/TTS; Ollama dipasang manual |

> Jika `git` belum terpasang, unduh ZIP repositori dari GitHub, ekstrak, lalu jalankan `install.bat` di dalam folder tersebut. Jika `winget` tidak tersedia, installer akan menampilkan tautan unduhan resmi Python/Ollama.

---

## 3. Menjalankan, Mode Kiosk, dan Menghentikan

| Tindakan | Linux | Windows |
| --- | --- | --- |
| Jalankan normal (server + browser) | Klik ikon Desktop **J.A.R.V.I.S.** atau `./start.sh` | Klik shortcut Desktop **JARVIS** atau `start.bat` |
| Layar penuh / kiosk | Klik **J.A.R.V.I.S. Kiosk** atau `./start.sh --kiosk` | Klik **JARVIS Kiosk** atau `start.bat --kiosk` |
| Restart server | Klik **J.A.R.V.I.S. Restart** atau `./restart.sh` | Klik **JARVIS Restart** atau `restart.bat` |
| Hentikan server | Klik **J.A.R.V.I.S. Stop** atau `./stop.sh` | Klik **JARVIS Stop** atau `stop.bat` |
| Menu CLI kontrol | Klik **J.A.R.V.I.S. Menu** atau `./menu.sh` | Klik **JARVIS Menu** atau `menu.bat` |
| Log server | `.jarvis/server.log` | `.jarvis\server.err.log` |
| Cek kesehatan | `curl -s http://127.0.0.1:8000/api/health` | `Invoke-RestMethod http://127.0.0.1:8000/api/health` |
| Latih ulang/uji cepat | `.venv/bin/python scripts/train_global.py` | `.venv\Scripts\python.exe scripts\train_global.py` |

Setelah `start.sh` / `start.bat` dijalankan, tunggu beberapa detik sampai server siap lalu browser terbuka otomatis di `http://localhost:8000`. Status siap terlihat di `/api/health`:

- `stt_loaded: true`
- `tts_loaded: true`
- `llm_reachable: true`
- `llm_warmed_up: true` (model LLM sudah dimuat ke RAM)
- `global_knowledge_entries` menunjukkan jumlah pengetahuan umum global yang dimuat

Jika ingin membuka browser secara manual, kunjungi `http://localhost:8000` lalu izinkan akses mikrofon dan kamera. Kamera dipakai untuk latar layar penuh serta kontrol tangan JARVIS (termasuk kepalkan tangan untuk bicara); bila izin kamera ditolak, HUD tetap berjalan dengan latar gelap dan kontrol mouse/sentuh. Library kontrol tangan sudah tersimpan offline di `static/vendor/`.

---

## 4. Shortcut & Autostart

### Linux

Installer membuat:

- `~/Desktop/JARVIS.desktop` — jalankan server + browser biasa
- `~/Desktop/JARVIS Kiosk.desktop` — jalankan server + browser layar penuh
- `~/Desktop/JARVIS Restart.desktop` — restart server
- `~/Desktop/JARVIS Stop.desktop` — hentikan server
- `~/Desktop/JARVIS Menu.desktop` — buka menu CLI kontrol server, crawler, dan dashboard di terminal
- `~/.local/share/applications/jarvis.desktop`, `jarvis-kiosk.desktop`, `jarvis-restart.desktop`, `jarvis-stop.desktop`, dan `jarvis-menu.desktop` — muncul di menu aplikasi

Jika ikon Desktop belum bisa diklik, klik kanan ikon lalu pilih **Allow Launching** (GNOME), atau jalankan `./start.sh` dari terminal.

Dengan `./install.sh --autostart`, installer juga membuat `~/.config/autostart/jarvis-kiosk.desktop` agar mode kiosk terbuka otomatis saat login.

### Windows

Installer membuat:

- `Desktop\JARVIS.lnk` — jalankan server + browser biasa
- `Desktop\JARVIS Kiosk.lnk` — jalankan Edge/Chrome mode kiosk layar penuh
- `Desktop\JARVIS Restart.lnk` — restart server
- `Desktop\JARVIS Stop.lnk` — hentikan server
- `Desktop\JARVIS Menu.lnk` — buka menu CLI kontrol di Command Prompt
- `Start Menu\Programs\J.A.R.V.I.S.\JARVIS.lnk`, `JARVIS Kiosk.lnk`, `JARVIS Restart.lnk`, `JARVIS Stop.lnk`, `JARVIS Menu.lnk`

Dengan `powershell -ExecutionPolicy Bypass -File .\install.ps1 -AutoStart`, shortcut kiosk juga dibuat di folder Startup agar terbuka otomatis saat login.

Untuk membuat ulang shortcut tanpa menginstal ulang semua model, jalankan `./install.sh --shortcuts-only` (Linux) atau `powershell -ExecutionPolicy Bypass -File .\install.ps1 -ShortcutsOnly` (Windows), atau buat shortcut manual ke `start.bat` / `menu.bat`.

### Menu CLI Crawler & Dashboard

Selain lewat shortcut **JARVIS Menu**, menu dapat dibuka dari terminal dengan `./menu.sh` (Linux) atau `menu.bat` (Windows). Menu interaktif menyediakan kontrol server (Run, Run Kiosk, Restart, Stop, Status) dan submenu **Crawler & dashboard** untuk crawler ilmiah/ensiklopedia (`scripts/scientific_crawler.py`):

| Tindakan | Perintah langsung |
| --- | --- |
| Jalankan daemon crawler dengan interval | `./menu.sh crawler run --interval 3600` (menu menerima `30m`, `1h`, `1d`) |
| Jalankan daemon crawler tanpa `--interval` | `./menu.sh crawler run` — memakai `crawl_interval_hours` di `crawler_sources.json` (bawaan 24 jam) |
| Jalankan satu siklus lalu keluar | `./menu.sh crawler once` |
| Restart / stop daemon crawler | `./menu.sh crawler restart` / `./menu.sh crawler stop` |
| Status crawler | `./menu.sh crawler status` |
| Buka/start dashboard (`http://localhost:8001`) | `./menu.sh crawler dashboard` (tambahkan `--no-browser` agar tidak membuka browser) |
| Restart / stop dashboard | `./menu.sh crawler dashboard-restart` / `./menu.sh crawler dashboard-stop` |
| Status semua layanan | `./menu.sh status` |

Di Windows ganti `./menu.sh` dengan `menu.bat`. Crawler daemon dan dashboard berjalan di latar belakang setelah menu ditutup; hentikan dengan perintah Stop di atas. State dan log ada di folder `.jarvis/` (`crawler.json`, `crawler.log`, `dashboard.json`, `dashboard.log`) dan tidak ikut git. Stop server tetap dapat menghentikan server yang dijalankan manual tanpa `.jarvis/server.pid` karena mencari proses `server.py` di folder proyek.

---

## 5. Instalasi Manual (Fallback)

Gunakan langkah ini jika installer otomatis tidak bisa dipakai.

### Linux

```bash
# 1. Pastikan Python 3.11+ dan paket venv tersedia
python3 --version
python3 -m venv .venv

# 2. Pasang dependensi Python
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

# 3. Pasang dan jalankan Ollama (lihat https://ollama.com/download/linux)
ollama serve          # terminal terpisah, atau: sudo systemctl start ollama

# 4. Unduh model STT, TTS, dan LLM
.venv/bin/python scripts/setup_models.py

# 5. Jalankan server
.venv/bin/python server.py
```

Buka `http://localhost:8000` di browser.

### Windows (PowerShell)

```powershell
# 1. Buat virtual environment dengan Python 3.12 64-bit
py -3.12 -m venv .venv

# 2. Pasang dependensi
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Pasang Ollama dari https://ollama.com/download/windows, buka aplikasinya,
#    lalu pastikan layanan berjalan di http://127.0.0.1:11434

# 4. Unduh model
.venv\Scripts\python.exe scripts\setup_models.py

# 5. Jalankan server
.venv\Scripts\python.exe server.py
```

Buka `http://localhost:8000` di browser. Jangan menutup jendela PowerShell selama server dipakai.

---

## 6. Setelah Instalasi: Cek Offline & Melatih Pengetahuan

1. Pastikan semua model ada:
   - `models/faster-whisper-small/model.bin`
   - `voices/id_ID-news_tts-medium.onnx`
   - `ollama list` menampilkan `gemma3:4b`
2. Cabut koneksi internet.
3. Jalankan `./start.sh` (Linux) atau `start.bat` (Windows), lalu uji satu pertanyaan lewat tombol Spasi.
4. Lihat `/api/health` untuk memastikan `stt_loaded`, `tts_loaded`, `llm_reachable`, dan `llm_warmed_up` bernilai `true`.

Menambah pengetahuan umum global (tanpa internet):

```bash
# 1. Salin dokumen .txt/.md/.json/.jsonl/.csv ke global_knowledge/sources/
# 2. Bangun ulang indeks
.venv/bin/python scripts/train_global.py
# Windows: .venv\Scripts\python.exe scripts\train_global.py
# 3. Restart server (./restart.sh atau restart.bat)
```

Detail format dokumen dan crawler online opsional ada di [`README.md`](README.md) dan [`global_knowledge/README.md`](global_knowledge/README.md).

---

## 7. Troubleshooting Instalasi

| Gejala | Penyebab umum | Solusi |
| --- | --- | --- |
| `Python 3.11+ (64-bit) tidak ditemukan` | Python belum terpasang / versi terlalu lama / 32-bit | Linux: pasang Python 3.12 atau `uv`. Windows: pasang Python 3.12 64-bit dari python.org (centang *Add python.exe to PATH*) atau izinkan `winget`. |
| `running scripts is disabled on this system` (PowerShell) | Kebijakan eksekusi PowerShell | Gunakan `install.bat`, atau jalankan `powershell -ExecutionPolicy Bypass -File .\install.ps1`. |
| `Gagal membuat virtual environment` (Linux) | Paket venv belum ada | Debian/Ubuntu: `sudo apt install python3-venv` (atau `python3.12-venv`), lalu hapus folder `.venv` dan ulangi `./install.sh`. |
| Dependensi gagal dipasang | Koneksi internet terputus / proxy | Periksa internet, lalu jalankan ulang installer. Jika `.venv` rusak, hapus `.venv` dan ulangi. |
| Unduhan model terputus (`setup_models.py` gagal) | Internet tidak stabil | Jalankan ulang `.venv/bin/python scripts/setup_models.py` (Windows: `.venv\Scripts\python.exe scripts\setup_models.py`); berkas `.part` akan tertimpa otomatis. |
| Ollama tidak merespons / `llm_reachable: false` | Layanan Ollama belum berjalan | Linux: `ollama serve` atau `sudo systemctl start ollama`. Windows: buka aplikasi **Ollama** dari Start Menu (ikon di system tray), lalu cek `http://127.0.0.1:11434`. |
| Model Ollama belum ada | Pull gagal / terputus | `ollama pull gemma3:4b`, lalu cek `ollama list`. |
| Port 8000 sudah dipakai | Ada aplikasi lain di port 8000 | Buat `.config.json` berisi `{"port": 8080}`, lalu jalankan ulang lewat `./start.sh` / `start.bat`. |
| Browser tidak meminta mikrofon | Izin mikrofon ditolak / origin bukan localhost | Buka `http://localhost:8000` (bukan IP LAN). Windows: **Settings → Privacy & security → Microphone** lalu izinkan aplikasi desktop/browser. |
| Kamera tidak tampil / kontrol tangan nonaktif | Izin kamera ditolak, webcam dipakai aplikasi lain, atau origin bukan localhost | Izinkan kamera di browser (ikon kamera di address bar), tutup aplikasi lain yang memakai webcam, lalu klik tombol **KAMERA OFF** di kanan atas HUD. Tanpa kamera, JARVIS tetap bisa dikontrol dengan mouse/sentuh (seret `✥`, Shift+seret, scroll) dan PTT Spasi/area PTT. Pastikan `static/vendor/` ada agar pelacak tangan termuat. |
| STT sering salah mendengar / kalimat terpotong | Main thread berat (hand tracking, crawler, animasi) membuat `ScriptProcessorNode` mengulang/menghilangkan blok audio; gestur kepalan juga dapat terputus oleh satu frame jitter | Versi ini merekam lewat `AudioWorklet` (`static/mic-worklet.js`) dan memberi konfirmasi 2 frame pada gestur kepalan; pastikan file itu ikut tersaji (bukan cache lama), hentikan crawler berat saat booth beroperasi, lalu muat ulang HUD dengan Ctrl+F5. |
| Ikon Desktop Linux tidak mau diklik | Desktop belum menandai shortcut tepercaya | Klik kanan ikon → **Allow Launching**, atau jalankan `chmod +x ~/Desktop/JARVIS.desktop` lalu logout/login. |
| Windows menampilkan peringatan firewall | Server bind ke `0.0.0.0` | Izinkan akses untuk jaringan privat, atau ubah `"host": "127.0.0.1"` di `.config.json` agar hanya lokal. |
| Server lambat saat jawaban baru | CPU tanpa GPU dan model LLM besar | Pertahankan setelan default `config.json`, tunggu `llm_warmed_up: true`, atau gunakan perangkat dengan GPU. |
| Shortcut **JARVIS Menu** langsung tertutup | Venv belum ada atau Python error | Jalankan `./menu.sh` / `menu.bat` dari terminal atau periksa pesan error; jalankan ulang installer bila `.venv` rusak. |
| Dashboard `http://localhost:8001` tidak terbuka | Port 8001 dipakai aplikasi lain atau dashboard belum siap | Cek dengan `./menu.sh crawler status` dan log `.jarvis/dashboard.log`; hentikan aplikasi yang memakai port 8001 lalu restart dashboard. |

---

## 8. Uninstall

1. Hentikan server: `./stop.sh` (Linux) atau `stop.bat` (Windows).
2. Hapus shortcut Desktop/Start Menu yang dibuat installer (dan shortcut autostart bila dipilih).
3. Hapus folder proyek (termasuk `.venv`, `models/`, `voices/`, dan `.jarvis/`).
4. Ollama dan modelnya disimpan terpisah; hapus hanya jika tidak dipakai aplikasi lain.

---

## 9. Keamanan & Privasi

- Semua audio dan teks diproses lokal di komputer booth; tidak ada API cloud atau telemetri saat operasional offline.
- Audio pengunjung hanya berada di memori sesi dan tidak ditulis ke disk.
- Dump database lokal `databasesmknj.sql` **tidak disertakan** di repositori publik karena berisi data akun/sensitif; data lokal yang dipakai asisten sudah dirangkum di `knowledge.json`.
- Jangan membuka port `8000` atau `11434` ke internet publik. Gunakan `"host": "127.0.0.1"` di `.config.json` bila akses jaringan tidak diperlukan.
