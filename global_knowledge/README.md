# Pengetahuan Umum Global (Terpisah dari Profil SMK)

Folder ini adalah jalur **pelatihan/indexing pengetahuan umum** untuk J.A.R.V.I.S.
Isinya **tidak tercampur** dengan `../knowledge.json` (profil SMK Nurul Jadid dan
informasi Expo/Haul/Harlah). Server memuat keduanya secara terpisah, lalu
menyisipkan blok konteks yang berbeda ke prompt:

1. `Informasi booth dan SMK` → dari `knowledge.json`
2. `Pengetahuan umum global yang relevan` → dari `global_knowledge/global_knowledge.json`

Karena mesin booth tidak memiliki GPU, "melatih" di sini berarti **membangun indeks
retrieval (RAG)**: dokumen sumber dipecah menjadi potongan pendek, dinormalisasi,
diduplikasi, lalu dicari potongan yang paling relevan saat pengunjung bertanya.
Bobot model LLM tidak diubah.

## Cara Pakai Cepat

```bash
# 1. Tambahkan dokumen sumber ke folder sources/
#    Contoh: salin file .txt/.md/.json/.jsonl/.csv ke global_knowledge/sources/

# 2. Bangun/ulang indeks global
.venv/bin/python scripts/train_global.py

# 3. Restart server J.A.R.V.I.S. agar indeks global baru dimuat
#    .venv/bin/python server.py   (atau systemctl restart jarvis.service)
```

Perintah lain:

```bash
# Hanya folder/file tertentu
.venv/bin/python scripts/train_global.py global_knowledge/sources/geografi.md
.venv/bin/python scripts/train_global.py --source data_lain/ --chunk-size 500

# Tulis ke lokasi lain (mis. untuk uji coba)
.venv/bin/python scripts/train_global.py --output /tmp/global_uji.json
```

Jika folder `sources/` kosong, skrip tetap menghasilkan indeks valid dengan
`entries: []`. Untuk pertanyaan pengetahuan umum, server memakai prompt mode global
terpisah tanpa profil SMK; jika tidak ada entri global yang cocok, jawaban
bergantung pada pengetahuan bawaan model atau pernyataan jujur bahwa informasi
belum tersedia.

## Format Sumber yang Didukung

| Format | Perlakuan |
| --- | --- |
| `.txt` | Paragraf dipecah per kalimat/batas karakter. |
| `.md` / `.markdown` | Heading `#` dipakai sebagai `title`; isi per bagian dipecah menjadi chunk. |
| `.json` | Array objek, objek `{ "entries": [...] }`, atau satu objek. |
| `.jsonl` | Satu objek JSON per baris; baris kosong/rusak dilewati. |
| `.csv` | Header kolom menentukan field; delimiter koma standar. |

Field yang dikenali (bahasa Indonesia/Inggris):

- Judul: `title`, `judul`, `topic`, `topik`, `question`, `pertanyaan`
- Isi: `text`, `content`, `isi`, `description`, `deskripsi`, atau pasangan `question` + `answer` / `pertanyaan` + `jawaban`
- Kata kunci opsional: `keywords` / `kata_kunci` (string dipisah koma/titik koma atau array)
- Sumber opsional: `source`

Contoh JSON satu entri:

```json
{
  "title": "Ibu Kota Prancis",
  "text": "Ibu kota Prancis adalah Paris, kota yang dikenal dengan Menara Eiffel.",
  "keywords": ["prancis", "paris", "eropa"],
  "source": "geografi.md"
}
```

Contoh JSONL (satu objek per baris):

```json
{"question": "Apa makanan panda?", "answer": "Panda terutama memakan bambu."}
{"title": "Planet Mars", "text": "Mars adalah planet keempat dari Matahari.", "keywords": ["planet", "tata surya"]}
```

Contoh CSV:

```csv
title,text,keywords
Planet Mars,"Mars adalah planet keempat dari Matahari.",planet;tata surya
```

Contoh file siap pakai ada di `examples/` (tidak otomatis dimuat karena berada di
luar `sources/`).

## Aturan Isi

- Gunakan bahasa Indonesia yang ringkas dan faktual.
- Satu topik/paragraf sebaiknya satu ide agar potongan retrieval tetap fokus.
- Hindari mencampur informasi SMK Nurul Jadid di sini; data lokal tetap di
  `knowledge.json`.
- Tulis angka penting dalam bentuk yang mudah diucapkan model, atau biarkan LLM
  mengubahnya sesuai prompt sistem.
- Setiap dokumen akan dipecah maksimal `--chunk-size` karakter (default 600).
- Duplikat teks persis (setelah normalisasi huruf kecil/tanda baca) dibuang otomatis.

## Hasil Indeks

`global_knowledge.json` berisi metadata (`name`, `version`, `generated_at`,
`chunk_size`, `sources`) dan daftar `entries` dengan `id`, `title`, `text`,
`keywords`, dan `source`.

Konfigurasi terkait di `config.json`:

| Key | Default | Keterangan |
| --- | --- | --- |
| `global_knowledge_enabled` | `true` | Aktif/nonaktifkan blok pengetahuan global. |
| `global_knowledge_file` | `global_knowledge/global_knowledge.json` | Lokasi indeks hasil skrip. |
| `global_kb_max_chars` | `250` | Batas karakter konteks global yang disisipkan per pertanyaan. |

Setelah mengubah sumber atau memperbarui `global_knowledge.json`, **restart server**
agar data baru dimuat.
