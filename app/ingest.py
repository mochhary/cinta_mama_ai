from pathlib import Path
import glob
import json
import os
import re
import time
from typing import Any, Dict, List
from pypdf import PdfReader
from app.embeddings import embed_batch
from app.vector_store import VectorStore
from app.tokens import count_tokens

# Resolusi path knowledge-base (mendukung eksekusi lokal dan dalam container Docker)
DEFAULT_KB_PATH = os.environ.get("KNOWLEDGE_BASE_PATH", "knowledge-base")

LANG_MAP = {
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "golang": "Go",
    "go": "Go",
    "csharp": "C#",
    "cpp": "C++",
    "c": "C",
    "python": "Python",
    "java": "Java",
    "kotlin": "Kotlin",
    "php": "PHP",
    "ruby": "Ruby",
    "rust": "Rust",
    "sql": "SQL",
    "swift": "Swift",
    "dart": "Dart",
}


def extract_text(file_path: str) -> str:
    """Mengekstrak teks mentah secara lengkap dari file PDF atau Markdown."""
    if file_path.endswith(".pdf"):
        reader = PdfReader(file_path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.environ.get("CHUNK_OVERLAP", "50"))
EMBED_BATCH_SIZE = 32
SUPPORTED_EXTENSIONS = (".md", ".txt", ".pdf")
# Berkas yang dilewati saat ingest massal (dipisah koma). Default: PDF MDN 1.888 halaman.
INGEST_EXCLUDE = {
    name.strip()
    for name in os.environ.get("INGEST_EXCLUDE", "javascript_mdn_docs.pdf").split(",")
    if name.strip()
}


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """Memotong teks menjadi potongan chunk_size karakter dengan overlap karakter."""
    if overlap >= chunk_size:
        raise ValueError("overlap harus lebih kecil dari chunk_size")
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def ingest_document(
    file_path: str,
    vector_store: VectorStore,
    index_name: str,
    ollama_base_url: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> int:
    """Memecah satu berkas menjadi chunk, meng-embed tiap chunk, lalu menyimpannya.

    Mengembalikan jumlah chunk yang tersimpan. Chunk lama dari berkas yang sama
    dihapus dulu, supaya ingest ulang tidak meninggalkan chunk usang.
    """
    vector_store.ensure_index(index_name)

    filename = os.path.basename(file_path)
    content = extract_text(file_path)
    chunks = [c for c in chunk_text(content, chunk_size=chunk_size, overlap=overlap) if c.strip()]
    if not chunks:
        return 0

    vector_store.delete_by_source(index_name, filename)

    total = len(chunks)
    for batch_start in range(0, total, EMBED_BATCH_SIZE):
        batch = chunks[batch_start:batch_start + EMBED_BATCH_SIZE]
        embeddings = embed_batch(batch, base_url=ollama_base_url)
        docs = []
        for offset, (chunk, embedding) in enumerate(zip(batch, embeddings)):
            i = batch_start + offset
            docs.append({
                "doc_id": f"{filename}-{i}",
                "text": chunk,
                "embedding": embedding,
                "metadata": {"source": filename, "chunk_index": i, "total_chunks": total},
            })
        vector_store.bulk_index(index_name, docs)

    return total


def find_ingest_files(knowledge_base_path: str) -> list[str]:
    """Mencari semua berkas .md, .txt, dan .pdf di dalam knowledge-base (termasuk subfolder)."""
    files = []
    for root, _dirs, names in os.walk(knowledge_base_path):
        for name in names:
            if name.lower().endswith(SUPPORTED_EXTENSIONS) and name not in INGEST_EXCLUDE:
                files.append(os.path.join(root, name))
    return sorted(files)


def ingest_documents(
    knowledge_base_path: str,
    vector_store: VectorStore,
    index_name: str,
    ollama_base_url: str,
) -> int:
    """Meng-ingest semua berkas di knowledge-base per chunk. Mengembalikan total chunk."""
    total_chunks = 0
    files = find_ingest_files(knowledge_base_path)
    for n, file_path in enumerate(files, start=1):
        if not os.path.isfile(file_path):  # berkas terhapus saat proses berjalan
            continue
        start = time.time()
        count = ingest_document(file_path, vector_store, index_name, ollama_base_url)
        total_chunks += count
        # Tampilkan kemajuan supaya proses panjang tidak terlihat macet
        print(
            f"[{n}/{len(files)}] {os.path.basename(file_path)}: {count} chunk "
            f"({time.time() - start:.0f} detik, total {total_chunks})",
            flush=True,
        )
    return total_chunks


def parse_sop(file_path: str) -> Dict[str, Any]:
    """Mengekstrak berkas SOP markdown menjadi entitas dokumen utuh berstruktur."""
    filename = os.path.basename(file_path)
    slug = filename.replace("sop-setup-environment-", "").replace(".md", "").lower()
    language = LANG_MAP.get(slug, slug.title())

    content = extract_text(file_path)
    doc_title_m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    doc_title = doc_title_m.group(1).strip() if doc_title_m else f"SOP Setup {language}"

    return {
        "id": f"sop_{slug}",
        "doc_id": filename,
        "doc_type": "sop",
        "language": language,
        "category": "SOP Setup & Environment",
        "title": doc_title,
        "source": file_path,
        "source_url": None,
        "content": content,
        "char_count": len(content),
        "token_count": count_tokens(content),
    }


def parse_pdf(file_path: str) -> Dict[str, Any]:
    """Mengekstrak berkas PDF dokumentasi resmi menjadi entitas dokumen utuh."""
    filename = os.path.basename(file_path)
    slug = filename.replace("_docs.pdf", "").lower()
    if "mdn" in slug:
        language = "JavaScript"
        title = "Dokumentasi Resmi JavaScript (MDN Web Docs)"
    else:
        language = LANG_MAP.get(slug, slug.title())
        title = f"Dokumentasi Resmi Bahasa Pemrograman {language}"

    content = extract_text(file_path)

    return {
        "id": f"doc_{slug}",
        "doc_id": filename,
        "doc_type": "documentation",
        "language": language,
        "category": "Dokumentasi Resmi",
        "title": title,
        "source": file_path,
        "source_url": None,
        "content": content,
        "char_count": len(content),
        "token_count": count_tokens(content),
    }


def ingest_all(
    kb_dir: str = DEFAULT_KB_PATH,
    data_dir: str = "data",
    output_file: str = None,
    summary_file: str = None,
) -> Dict[str, Any]:
    """
    Menjalankan proses ingesti dokumen utuh dan SOP ke dalam format data terstandarisasi.
    Hasil penyimpanan diarahkan ke direktori knowledge-base.
    """
    if output_file is None:
        output_file = os.path.join(kb_dir, "ingested_documents.json")
    if summary_file is None:
        summary_file = os.path.join(kb_dir, "ingested_summary.json")

    start_time = time.time()
    documents: List[Dict[str, Any]] = []

    # Ingest SOP (dari knowledge-base atau knowledge-base/programming)
    sop_files = sorted(glob.glob(os.path.join(kb_dir, "sop-*.md")))
    if not sop_files:
        sop_files = sorted(glob.glob(os.path.join(kb_dir, "programming", "sop-*.md")))
    for path in sop_files:
        documents.append(parse_sop(path))

    # Ingest PDF (prioritas di knowledge-base/docs, fallback ke data/)
    pdf_files = sorted(glob.glob(os.path.join(kb_dir, "docs", "*_docs.pdf")))
    if not pdf_files:
        pdf_files = sorted(glob.glob(os.path.join(kb_dir, "*_docs.pdf")))
    if not pdf_files and os.path.exists(data_dir):
        pdf_files = sorted(glob.glob(os.path.join(data_dir, "*_docs.pdf")))

    for path in pdf_files:
        documents.append(parse_pdf(path))

    duration = round(time.time() - start_time, 2)
    sop_count = sum(1 for d in documents if d["doc_type"] == "sop")
    doc_count = sum(1 for d in documents if d["doc_type"] == "documentation")
    total_chars = sum(d["char_count"] for d in documents)
    total_tokens = sum(d["token_count"] for d in documents)

    # Breakdown per bahasa
    lang_summary: Dict[str, Dict[str, int]] = {}
    for d in documents:
        lang = d["language"]
        if lang not in lang_summary:
            lang_summary[lang] = {"sop": 0, "docs": 0, "total": 0, "chars": 0, "tokens": 0}
        if d["doc_type"] == "sop":
            lang_summary[lang]["sop"] += 1
        else:
            lang_summary[lang]["docs"] += 1
        lang_summary[lang]["total"] += 1
        lang_summary[lang]["chars"] += d["char_count"]
        lang_summary[lang]["tokens"] += d["token_count"]

    summary = {
        "status": "success",
        "ingestion_mode": "document_level_ingestion",
        "storage_folder": os.path.abspath(kb_dir),
        "total_files": len(sop_files) + len(pdf_files),
        "total_documents": len(documents),
        "sop_documents": sop_count,
        "doc_documents": doc_count,
        "total_characters": total_chars,
        "total_tokens": total_tokens,
        "duration_seconds": duration,
        "languages": lang_summary,
    }

    # Simpan hasil utama ke folder knowledge-base
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(documents, f, ensure_ascii=False, indent=2)

    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    return summary


def main():
    print("[INFO] Memulai proses ingesti dokumen utuh...")
    summary = ingest_all()

    print("[INFO] Ingesti selesai dalam {} detik.".format(summary["duration_seconds"]))
    print(f"Folder Tujuan  : {summary['storage_folder']}")
    print(f"Total Berkas   : {summary['total_files']} (15 SOP + 16 PDF)")
    print(f"Total Dokumen  : {summary['total_documents']} (SOP: {summary['sop_documents']}, Docs: {summary['doc_documents']})")
    print(f"Total Karakter : {summary['total_characters']} karakter")
    print(f"Total Token    : {summary['total_tokens']} token")
    print("-" * 55)
    print(f"{'Bahasa':<12} | {'SOP':<5} | {'Docs':<5} | {'Total':<5} | {'Karakter':<10}")
    print("-" * 55)
    for lang, st in sorted(summary["languages"].items()):
        print(f"{lang:<12} | {st['sop']:<5} | {st['docs']:<5} | {st['total']:<5} | {st['chars']:<10}")
    print("-" * 55)
    print(f"[OK] Berkas hasil ingest tersimpan di: {os.path.join(DEFAULT_KB_PATH, 'ingested_documents.json')}")


if __name__ == "__main__":
    main()
