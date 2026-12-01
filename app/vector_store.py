import json

import httpx


class VectorStore:
    def __init__(self, base_url: str, dimension: int = 768):
        self.base_url = base_url.rstrip("/")
        self.dimension = dimension

    def ensure_index(self, index_name: str) -> None:
        with httpx.Client() as client:
            existing = client.head(f"{self.base_url}/{index_name}", timeout=30.0)
            if existing.status_code == 200:
                return
            response = client.put(
                f"{self.base_url}/{index_name}",
                json={
                    "settings": {"index": {"knn": True}},
                    "mappings": {
                        "properties": {
                            "text": {"type": "text"},
                            "embedding": {
                                "type": "knn_vector",
                                "dimension": self.dimension,
                                "method": {
                                    "engine": "nmslib",
                                    "space_type": "cosinesimil",
                                    "name": "hnsw",
                                },
                            },
                            "metadata": {"type": "object"},
                        }
                    },
                },
                timeout=30.0,
            )
            response.raise_for_status()

    def index_document(
        self,
        index_name: str,
        doc_id: str,
        text: str,
        embedding: list[float],
        metadata: dict,
    ) -> None:
        with httpx.Client() as client:
            response = client.put(
                f"{self.base_url}/{index_name}/_doc/{doc_id}",
                params={"refresh": "true"},
                json={"text": text, "embedding": embedding, "metadata": metadata},
                timeout=30.0,
            )
            response.raise_for_status()

    def bulk_index(self, index_name: str, docs: list[dict]) -> None:
        """Menyimpan banyak dokumen sekaligus lewat _bulk API.

        Setiap item docs berisi kunci: doc_id, text, embedding, metadata.
        Jauh lebih cepat daripada index_document() satu per satu untuk ratusan chunk.
        """
        if not docs:
            return
        lines = []
        for d in docs:
            lines.append(json.dumps({"index": {"_index": index_name, "_id": d["doc_id"]}}))
            lines.append(json.dumps({"text": d["text"], "embedding": d["embedding"], "metadata": d["metadata"]}))
        body = "\n".join(lines) + "\n"
        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/_bulk",
                params={"refresh": "true"},
                content=body,
                headers={"Content-Type": "application/x-ndjson"},
                timeout=120.0,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("errors"):
                failed = [i for i in result.get("items", []) if i.get("index", {}).get("error")]
                raise RuntimeError(f"Bulk index gagal untuk {len(failed)} dokumen: {failed[0]['index']['error']}")

    def delete_by_source(self, index_name: str, source: str) -> int:
        """Menghapus semua chunk milik satu berkas (metadata.source). Mengembalikan jumlah yang terhapus."""
        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/{index_name}/_delete_by_query",
                params={"refresh": "true"},
                json={"query": {"term": {"metadata.source.keyword": source}}},
                timeout=120.0,
            )
            if response.status_code == 404:
                return 0
            response.raise_for_status()
            return response.json().get("deleted", 0)

    def list_sources(self, index_name: str) -> list[dict]:
        """Daftar berkas yang tersimpan di indeks beserta jumlah chunk-nya."""
        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/{index_name}/_search",
                json={
                    "size": 0,
                    "aggs": {"sources": {"terms": {"field": "metadata.source.keyword", "size": 1000}}},
                },
                timeout=30.0,
            )
            if response.status_code == 404:
                return []
            response.raise_for_status()
            buckets = response.json()["aggregations"]["sources"]["buckets"]
            return [{"source": b["key"], "chunks": b["doc_count"]} for b in buckets]

    def search(
        self, index_name: str, query_embedding: list[float], k: int = 3
    ) -> list[dict]:
        with httpx.Client() as client:
            response = client.post(
                f"{self.base_url}/{index_name}/_search",
                json={
                    "size": k,
                    "query": {"knn": {"embedding": {"vector": query_embedding, "k": k}}},
                },
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()["hits"]["hits"]
