.PHONY: help setup up down restart-api logs status docs index test

# Tampilkan daftar perintah
help:
	@echo "Perintah yang tersedia:"
	@echo "  make setup        Setup lengkap: nyalakan container, unduh model, isi indeks jika kosong"
	@echo "  make up           Nyalakan semua container"
	@echo "  make down         Matikan semua container"
	@echo "  make restart-api  Restart container api (jika perubahan kode tidak terbaca)"
	@echo "  make logs         Pantau log semua container"
	@echo "  make status       Status container, OpenSearch, jumlah chunk, dan model Ollama"
	@echo "  make docs         Daftar dokumen di indeks beserta jumlah chunk-nya"
	@echo "  make index        Ingest ulang SEMUA berkas di knowledge-base (lama, sekitar 1 jam)"
	@echo "  make test         Uji pencarian semantik ke indeks chunk"

# Default: jalankan script setup otomatis
setup:
	@chmod +x ./setup.sh
	@./setup.sh

# Nyalakan service Docker
up:
	docker compose up -d

# Matikan service Docker
down:
	docker compose down

# Restart API (uvicorn --reload kadang tidak menangkap perubahan berkas setelah Docker di-restart)
restart-api:
	docker compose restart api

# Pantau log seluruh container
logs:
	docker compose logs -f

# Cek status kesehatan seluruh container
status:
	docker compose ps
	@echo "\n--- OpenSearch Cluster Health ---"
	@curl -s http://localhost:9200/_cluster/health?pretty || true
	@echo "\n--- Jumlah Chunk (cinta-mama-chunks) ---"
	@curl -s http://localhost:9200/cinta-mama-chunks/_count?pretty || true
	@echo "\n--- Ollama Models ---"
	@curl -s http://localhost:11434/api/tags || true

# Daftar dokumen yang sudah tersimpan di indeks chunk
docs:
	@curl -s http://localhost:8000/documents | python3 -c "import sys, json; d = json.load(sys.stdin); print(f\"{d['total_documents']} dokumen, {d['total_chunks']} chunk di indeks {d['index']}\"); [print(f\"  {x['chunks']:>5}  {x['source']}\") for x in sorted(d['documents'], key=lambda x: x['source'])]"

# Jalankan proses indexing vektor ulang (semua berkas, idempotent)
index:
	docker compose exec api python -u -c "from app.ingest import ingest_documents; from app.vector_store import VectorStore; vs = VectorStore('http://opensearch:9200'); print('Total chunk ter-index:', ingest_documents('knowledge-base', vs, 'cinta-mama-chunks', 'http://ollama:11434'))"

# Uji coba pencarian semantik vektor
test:
	docker compose exec api python -c "from app.vector_store import VectorStore; from app.embeddings import embed_text; vs = VectorStore('http://opensearch:9200'); emb = embed_text('instalasi compiler c', base_url='http://ollama:11434'); [print(h['_id'], round(h['_score'], 4)) for h in vs.search('cinta-mama-chunks', emb, k=6)]"
