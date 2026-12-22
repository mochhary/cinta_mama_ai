# CintaMamaAI - Asisten Dokumentasi & Setup Pemrograman Berbasis RAG

Sistem tanya-jawab pemrograman berbasis Retrieval-Augmented Generation (RAG) yang berjalan lokal dengan Docker: FastAPI, Ollama (`llama3.2:3b` untuk chat dan `nomic-embed-text` untuk embedding 768 dimensi), serta OpenSearch sebagai vector database (k-NN HNSW, cosine similarity).

## Fitur Utama

- **Chatbot RAG** di `http://localhost:8000`: mengutamakan SOP setup environment 15 bahasa pemrograman dan dokumentasi resmi; jika tidak ada dokumen relevan, tetap menjawab pertanyaan pemrograman menggunakan pengetahuan teknis umum.
- **Chunking**: setiap dokumen dipecah per 500 karakter dengan overlap 50 karakter, lalu tiap chunk di-embed dan disimpan sebagai satu entri di OpenSearch.
- **Halaman Knowledge Base** di `http://localhost:8000/upload`: upload dokumen baru (`.md`, `.txt`, `.pdf`) lewat browser. Berkas langsung dipecah menjadi chunk, di-embed, disimpan, dan bisa langsung ditanyakan di chat tanpa restart.

## Alur Sistem

```
Upload (/upload) atau make index
        |
        v
extract_text() -> chunk_text() 500/50 -> embed_batch() (Ollama nomic-embed-text) -> OpenSearch (cinta-mama-chunks)
                                                                                         |
Pertanyaan di chat -> embed_text() -> k-NN search top 6 chunk ---------------------------+
        |
        v
llama3.2:3b menjawab dengan konteks chunk yang ditemukan
```

---

## Prasyarat

| Kebutuhan | Keterangan |
| :--- | :--- |
| Docker Desktop | Sudah terpasang dan berjalan |
| **RAM Docker minimal 6 GB** | Atur di Docker Desktop > Settings > Resources > Memory, lalu klik **Apply & restart**. Dengan 4 GB, jawaban chatbot sangat lambat atau timeout. |
| Ruang disk sekitar 10 GB | Untuk image Docker, model Ollama (sekitar 2,3 GB), dan data OpenSearch |
| Terminal bash | macOS atau Linux. Di Windows gunakan Git Bash atau WSL. |

---

## Quickstart (Pertama Kali)

```bash
git clone https://github.com/mochhary/cinta_mama_ai.git
cd cinta_mama_ai
./setup.sh        # atau: make setup
```

`setup.sh` akan:
1. Memeriksa Docker aktif dan memperingatkan jika RAM Docker kurang dari 6 GB.
2. Membangun dan menyalakan container `api`, `ollama`, `opensearch`, `opensearch-dashboards`.
3. Menunggu semua service siap.
4. Mengunduh model `nomic-embed-text` dan `llama3.2:3b` jika belum ada.
5. Jika indeks `cinta-mama-chunks` masih kosong, menjalankan ingest semua dokumen di `knowledge-base/`.

**Catatan waktu ingest:** ingest pertama memproses 30 berkas (15 SOP dan 15 PDF dokumentasi, sekitar 7.000 chunk) dan memakan waktu **sekitar 1 jam** karena embedding berjalan di CPU. Kemajuan ditampilkan per berkas. Jika ingin langsung mencoba tanpa menunggu:

```bash
SKIP_INDEX=1 ./setup.sh
```

lalu isi dokumen sedikit demi sedikit lewat `http://localhost:8000/upload`, atau jalankan `make index` saat sempat.

---

## Sudah Pernah Setup? (Update Setelah `git pull`)

```bash
git pull
docker compose up -d --build
make docs          # cek isi indeks chunk
```

- Model Ollama dan data OpenSearch tersimpan di Docker volume, jadi tidak perlu diunduh ulang.
- Chatbot sekarang membaca indeks **`cinta-mama-chunks`**. Jika `make docs` menunjukkan 0 dokumen, jalankan `make index` atau upload dokumen lewat `/upload`.
- Indeks lama `cinta-mama-docs` (satu dokumen satu vektor) dan `knowledge_base` tidak dipakai lagi. Boleh dihapus lewat Dev Tools OpenSearch Dashboards:
  ```
  DELETE cinta-mama-docs
  DELETE knowledge_base
  ```

---

## Alamat Layanan

| Layanan | URL | Keterangan |
| :--- | :--- | :--- |
| **Web UI & Chatbot** | [http://localhost:8000](http://localhost:8000) | Antarmuka chat |
| **Knowledge Base** | [http://localhost:8000/upload](http://localhost:8000/upload) | Upload dokumen dan daftar dokumen |
| **Dokumentasi API** | [http://localhost:8000/docs](http://localhost:8000/docs) | Swagger UI, bisa mencoba endpoint langsung |
| **API Healthcheck** | [http://localhost:8000/health](http://localhost:8000/health) | Status layanan API |
| **OpenSearch** | [http://localhost:9200](http://localhost:9200) | REST API vector database |
| **OpenSearch Dashboards** | [http://localhost:5601](http://localhost:5601) | UI dan Dev Tools |
| **Ollama** | [http://localhost:11434](http://localhost:11434) | LLM dan embedding |

---

## Cara Pakai

### Bertanya di chat
Buka `http://localhost:8000` dan ketik pertanyaan. Pertanyaan pertama paling lama karena model `llama3.2:3b` sedang dimuat ke memori.

### Menambah dokumen
1. Klik **Knowledge Base** di sidebar, atau buka `http://localhost:8000/upload`.
2. Pilih atau tarik berkas `.md`, `.txt`, atau `.pdf` (maksimal 20 MB), lalu klik **Upload**.
3. Tunggu pesan *"... berhasil diunggah dan di-index (N chunk)"*. Berkas besar butuh beberapa menit (sekitar 2 chunk per detik).
4. Berkas tersimpan di `knowledge-base/uploads/` dan langsung bisa ditanyakan di chat.

Nama berkas yang sudah ada tidak dapat diunggah sebagai materi baru. Untuk mengubahnya, gunakan **Lihat / Ubah** pada berkas teks atau **Ganti berkas** pada dokumen yang sesuai; chunk indeks lama akan diperbarui.

### CRUD Knowledge Base
Di halaman **Knowledge Base**, materi teks `.md`/`.txt` dapat ditambahkan langsung, dibaca dan diedit, atau dihapus. Berkas `.md`, `.txt`, dan `.pdf` juga dapat diperbarui dengan berkas pengganti berformat sama. Penghapusan menghapus berkas serta chunk-nya dari OpenSearch.

### Memeriksa data di OpenSearch
Buka `http://localhost:5601/app/dev_tools#/console`, lalu jalankan:
```
GET cinta-mama-chunks/_count

GET cinta-mama-chunks/_mapping

GET cinta-mama-chunks/_search
{
  "size": 3,
  "_source": { "excludes": ["embedding"] },
  "query": { "term": { "metadata.source.keyword": "c_docs.pdf" } }
}
```

---

## Endpoint API

| Method | Endpoint | Fungsi |
| :--- | :--- | :--- |
| GET | `/` | Halaman chat |
| GET | `/upload` | Halaman Knowledge Base |
| POST | `/upload` | Upload satu berkas (`multipart/form-data`, field `file`), lalu ingest berkas itu saja |
| GET | `/documents` | Daftar dokumen di indeks chunk beserta jumlah chunk (JSON) |
| GET | `/documents/content?path=...` | Membaca materi `.md`/`.txt` |
| POST | `/documents/content` | Membuat materi teks baru (JSON: `filename`, `content`) |
| PUT | `/documents/content?path=...` | Memperbarui materi teks (JSON: `content`) |
| PUT | `/documents/file?path=...` | Mengganti berkas (multipart, field `file`) |
| DELETE | `/documents/content?path=...` | Menghapus berkas dan chunk dari indeks |
| POST | `/chat/stream` | Chat multi-turn dengan RAG, streaming |
| POST | `/generate`, `/generate/stream` | Generate satu prompt dengan RAG |
| GET | `/health` | Status layanan dan model aktif |

---

## Konfigurasi

Semua nilai diatur lewat environment variable service `api` di `docker-compose.yml`. Setelah mengubahnya, jalankan `docker compose up -d api`.

| Variabel | Default | Fungsi |
| :--- | :--- | :--- |
| `OPENSEARCH_INDEX` | `cinta-mama-chunks` | Indeks yang dipakai chatbot dan upload |
| `RAG_TOP_K` | `6` | Jumlah chunk yang diambil sebagai konteks jawaban |
| `CHUNK_SIZE` | `500` | Ukuran chunk (karakter) |
| `CHUNK_OVERLAP` | `50` | Overlap antar chunk (karakter) |
| `MAX_UPLOAD_MB` | `20` | Batas ukuran berkas upload |
| `INGEST_EXCLUDE` | `javascript_mdn_docs.pdf` | Berkas yang dilewati saat `make index` (dipisah koma). PDF MDN 1.888 halaman dilewati karena proses embedding-nya sangat lama. |
| `LANGFUSE_ENABLED` | `false` | Aktifkan tracing setelah API key project self-hosted tersedia |
| `LANGFUSE_CAPTURE_CONTENT` | `true` | Simpan prompt, riwayat chat, dan jawaban di trace; ubah ke `false` untuk metadata saja |
| `LANGFUSE_HOST` | `http://langfuse:3000` | Alamat service Langfuse v2 di jaringan Docker |
| `LANGFUSE_PROMPT_NAME` | `cintamama-system-prompt` | Nama prompt yang ditautkan pada trace |
| `LANGFUSE_PROMPT_VERSION` | `1` | Versi prompt yang ditautkan pada trace |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | — | Kredensial project Langfuse dari `.env` |

### Langfuse tracing

Tracing sekarang mengikuti materi Module 21: **Langfuse v2 self-hosted**, bukan Langfuse Cloud. Compose menjalankan `langfuse` dan Postgres khusus `langfuse-db`; secret database, NextAuth, dan SALT disimpan di `.env` yang diabaikan Git. Untuk setup baru, salin template lalu isi tiga secret kosong dengan nilai acak:

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Jalankan perintah Python tiga kali dan gunakan setiap hasil untuk satu secret. Tracing disetel nonaktif sampai API key project lokal dipasang, supaya key Cloud lama tidak dikirim ke service lokal.

Jalankan service Langfuse dan buka UI-nya:

```bash
docker compose up -d langfuse-db langfuse
```

Di `http://localhost:3000`, buat akun lokal, organization, dan project. Ambil public/secret key dari **Project Settings → API Keys**, lalu ganti `LANGFUSE_PUBLIC_KEY` dan `LANGFUSE_SECRET_KEY` di `.env`; setelah itu ubah `LANGFUSE_ENABLED=true`. Jangan commit `.env`.

Bangun ulang API agar menggunakan SDK v2 dan mengirim trace ke service lokal:

```bash
docker compose up -d --build api langfuse-db langfuse
```

Setiap request `/generate`, `/generate/stream`, dan `/chat/stream` menghasilkan satu trace dengan span `retrieval` serta generation Ollama. Trace menyimpan input/output, model, prompt, topik, tag, token usage, TTFT, dan score kemiripan retrieval. Stream ditutup dengan `flush()` dari dalam generator setelah token terakhir. Score retrieval bukan penilaian kualitas jawaban.

Ollama berjalan lokal, jadi biaya provider dicatat sebagai `$0` di metadata; biaya listrik/perangkat tidak dihitung. Isi chat dikirim ke Langfuse self-hosted. Untuk menyimpan metadata saja, tetapkan `LANGFUSE_CAPTURE_CONTENT=false`.

---

## Perintah Operasional

| Perintah | Fungsi |
| :--- | :--- |
| `make help` | Daftar semua perintah |
| `make setup` | Setup lengkap (sama dengan `./setup.sh`) |
| `make up` / `make down` | Nyalakan / matikan semua container |
| `make restart-api` | Restart container `api` |
| `make logs` | Pantau log semua container |
| `make status` | Status container, OpenSearch, jumlah chunk, dan model |
| `make docs` | Daftar dokumen di indeks dan jumlah chunk-nya |
| `make index` | Ingest ulang semua berkas di `knowledge-base/` (sekitar 1 jam, aman diulang tanpa duplikasi) |
| `make test` | Uji pencarian semantik "instalasi compiler c" |

---

## Struktur Folder Utama

```
app/
├── main.py            Endpoint FastAPI (chat, upload, documents, health)
├── ingest.py          extract_text(), chunk_text(), ingest_document(), ingest_documents()
├── embeddings.py      embed_text() dan embed_batch() ke Ollama /api/embed
├── vector_store.py    Kelas VectorStore (ensure_index, index_document, bulk_index, search, ...)
├── system_prompt.py   System prompt dan batasan domain chatbot
├── templates/
│   ├── index.html     Halaman chat
│   └── upload.html    Halaman Knowledge Base
└── static/
    ├── style.css      Semua gaya untuk semua halaman (tema bersama + per halaman)
    └── script.js      Semua script untuk semua halaman (dijalankan sesuai data-page)
knowledge-base/
├── programming/       15 SOP setup environment (.md)
├── docs/              16 PDF dokumentasi resmi
└── uploads/           Berkas hasil upload lewat web (tidak ikut ke Git)
data/                  Hasil scraping dokumentasi (CSV dan PDF)
scripts/               Skrip scraping dan konversi dokumen
setup.sh               Setup otomatis
Makefile               Perintah operasional
```

Saat membuat halaman baru, gunakan `/static/style.css` dan `/static/script.js` yang sama, beri `<body data-page="nama-halaman">`, lalu tambahkan bagian khususnya di kedua berkas tersebut.

---

## Troubleshooting

| Gejala | Penyebab dan solusi |
| :--- | :--- |
| Chat lama sekali atau muncul "Ollama terlalu lama merespons (timeout)" | RAM Docker kurang. Naikkan ke minimal 6 GB, klik **Apply & restart**, lalu `docker compose up -d`. Pertanyaan pertama memang paling lama. |
| Perubahan kode tidak terlihat setelah Docker di-restart | Auto-reload tidak menangkap perubahan berkas. Jalankan `make restart-api`. |
| Container tidak menyala setelah Docker Desktop di-restart | Jalankan `docker compose up -d`. |
| Chat menjawab tanpa memakai dokumen | Indeks chunk kosong. Cek `make docs`, lalu `make index` atau upload lewat `/upload`. |
| Upload ditolak "Berkas bukan PDF yang valid" | Berkas berekstensi `.pdf` tetapi isinya bukan PDF. |
| Upload: "Tidak ada teks yang bisa dibaca" | PDF hasil scan (gambar) tanpa teks. Gunakan PDF yang teksnya bisa diseleksi. |
| Error `model not found` | `docker compose exec ollama ollama pull nomic-embed-text` dan `docker compose exec ollama ollama pull llama3.2:3b` |
| OpenSearch mati (exit 137) | RAM Docker kurang. Naikkan alokasi RAM Docker. |
