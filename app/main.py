import json
import logging
import os
import re
import time
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx
from langfuse import get_client, propagate_attributes
from pydantic import BaseModel

from app.system_prompt import build_system_prompt

# Temperature rendah agar jawaban konsisten dan patuh aturan (materi Prompt Engineering: 0.3)
LLM_OPTIONS = {"temperature": float(os.getenv("LLM_TEMPERATURE", "0.3"))}

app = FastAPI(
    title="CintaMamaAI API",
    description="Backend service & RAG Web UI untuk asisten dokumentasi bahasa pemrograman populer up-to-date bertenaga Ollama & FastAPI",
    version="1.0.0",
)

from app.embeddings import embed_text
from app.ingest import find_ingest_files, ingest_document
from app.vector_store import VectorStore

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = BASE_DIR / "templates" / "index.html"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

logger = logging.getLogger(__name__)
LANGFUSE_ENABLED = os.getenv("LANGFUSE_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off")
LANGFUSE_CAPTURE_CONTENT = os.getenv("LANGFUSE_CAPTURE_CONTENT", "true").strip().lower() in ("true", "1", "yes", "on")
LANGFUSE_CONFIGURED = bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))
LANGFUSE_PROMPT_NAME = os.getenv("LANGFUSE_PROMPT_NAME", "cintamama-system-prompt")
LANGFUSE_PROMPT_VERSION = os.getenv("LANGFUSE_PROMPT_VERSION", "1")
langfuse_client = get_client() if LANGFUSE_ENABLED and LANGFUSE_CONFIGURED else None

if not LANGFUSE_ENABLED:
    logger.info("Langfuse tracing dinonaktifkan melalui LANGFUSE_ENABLED.")
elif not LANGFUSE_CONFIGURED:
    logger.warning("Langfuse tracing dinonaktifkan: LANGFUSE_PUBLIC_KEY atau LANGFUSE_SECRET_KEY belum diatur.")
else:
    logger.info("Langfuse tracing aktif; isi prompt/response: %s", LANGFUSE_CAPTURE_CONTENT)


def start_observation(name: str, as_type: str = "span", **attributes):
    if langfuse_client is None:
        return nullcontext()
    return langfuse_client.start_as_current_observation(as_type=as_type, name=name, **attributes)


def captured_input(value: object) -> dict:
    return {"input": value} if LANGFUSE_CAPTURE_CONTENT else {}


def captured_output(value: object) -> dict:
    return {"output": value} if LANGFUSE_CAPTURE_CONTENT else {}


def update_observation(observation, **attributes) -> None:
    if observation is not None:
        observation.update(**attributes)


def trace_topics(hits: list[dict], query: str) -> list[str]:
    normalized_query = query.lower()
    query_topics = {
        language
        for language in (
            "javascript", "typescript", "golang", "python", "java", "kotlin", "php",
            "ruby", "rust", "sql", "swift", "dart", "csharp", "cpp", "c",
        )
        if re.search(rf"\b{re.escape(language)}\b", normalized_query)
    }
    if query_topics:
        return sorted(query_topics)

    topics = set()
    for hit in hits:
        source = os.path.basename(hit.get("_source", {}).get("metadata", {}).get("source", "")).lower()
        match = re.match(r"sop-setup-environment-(.+)\.md$", source)
        if match:
            topics.add(match.group(1))
        elif source.endswith("_docs.pdf"):
            topics.add(source.removesuffix("_docs.pdf"))

    return sorted(topics or {"programming"})


def ollama_usage_details(stats: dict) -> dict:
    prompt_tokens = stats.get("prompt_eval_count")
    completion_tokens = stats.get("eval_count")
    if not isinstance(prompt_tokens, int) or not isinstance(completion_tokens, int):
        return {}
    return {
        "input": prompt_tokens,
        "output": completion_tokens,
        "total": prompt_tokens + completion_tokens,
    }


def score_retrieval(hits: list[dict]) -> None:
    if langfuse_client is None or not hits:
        return
    score = hits[0].get("_score")
    if isinstance(score, (int, float)):
        langfuse_client.score_current_trace(
            name="retrieval_similarity",
            value=float(score),
            data_type="NUMERIC",
            comment="Skor kemiripan hasil OpenSearch teratas; bukan penilaian kualitas jawaban.",
        )


OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")

OPENSEARCH_BASE_URL = os.getenv("OPENSEARCH_BASE_URL", "http://opensearch:9200")
OPENSEARCH_INDEX = os.getenv("OPENSEARCH_INDEX", "cinta-mama-chunks")
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "6"))



vector_store = VectorStore(base_url=OPENSEARCH_BASE_URL)

KNOWLEDGE_BASE_PATH = os.environ.get("KNOWLEDGE_BASE_PATH", "/app/knowledge-base")
UPLOAD_DIR = Path(KNOWLEDGE_BASE_PATH) / "uploads"
UPLOAD_EXTENSIONS = (".pdf", ".md", ".txt")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))


def list_knowledge_base_documents() -> list[str]:
    """Daftar dokumen di knowledge-base (termasuk subfolder), sama dengan yang di-ingest."""
    if not os.path.isdir(KNOWLEDGE_BASE_PATH):
        return []
    return [os.path.relpath(p, KNOWLEDGE_BASE_PATH) for p in find_ingest_files(KNOWLEDGE_BASE_PATH)]


def resolve_knowledge_base_document(relative_path: str) -> Path:
    if not relative_path or "\\" in relative_path or ".." in Path(relative_path).parts:
        raise HTTPException(status_code=400, detail="Path dokumen tidak valid.")

    root = Path(KNOWLEDGE_BASE_PATH).resolve()
    candidate = root / relative_path
    if candidate.is_symlink():
        raise HTTPException(status_code=400, detail="Symlink tidak dapat dikelola dari Knowledge Base.")

    path = candidate.resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Path dokumen berada di luar Knowledge Base.")
    if path.suffix.lower() not in UPLOAD_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Format dokumen tidak didukung.")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    return path


def ensure_unique_document_source(path: Path) -> None:
    matching_paths = [
        item for item in list_knowledge_base_documents()
        if Path(item).name.casefold() == path.name.casefold()
    ]
    if len(matching_paths) > 1:
        raise HTTPException(
            status_code=409,
            detail=f"Nama berkas '{path.name}' dipakai oleh beberapa dokumen; operasi dibatalkan agar indeks tetap konsisten.",
        )


def atomic_write(path: Path, data: bytes) -> None:
    temporary_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary_path.write_bytes(data)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def replace_knowledge_base_document(path: Path, data: bytes) -> int:
    previous_data = path.read_bytes()
    atomic_write(path, data)
    try:
        chunk_count = ingest_document(str(path), vector_store, OPENSEARCH_INDEX, OLLAMA_BASE_URL)
    except Exception as exc:
        atomic_write(path, previous_data)
        try:
            restored_chunks = ingest_document(str(path), vector_store, OPENSEARCH_INDEX, OLLAMA_BASE_URL)
        except Exception as rollback_error:
            logger.exception("Failed to restore the previous Knowledge Base index for %s", path)
            raise HTTPException(
                status_code=503,
                detail="Pembaruan gagal. Berkas lama sudah dipulihkan, tetapi indeks perlu diproses ulang.",
            ) from rollback_error
        if restored_chunks == 0:
            logger.error("Previous Knowledge Base document %s restored with no indexed chunks", path)
            raise HTTPException(
                status_code=503,
                detail="Berkas lama dipulihkan, tetapi indeksnya kosong dan perlu diproses ulang.",
            ) from exc
        if not isinstance(exc, (httpx.HTTPError, RuntimeError)):
            logger.exception("Unexpected error while updating Knowledge Base document %s", path)
        raise HTTPException(status_code=503, detail="Pembaruan gagal; berkas dan indeks lama dipulihkan.") from exc

    if chunk_count == 0:
        atomic_write(path, previous_data)
        raise HTTPException(status_code=422, detail="Dokumen tidak memiliki teks yang dapat diindeks.")
    return chunk_count


def retrieve_rag_context(query: str, top_k: int = RAG_TOP_K) -> tuple[str, list[dict]]:
    """Melakukan pencarian semantik ke OpenSearch dan menyusun konteks dokumen RAG."""
    with start_observation("rag-retrieval", **captured_input({"query": query, "top_k": top_k})) as observation:
        try:
            query_embedding = embed_text(query, base_url=OLLAMA_BASE_URL)
            hits = vector_store.search(OPENSEARCH_INDEX, query_embedding, k=top_k)
            if not hits:
                update_observation(observation, metadata={"top_k": top_k, "retrieved_chunks": 0})
                return "", []

            context_parts = []
            for hit in hits:
                doc_id = hit.get("_id", "doc")
                score = hit.get("_score", 0.0)
                source_text = hit.get("_source", {}).get("text", "")
                snippet = source_text[:1200]
                context_parts.append(f"- [Dokumen: {doc_id} | Skor: {score:.4f}]\n{snippet}")

            sources = [hit.get("_source", {}).get("metadata", {}).get("source", "") for hit in hits]
            update_observation(
                observation,
                metadata={"top_k": top_k, "retrieved_chunks": len(hits), "sources": sources},
            )
            return "\n\n".join(context_parts), hits
        except Exception as exc:
            update_observation(
                observation,
                level="ERROR",
                status_message=f"RAG retrieval failed: {type(exc).__name__}",
                metadata={"top_k": top_k},
            )
            return "", []


def hit_sources(hits: list[dict]) -> list[str]:
    """Nama berkas sumber dari hasil retrieval, untuk disebut eksplisit di system prompt."""
    return [h.get("_source", {}).get("metadata", {}).get("source", h.get("_id", "")) for h in hits]

def stream_error_message(e: Exception) -> str:
    """Pesan galat yang tetap informatif walau str(e) kosong (misalnya timeout)."""
    if isinstance(e, httpx.TimeoutException):
        return "Ollama terlalu lama merespons (timeout). Coba lagi atau tambah RAM Docker."
    return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__


class GenerateRequest(BaseModel):
    prompt: str


class KnowledgeBaseDocumentCreate(BaseModel):
    filename: str
    content: str


class KnowledgeBaseDocumentUpdate(BaseModel):
    content: str


class Message(BaseModel):
    role: str
    content: str


class ChatStreamRequest(BaseModel):
    messages: list[Message]


async def get_available_model(client: httpx.AsyncClient) -> str:
    """Otomatis mendeteksi model yang terinstal di Ollama."""
    try:
        res = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
        if res.status_code == 200:
            models = res.json().get("models", [])
            installed_names = [m.get("name") for m in models if m.get("name")]

            # Jika model dari environment terpasang, gunakan itu
            if DEFAULT_MODEL and any(DEFAULT_MODEL in name for name in installed_names):
                return DEFAULT_MODEL

            # Jika tidak, pakai model pertama yang ada di Ollama
            if installed_names:
                return installed_names[0]
    except Exception:
        pass

    return DEFAULT_MODEL


async def call_ollama_generate(prompt: str):
    initial_topics = trace_topics([], prompt)
    with (
        start_observation(
            "cintamama-generate",
            metadata={"prompt_name": LANGFUSE_PROMPT_NAME, "prompt_version": LANGFUSE_PROMPT_VERSION},
            **captured_input({"prompt": prompt}),
        ) as request_observation,
        propagate_attributes(
            tags=["cintamama-ai", "rag", "endpoint:generate"]
            + [f"topic:{topic}" for topic in initial_topics],
            prompt={"name": LANGFUSE_PROMPT_NAME, "version": LANGFUSE_PROMPT_VERSION},
        ),
    ):
        context_str, hits = retrieve_rag_context(prompt, top_k=RAG_TOP_K)
        topics = trace_topics(hits, prompt)
        score_retrieval(hits)
        system_prompt = build_system_prompt(context_str, hit_sources(hits))

        async with httpx.AsyncClient(timeout=120.0) as client:
            selected_model = await get_available_model(client)
            url = f"{OLLAMA_BASE_URL}/api/generate"
            payload = {
                "model": selected_model,
                "prompt": prompt,
                "system": system_prompt,
                "stream": False,
                "options": LLM_OPTIONS,
            }

            try:
                with start_observation(
                    "ollama-generate",
                    as_type="generation",
                    model=selected_model,
                    metadata={
                        "prompt_name": LANGFUSE_PROMPT_NAME,
                        "prompt_version": LANGFUSE_PROMPT_VERSION,
                        "topics": topics,
                    },
                    **captured_input({"prompt": prompt, "system": system_prompt}),
                ) as generation:
                    response = await client.post(url, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    cost_details = {"input": 0.0, "output": 0.0, "total": 0.0}
                    generation_metadata = {
                        "total_duration_ns": data.get("total_duration"),
                        "load_duration_ns": data.get("load_duration"),
                        "prompt_tokens": data.get("prompt_eval_count"),
                        "completion_tokens": data.get("eval_count"),
                        "prompt_name": LANGFUSE_PROMPT_NAME,
                        "prompt_version": LANGFUSE_PROMPT_VERSION,
                        "topics": topics,
                        "cost_basis": "local Ollama; no provider billing",
                    }
                    update_observation(
                        generation,
                        **captured_output({"response": data.get("response", "")}),
                        usage_details=ollama_usage_details(data),
                        cost_details=cost_details,
                        metadata=generation_metadata,
                    )

                update_observation(
                    request_observation,
                    **captured_output({"response": data.get("response", "")}),
                    metadata={
                        "model": selected_model,
                        "prompt_name": LANGFUSE_PROMPT_NAME,
                        "prompt_version": LANGFUSE_PROMPT_VERSION,
                        "topics": topics,
                        "retrieved_chunks": len(hits),
                        "cost_usd": 0.0,
                        "cost_basis": "local Ollama; no provider billing",
                    },
                )
                return {
                    "status": "success",
                    "brand": "CintaMamaAI",
                    "model": selected_model,
                    "response": data.get("response", ""),
                    "done": data.get("done", True),
                    "total_duration": data.get("total_duration"),
                    "load_duration": data.get("load_duration"),
                    "prompt_eval_count": data.get("prompt_eval_count"),
                    "eval_count": data.get("eval_count"),
                    "eval_duration": data.get("eval_duration"),
                }
            except httpx.ConnectError:
                raise HTTPException(
                    status_code=503,
                    detail=f"Tidak dapat terhubung ke Ollama service di {OLLAMA_BASE_URL}. Pastikan container Ollama aktif.",
                )
            except httpx.HTTPStatusError as e:
                raise HTTPException(
                    status_code=e.response.status_code,
                    detail=f"Ollama error: {e.response.text}",
                )
            except Exception as e:
                raise HTTPException(status_code=500, detail=str(e))


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    """Menampilkan Web UI chat interaktif modern CintaMamaAI."""
    if TEMPLATE_PATH.exists():
        return HTMLResponse(content=TEMPLATE_PATH.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>CintaMamaAI API is running. UI template not found.</h1>")


@app.get("/health")
@app.get("/test")
async def health_check():
    active_model = DEFAULT_MODEL
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            active_model = await get_available_model(client)
    except Exception:
        pass
    return {
        "status": "ok",
        "service": "CintaMamaAI",
        "model": active_model,
        "message": "Service is healthy and ready",
    }


KB_FOLDER_LABELS = {
    "uploads": "Hasil Upload",
    "programming": "SOP Setup Environment",
    "docs": "Dokumentasi Resmi (PDF)",
}


def group_documents(documents: list[str]) -> list[dict]:
    """Kelompokkan dokumen per subfolder agar daftar di halaman Knowledge Base mudah dibaca."""
    groups: dict[str, list[dict]] = {}
    for doc in documents:
        folder = doc.split(os.sep, 1)[0] if os.sep in doc else ""
        ext = doc.rsplit(".", 1)[-1].lower()
        groups.setdefault(folder, []).append({"path": doc, "name": os.path.basename(doc), "ext": ext})
    order = list(KB_FOLDER_LABELS) + sorted(k for k in groups if k not in KB_FOLDER_LABELS)
    return [
        {"label": KB_FOLDER_LABELS.get(k, k or "Lainnya"), "files": groups[k]}
        for k in order if k in groups
    ]


def render_upload_page(request: Request, message: Optional[str] = None, is_error: bool = False, status_code: int = 200):
    documents = list_knowledge_base_documents()
    try:
        total_chunks: Optional[int] = sum(s["chunks"] for s in vector_store.list_sources(OPENSEARCH_INDEX))
    except Exception:
        total_chunks = None
    return templates.TemplateResponse(
        request,
        "upload.html",
        {
            "message": message,
            "is_error": is_error,
            "documents": documents,
            "document_groups": group_documents(documents),
            "total_chunks": total_chunks,
            "index_name": OPENSEARCH_INDEX,
            "max_upload_mb": MAX_UPLOAD_MB,
        },
        status_code=status_code,
    )


@app.get("/upload", response_class=HTMLResponse)
def upload_page(request: Request):
    """Halaman Knowledge Base: form upload dan daftar dokumen yang sudah ada."""
    return render_upload_page(request)


@app.post("/upload", response_class=HTMLResponse)
def upload_document(request: Request, file: UploadFile = File(...)):
    """Simpan satu berkas lalu langsung ingest berkas itu saja (chunk, embed, simpan).

    Memanggil ingest_document() (tunggal), bukan ingest_documents(), supaya dokumen lain
    tidak ikut diproses ulang. Didefinisikan sebagai fungsi biasa (bukan async) supaya
    proses embedding yang lama berjalan di thread terpisah dan tidak memblokir chat.
    """
    original_name = os.path.basename(file.filename or "")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", original_name)
    if not safe_name or not safe_name.lower().endswith(UPLOAD_EXTENSIONS):
        return render_upload_page(request, "Format berkas harus .pdf, .md, atau .txt.", True, 400)

    data = file.file.read()
    if not data:
        return render_upload_page(request, "Berkas kosong.", True, 400)
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        return render_upload_page(request, f"Ukuran berkas melebihi {MAX_UPLOAD_MB} MB.", True, 413)
    if safe_name.lower().endswith(".pdf") and not data.startswith(b"%PDF"):
        return render_upload_page(request, "Berkas bukan PDF yang valid.", True, 400)

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest_path = UPLOAD_DIR / safe_name
    if any(Path(path).name.casefold() == safe_name.casefold() for path in list_knowledge_base_documents()):
        return render_upload_page(
            request, f"Dokumen '{safe_name}' sudah ada. Gunakan aksi perbarui pada daftar dokumen.", True, 409
        )
    dest_path.write_bytes(data)

    try:
        count = ingest_document(str(dest_path), vector_store, OPENSEARCH_INDEX, OLLAMA_BASE_URL)
    except (httpx.HTTPError, RuntimeError):
        message = (
            f"Dokumen '{safe_name}' berhasil disimpan, tapi belum sempat di-index "
            "(OpenSearch atau Ollama belum terjangkau). Berkas akan ikut diproses saat make index dijalankan."
        )
        return render_upload_page(request, message, True, 503)

    if count == 0:
        dest_path.unlink(missing_ok=True)
        return render_upload_page(
            request, "Tidak ada teks yang bisa dibaca dari berkas ini (misalnya PDF hasil scan).", True, 422
        )

    message = f"Dokumen '{safe_name}' berhasil diunggah dan di-index ({count} chunk)."
    return render_upload_page(request, message)


@app.get("/documents/content")
def read_knowledge_base_document(path: str):
    document_path = resolve_knowledge_base_document(path)
    if document_path.suffix.lower() not in (".md", ".txt"):
        raise HTTPException(status_code=415, detail="Pratinjau hanya tersedia untuk berkas .md dan .txt.")
    try:
        content = document_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=415, detail="Berkas teks harus menggunakan UTF-8.") from exc
    return {"path": path, "filename": document_path.name, "content": content}


@app.post("/documents/content", status_code=201)
def create_knowledge_base_document(document: KnowledgeBaseDocumentCreate):
    filename = document.filename.strip()
    if not filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Gunakan nama berkas tanpa folder.")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    if safe_name.startswith(".") or Path(safe_name).suffix.lower() not in (".md", ".txt"):
        raise HTTPException(status_code=400, detail="Materi baru harus menggunakan ekstensi .md atau .txt.")
    if not document.content.strip():
        raise HTTPException(status_code=422, detail="Isi materi tidak boleh kosong.")
    try:
        content_bytes = document.content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(status_code=400, detail="Isi materi harus berupa teks UTF-8 yang valid.") from exc
    if len(content_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Ukuran materi melebihi {MAX_UPLOAD_MB} MB.")
    if any(Path(path).name.casefold() == safe_name.casefold() for path in list_knowledge_base_documents()):
        raise HTTPException(status_code=409, detail=f"Dokumen '{safe_name}' sudah ada.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    document_path = UPLOAD_DIR / safe_name
    atomic_write(document_path, content_bytes)
    try:
        chunk_count = ingest_document(str(document_path), vector_store, OPENSEARCH_INDEX, OLLAMA_BASE_URL)
    except Exception as exc:
        try:
            vector_store.delete_by_source(OPENSEARCH_INDEX, safe_name)
        except Exception as cleanup_error:
            logger.exception("Could not clean partial index data for %s", safe_name)
            raise HTTPException(
                status_code=503,
                detail="Materi tersimpan, tetapi proses indeks gagal dan data indeks parsial belum dapat dibersihkan.",
            ) from cleanup_error
        document_path.unlink(missing_ok=True)
        if isinstance(exc, (httpx.HTTPError, RuntimeError)):
            raise HTTPException(status_code=503, detail="Materi gagal diindeks; berkas baru dibatalkan.") from exc
        logger.exception("Unexpected error while creating Knowledge Base document %s", safe_name)
        raise HTTPException(status_code=500, detail="Terjadi kesalahan saat membuat materi; berkas baru dibatalkan.") from exc

    if chunk_count == 0:
        document_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Materi tidak memiliki teks yang dapat diindeks.")
    return {"path": f"uploads/{safe_name}", "chunks": chunk_count}


@app.put("/documents/content")
def update_knowledge_base_document(path: str, document: KnowledgeBaseDocumentUpdate):
    document_path = resolve_knowledge_base_document(path)
    ensure_unique_document_source(document_path)
    if document_path.suffix.lower() not in (".md", ".txt"):
        raise HTTPException(status_code=415, detail="Berkas PDF diperbarui dengan mengunggah PDF pengganti.")
    if not document.content.strip():
        raise HTTPException(status_code=422, detail="Isi materi tidak boleh kosong.")
    try:
        content_bytes = document.content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(status_code=400, detail="Isi materi harus berupa teks UTF-8 yang valid.") from exc
    if len(content_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Ukuran materi melebihi {MAX_UPLOAD_MB} MB.")

    chunk_count = replace_knowledge_base_document(document_path, content_bytes)
    return {"path": path, "chunks": chunk_count}


@app.put("/documents/file")
def replace_knowledge_base_file(path: str, file: UploadFile = File(...)):
    document_path = resolve_knowledge_base_document(path)
    ensure_unique_document_source(document_path)
    filename = os.path.basename(file.filename or "")
    if Path(filename).suffix.lower() != document_path.suffix.lower():
        raise HTTPException(status_code=400, detail="Format berkas pengganti harus sama dengan dokumen saat ini.")

    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Berkas pengganti kosong.")
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Ukuran berkas melebihi {MAX_UPLOAD_MB} MB.")
    if document_path.suffix.lower() == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Berkas bukan PDF yang valid.")
    if document_path.suffix.lower() in (".md", ".txt"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Berkas teks harus menggunakan UTF-8.") from exc

    chunk_count = replace_knowledge_base_document(document_path, data)
    return {"path": path, "chunks": chunk_count}


@app.delete("/documents/content")
def delete_knowledge_base_document(path: str):
    document_path = resolve_knowledge_base_document(path)
    ensure_unique_document_source(document_path)
    temporary_path = document_path.with_name(f".{document_path.name}.{uuid.uuid4().hex}.deleting")
    os.replace(document_path, temporary_path)
    try:
        deleted_chunks = vector_store.delete_by_source(OPENSEARCH_INDEX, document_path.name)
    except (httpx.HTTPError, RuntimeError) as exc:
        try:
            os.replace(temporary_path, document_path)
        except OSError as restore_error:
            logger.exception("Could not restore Knowledge Base document %s after delete failure", document_path)
            raise HTTPException(
                status_code=503,
                detail="Penghapusan indeks gagal dan berkas tidak dapat dipulihkan otomatis.",
            ) from restore_error
        raise HTTPException(status_code=503, detail="Penghapusan gagal; berkas dipulihkan.") from exc

    try:
        temporary_path.unlink()
    except OSError as exc:
        logger.exception("Could not remove deleted Knowledge Base document %s", temporary_path)
        try:
            os.replace(temporary_path, document_path)
        except OSError as restore_error:
            logger.exception("Could not restore deleted Knowledge Base document %s", document_path)
            raise HTTPException(
                status_code=503,
                detail="Chunk indeks sudah dihapus, tetapi berkas tidak dapat dipulihkan otomatis.",
            ) from restore_error
        raise HTTPException(
            status_code=503,
            detail="Chunk indeks sudah dihapus; berkas dipulihkan dan perlu diindeks ulang.",
        ) from exc
    return {"path": path, "deleted_chunks": deleted_chunks}


@app.get("/documents")
def list_documents():
    """Daftar berkas yang tersimpan di indeks chunk beserta jumlah chunk-nya."""
    try:
        sources = vector_store.list_sources(OPENSEARCH_INDEX)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Tidak dapat membaca OpenSearch: {e}")
    return {
        "index": OPENSEARCH_INDEX,
        "total_documents": len(sources),
        "total_chunks": sum(s["chunks"] for s in sources),
        "documents": sources,
    }


@app.post("/generate")
async def generate_post(request: GenerateRequest):
    return await call_ollama_generate(request.prompt)


@app.get("/generate")
async def generate_get(prompt: str):
    return await call_ollama_generate(prompt)


async def stream_ollama_response(prompt: str, recent_messages: Optional[list[Message]] = None):
    chat_mode = recent_messages is not None
    input_data = (
        {"messages": [{"role": message.role, "content": message.content} for message in recent_messages]}
        if recent_messages is not None
        else {"prompt": prompt}
    )
    trace_name = "cintamama-chat" if chat_mode else "cintamama-generate-stream"
    generation_name = "ollama-chat" if chat_mode else "ollama-generate-stream"
    endpoint = "/api/chat" if chat_mode else "/api/generate"
    endpoint_tag = "endpoint:chat" if chat_mode else "endpoint:generate"
    initial_topics = trace_topics([], prompt)
    prompt_reference = {"name": LANGFUSE_PROMPT_NAME, "version": LANGFUSE_PROMPT_VERSION}
    trace_metadata = {
        "prompt_name": LANGFUSE_PROMPT_NAME,
        "prompt_version": LANGFUSE_PROMPT_VERSION,
        "topics": initial_topics,
    }

    with (
        start_observation(
            trace_name,
            metadata=trace_metadata,
            **captured_input(input_data),
        ) as request_observation,
        propagate_attributes(
            tags=["cintamama-ai", "rag", endpoint_tag]
            + [f"topic:{topic}" for topic in initial_topics],
            prompt=prompt_reference,
        ),
    ):
        context_str, hits = retrieve_rag_context(prompt, top_k=RAG_TOP_K)
        topics = trace_topics(hits, prompt)
        score_retrieval(hits)
        system_prompt = build_system_prompt(context_str, hit_sources(hits))

        async with httpx.AsyncClient(timeout=120.0) as check_client:
            selected_model = await get_available_model(check_client)

        if chat_mode:
            payload = {
                "model": selected_model,
                "messages": [{"role": "system", "content": system_prompt}]
                + [{"role": message.role, "content": message.content} for message in recent_messages],
                "stream": True,
                "options": LLM_OPTIONS,
            }
        else:
            payload = {
                "model": selected_model,
                "prompt": prompt,
                "system": system_prompt,
                "stream": True,
                "options": LLM_OPTIONS,
            }

        update_observation(
            request_observation,
            metadata={
                "model": selected_model,
                "endpoint": endpoint,
                "retrieved_chunks": len(hits),
                "prompt_name": LANGFUSE_PROMPT_NAME,
                "prompt_version": LANGFUSE_PROMPT_VERSION,
                "topics": topics,
                "cost_usd": 0.0,
                "cost_basis": "local Ollama; no provider billing",
            },
        )

        client = httpx.AsyncClient(timeout=180.0)
        generation = None
        output_parts = []
        streamed_lines = 0
        ollama_stats = {}
        first_token_at = None
        ttft_ms = None
        request_started_at = None
        try:
            with (
                propagate_attributes(
                    tags=[f"topic:{topic}" for topic in topics],
                    metadata={"topics": topics},
                ),
                start_observation(
                    generation_name,
                    as_type="generation",
                    model=selected_model,
                    model_parameters=LLM_OPTIONS,
                    metadata={
                        "prompt_name": LANGFUSE_PROMPT_NAME,
                        "prompt_version": LANGFUSE_PROMPT_VERSION,
                        "topics": topics,
                    },
                    **captured_input(input_data),
                ) as generation,
            ):
                try:
                    request_started_at = time.perf_counter()
                    async with client.stream("POST", f"{OLLAMA_BASE_URL}{endpoint}", json=payload) as response:
                        if response.status_code != 200:
                            err_body = await response.aread()
                            update_observation(
                                generation,
                                level="ERROR",
                                status_message=f"Ollama returned HTTP {response.status_code}",
                            )
                            update_observation(
                                request_observation,
                                level="ERROR",
                                status_message=f"Ollama returned HTTP {response.status_code}",
                            )
                            yield f'{{"error": "Ollama error: {err_body.decode()}"}}\n'
                            return

                        async for line in response.aiter_lines():
                            if not line:
                                continue
                            streamed_lines += 1
                            try:
                                chunk = json.loads(line)
                                content = (
                                    chunk.get("message", {}).get("content", "")
                                    if chat_mode
                                    else chunk.get("response", "")
                                )
                                if content:
                                    if first_token_at is None:
                                        first_token_at = datetime.now(timezone.utc)
                                        ttft_ms = (time.perf_counter() - request_started_at) * 1000
                                    if LANGFUSE_CAPTURE_CONTENT:
                                        output_parts.append(content)
                                if chunk.get("done"):
                                    ollama_stats = {
                                        key: chunk.get(key)
                                        for key in (
                                            "total_duration",
                                            "load_duration",
                                            "prompt_eval_count",
                                            "eval_count",
                                            "eval_duration",
                                        )
                                    }
                            except (json.JSONDecodeError, AttributeError, TypeError):
                                pass
                            yield f"{line}\n"
                except httpx.ConnectError:
                    update_observation(
                        generation,
                        level="ERROR",
                        status_message="Tidak dapat terhubung ke Ollama.",
                    )
                    update_observation(
                        request_observation,
                        level="ERROR",
                        status_message="Tidak dapat terhubung ke Ollama.",
                    )
                    yield '{"error": "Tidak dapat terhubung ke Ollama container."}\n'
                except Exception as exc:
                    update_observation(
                        generation,
                        level="ERROR",
                        status_message=f"{type(exc).__name__}: {stream_error_message(exc)}",
                    )
                    update_observation(
                        request_observation,
                        level="ERROR",
                        status_message=f"{type(exc).__name__}: {stream_error_message(exc)}",
                    )
                    yield json.dumps({"error": stream_error_message(exc)}) + "\n"
                else:
                    response_text = "".join(output_parts)
                    generation_metadata = {
                        "streamed_lines": streamed_lines,
                        "time_to_first_token_ms": round(ttft_ms, 2) if ttft_ms is not None else None,
                        "total_duration_ns": ollama_stats.get("total_duration"),
                        "load_duration_ns": ollama_stats.get("load_duration"),
                        "eval_duration_ns": ollama_stats.get("eval_duration"),
                        "prompt_name": LANGFUSE_PROMPT_NAME,
                        "prompt_version": LANGFUSE_PROMPT_VERSION,
                        "topics": topics,
                        "cost_basis": "local Ollama; no provider billing",
                    }
                    generation_updates = {
                        **captured_output({"response": response_text}),
                        "usage_details": ollama_usage_details(ollama_stats),
                        "cost_details": {"input": 0.0, "output": 0.0, "total": 0.0},
                        "metadata": generation_metadata,
                    }
                    if first_token_at is not None:
                        generation_updates["completion_start_time"] = first_token_at
                    update_observation(
                        generation,
                        **generation_updates,
                    )
                    update_observation(
                        request_observation,
                        **captured_output({"response": response_text}),
                        metadata={
                            "model": selected_model,
                            "endpoint": endpoint,
                            "retrieved_chunks": len(hits),
                            "streamed_lines": streamed_lines,
                            "time_to_first_token_ms": round(ttft_ms, 2) if ttft_ms is not None else None,
                            "prompt_tokens": ollama_stats.get("prompt_eval_count"),
                            "completion_tokens": ollama_stats.get("eval_count"),
                            "prompt_name": LANGFUSE_PROMPT_NAME,
                            "prompt_version": LANGFUSE_PROMPT_VERSION,
                            "topics": topics,
                            "cost_usd": 0.0,
                            "cost_basis": "local Ollama; no provider billing",
                        },
                    )
        finally:
            await client.aclose()


@app.post("/generate/stream")
async def generate_stream_endpoint(request: GenerateRequest):
    """Stream token dan telemetri langsung dari Ollama baris demi baris dengan persona CintaMamaAI + RAG."""
    return StreamingResponse(
        stream_ollama_response(request.prompt),
        media_type="application/x-ndjson",
    )


@app.post("/chat/stream")
async def chat_stream_endpoint(request: ChatStreamRequest):
    """Stream percakapan multi-turn baris demi baris dari Ollama dengan RAG retrieval."""
    if not request.messages or request.messages[-1].role != "user":
        raise HTTPException(
            status_code=400,
            detail="messages harus non-kosong dan elemen terakhir harus role 'user'",
        )

    recent = request.messages[-5:]
    return StreamingResponse(
        stream_ollama_response(recent[-1].content, recent_messages=recent),
        media_type="application/x-ndjson",
    )
