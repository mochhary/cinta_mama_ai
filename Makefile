.PHONY: setup up down logs status index test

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

# Pantau log seluruh container
logs:
	docker compose logs -f

# Cek status kesehatan seluruh container
status:
	docker compose ps
	@echo "\n--- OpenSearch Cluster Health ---"
	@curl -s http://localhost:9200/_cluster/health?pretty || true
	@echo "\n--- OpenSearch Document Count ---"
	@curl -s http://localhost:9200/cinta-mama-chunks/_count?pretty || true
	@echo "\n--- Ollama Models ---"
	@curl -s http://localhost:11434/api/tags || true

# Jalankan proses indexing vektor ulang
index:
	docker compose exec api python -c "from app.ingest import ingest_documents; from app.vector_store import VectorStore; vs = VectorStore('http://opensearch:9200'); print('Total chunk ter-index:', ingest_documents('knowledge-base', vs, 'cinta-mama-chunks', 'http://ollama:11434'))"

# Uji coba pencarian semantik vektor
test:
	docker compose exec api python -c "from app.vector_store import VectorStore; from app.embeddings import embed_text; vs = VectorStore('http://opensearch:9200'); emb = embed_text('instalasi compiler c', base_url='http://ollama:11434'); [print(h['_id'], round(h['_score'], 4)) for h in vs.search('cinta-mama-chunks', emb, k=6)]"

