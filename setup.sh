#!/usr/bin/env bash
# ==============================================================================
# Script Setup & Inisialisasi Otomatis CintaMamaAI RAG Environment
# Menjalankan container, mengunduh model Ollama, dan mengisi indeks chunk OpenSearch
#
# Pemakaian:
#   ./setup.sh                 # setup lengkap (ingest otomatis jika indeks kosong)
#   SKIP_INDEX=1 ./setup.sh    # setup tanpa ingest (isi dokumen nanti lewat /upload atau make index)
# ==============================================================================
set -e

INDEX_NAME="cinta-mama-chunks"
MIN_DOCKER_RAM_GB=6
MAX_RETRY=90   # 90 x 2 detik = 3 menit (start pertama OpenSearch bisa lama)

echo "=========================================================="
echo "          CINTAMAMAAI - SETUP ENVIRONMENT OTOMATIS        "
echo "=========================================================="

# 1. Periksa apakah Docker daemon aktif
if ! docker info > /dev/null 2>&1; then
    echo "[ERROR] Docker tidak terdeteksi aktif."
    echo "        Silakan pastikan Docker Desktop sudah dibuka dan berjalan."
    exit 1
fi
echo "[OK] Docker daemon aktif."

# 2. Periksa alokasi RAM Docker (llama3.2:3b + OpenSearch butuh sekitar 5 GB)
DOCKER_RAM_BYTES=$(docker info --format '{{.MemTotal}}' 2>/dev/null || echo 0)
DOCKER_RAM_GB=$(( (DOCKER_RAM_BYTES + 536870912) / 1073741824 ))   # dibulatkan ke GB terdekat
if [ "$DOCKER_RAM_GB" -lt "$((MIN_DOCKER_RAM_GB - 1))" ]; then
    echo "[WARN] RAM Docker hanya sekitar ${DOCKER_RAM_GB} GB. Disarankan minimal ${MIN_DOCKER_RAM_GB} GB,"
    echo "       jika kurang, jawaban chatbot sangat lambat atau timeout."
    echo "       Atur di Docker Desktop > Settings > Resources > Memory, lalu klik Apply & restart."
else
    echo "[OK] RAM Docker sekitar ${DOCKER_RAM_GB} GB."
fi

# 3. Nyalakan seluruh container service lewat Docker Compose
echo "[INFO] Menjalankan seluruh service container (API, Ollama, OpenSearch, Dashboards)..."
docker compose up -d --build

# 4. Tunggu service Ollama siap
echo "[INFO] Menunggu service Ollama siap..."
COUNT=0
until curl -s http://localhost:11434/api/tags > /dev/null 2>&1; do
    sleep 2
    COUNT=$((COUNT + 1))
    if [ $COUNT -ge $MAX_RETRY ]; then
        echo "[ERROR] Timeout menunggu Ollama service. Cek: docker compose logs ollama"
        exit 1
    fi
done
echo "[OK] Service Ollama siap di http://localhost:11434."

# 5. Pull model LLaMA dan Nomic Embed jika belum ada
pull_model_if_missing() {
    MODEL_NAME=$1
    if ! docker compose exec -T ollama ollama list | grep -q "$MODEL_NAME"; then
        echo "[INFO] Mengunduh model $MODEL_NAME ke Ollama (bisa memakan waktu beberapa menit)..."
        docker compose exec -T ollama ollama pull "$MODEL_NAME"
        echo "[OK] Model $MODEL_NAME berhasil diunduh."
    else
        echo "[OK] Model $MODEL_NAME sudah tersedia di Ollama."
    fi
}

pull_model_if_missing "nomic-embed-text"
pull_model_if_missing "llama3.2:3b"

# 6. Tunggu service OpenSearch dan API siap
echo "[INFO] Menunggu service OpenSearch siap..."
COUNT=0
until curl -s http://localhost:9200/_cluster/health > /dev/null 2>&1; do
    sleep 2
    COUNT=$((COUNT + 1))
    if [ $COUNT -ge $MAX_RETRY ]; then
        echo "[ERROR] Timeout menunggu OpenSearch service. Cek: docker compose logs opensearch"
        exit 1
    fi
done
echo "[OK] Service OpenSearch siap di http://localhost:9200."

echo "[INFO] Menunggu API FastAPI siap..."
COUNT=0
until curl -s http://localhost:8000/health > /dev/null 2>&1; do
    sleep 2
    COUNT=$((COUNT + 1))
    if [ $COUNT -ge $MAX_RETRY ]; then
        echo "[ERROR] Timeout menunggu API. Cek: docker compose logs api"
        exit 1
    fi
done
echo "[OK] API siap di http://localhost:8000."

# 7. Isi indeks chunk jika masih kosong
DOC_COUNT=$(curl -s "http://localhost:9200/${INDEX_NAME}/_count" 2>/dev/null | grep -o '"count":[0-9]*' | cut -d: -f2 || echo "0")
if [ -n "$DOC_COUNT" ] && [ "$DOC_COUNT" -gt 0 ]; then
    echo "[OK] Indeks ${INDEX_NAME} sudah terisi (${DOC_COUNT} chunk)."
elif [ "${SKIP_INDEX:-0}" = "1" ]; then
    echo "[INFO] SKIP_INDEX=1: ingest dilewati. Indeks ${INDEX_NAME} masih kosong."
    echo "       Isi dokumen lewat http://localhost:8000/upload atau jalankan: make index"
else
    echo "[INFO] Indeks ${INDEX_NAME} masih kosong. Menjalankan ingest (chunk 500 karakter, overlap 50)."
    echo "[INFO] Proses ini memakan waktu lama (sekitar 1 jam di CPU untuk 30 berkas)."
    echo "       Kemajuan ditampilkan per berkas. Boleh dihentikan dengan Ctrl+C dan dilanjutkan"
    echo "       nanti dengan: make index (berkas yang sudah selesai diproses ulang tanpa duplikasi)."
    docker compose exec -T api python -u -c "
from app.ingest import ingest_documents
from app.vector_store import VectorStore
vs = VectorStore('http://opensearch:9200')
total = ingest_documents('knowledge-base', vs, '${INDEX_NAME}', 'http://ollama:11434')
print(f'Total chunk ter-index: {total}')
"
    echo "[OK] Dokumen berhasil diindeks ke OpenSearch."
fi

# 8. Informasi Layanan
echo "=========================================================="
echo "               SELURUH LAYANAN SIAP DIGUNAKAN             "
echo "=========================================================="
echo "Web UI & Chatbot      : http://localhost:8000"
echo "Knowledge Base/Upload : http://localhost:8000/upload"
echo "Dokumentasi API       : http://localhost:8000/docs"
echo "OpenSearch API        : http://localhost:9200"
echo "OpenSearch Dashboards : http://localhost:5601"
echo "Ollama API            : http://localhost:11434"
echo "=========================================================="
echo "[INFO] Pertanyaan pertama di chat paling lama karena model sedang dimuat."
echo "[INFO] Untuk mematikan layanan, jalankan: docker compose down"
echo "[INFO] Untuk melihat log container, jalankan: docker compose logs -f"
