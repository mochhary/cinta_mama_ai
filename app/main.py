import json
import os
import re
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx
from pydantic import BaseModel

try:
    from app.system_prompt import SYSTEM_PROMPT
except ImportError:
    try:
        from system_prompt import SYSTEM_PROMPT
    except ImportError:
        SYSTEM_PROMPT = "Kamu adalah CintaMamaAI, asisten AI yang hangat, penuh kasih, dan bijaksana untuk keluarga."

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


def retrieve_rag_context(query: str, top_k: int = RAG_TOP_K) -> tuple[str, list[dict]]:
    """Melakukan pencarian semantik ke OpenSearch dan menyusun konteks dokumen RAG."""
    try:
        query_embedding = embed_text(query, base_url=OLLAMA_BASE_URL)
        hits = vector_store.search(OPENSEARCH_INDEX, query_embedding, k=top_k)
        if not hits:
            return "", []

        context_parts = []
        for hit in hits:
            doc_id = hit.get("_id", "doc")
            score = hit.get("_score", 0.0)
            source_text = hit.get("_source", {}).get("text", "")
            snippet = source_text[:1200]
            context_parts.append(f"- [Dokumen: {doc_id} | Skor: {score:.4f}]\n{snippet}")

        return "\n\n".join(context_parts), hits
    except Exception:
        return "", []

def stream_error_message(e: Exception) -> str:
    """Pesan galat yang tetap informatif walau str(e) kosong (misalnya timeout)."""
    if isinstance(e, httpx.TimeoutException):
        return "Ollama terlalu lama merespons (timeout). Coba lagi atau tambah RAM Docker."
    return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__


class GenerateRequest(BaseModel):
    prompt: str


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
    system_prompt = SYSTEM_PROMPT
    context_str, _ = retrieve_rag_context(prompt, top_k=RAG_TOP_K)
    if context_str:
        system_prompt += f"\n\nKonteks dari Knowledge Base Dokumentasi & SOP Pemrograman CintaMamaAI:\n{context_str}\n\nInstruksi: Utamakan penggunaan fakta teknis, konfigurasi, dan langkah operasional dari konteks di atas."

    async with httpx.AsyncClient(timeout=120.0) as client:
        selected_model = await get_available_model(client)
        url = f"{OLLAMA_BASE_URL}/api/generate"
        payload = {
            "model": selected_model,
            "prompt": prompt,
            "system": system_prompt,
            "stream": False,
        }

        try:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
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


@app.post("/generate/stream")
async def generate_stream_endpoint(request: GenerateRequest):
    """Stream token dan telemetri langsung dari Ollama baris demi baris dengan persona CintaMamaAI + RAG."""
    system_prompt = SYSTEM_PROMPT
    context_str, _ = retrieve_rag_context(request.prompt, top_k=RAG_TOP_K)
    if context_str:
        system_prompt += f"\n\nKonteks dari Knowledge Base Dokumentasi & SOP Pemrograman CintaMamaAI:\n{context_str}\n\nInstruksi: Utamakan penggunaan fakta teknis, konfigurasi, dan langkah operasional dari konteks di atas."

    async with httpx.AsyncClient(timeout=120.0) as check_client:
        selected_model = await get_available_model(check_client)

    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": selected_model,
        "prompt": request.prompt,
        "system": system_prompt,
        "stream": True,
    }

    async def stream_generator():
        client = httpx.AsyncClient(timeout=180.0)
        try:
            async with client.stream("POST", url, json=payload) as response:
                if response.status_code != 200:
                    err_body = await response.aread()
                    yield f'{{"error": "Ollama error: {err_body.decode()}"}}\n'
                    return
                async for line in response.aiter_lines():
                    if line:
                        yield f"{line}\n"
        except httpx.ConnectError:
            yield '{"error": "Tidak dapat terhubung ke Ollama container."}\n'
        except Exception as e:
            yield json.dumps({"error": stream_error_message(e)}) + "\n"
        finally:
            await client.aclose()

    return StreamingResponse(stream_generator(), media_type="application/x-ndjson")


@app.post("/chat/stream")
async def chat_stream_endpoint(request: ChatStreamRequest):
    """Stream percakapan multi-turn baris demi baris dari Ollama dengan RAG retrieval."""
    if not request.messages or request.messages[-1].role != "user":
        raise HTTPException(
            status_code=400,
            detail="messages harus non-kosong dan elemen terakhir harus role 'user'",
        )

    recent = request.messages[-5:]  # history window
    user_query = recent[-1].content

    system_prompt = SYSTEM_PROMPT
    context_str, _ = retrieve_rag_context(user_query, top_k=RAG_TOP_K)
    if context_str:
        system_prompt += f"\n\nKonteks dari Knowledge Base Dokumentasi & SOP Pemrograman CintaMamaAI:\n{context_str}\n\nInstruksi: Utamakan penggunaan fakta teknis, konfigurasi, dan langkah operasional dari konteks di atas."

    async with httpx.AsyncClient(timeout=120.0) as check_client:
        selected_model = await get_available_model(check_client)

    url = f"{OLLAMA_BASE_URL}/api/chat"
    payload = {
        "model": selected_model,
        "messages": [{"role": "system", "content": system_prompt}]
        + [{"role": m.role, "content": m.content} for m in recent],
        "stream": True,
    }

    async def stream_generator():
        client = httpx.AsyncClient(timeout=180.0)
        try:
            async with client.stream("POST", url, json=payload) as response:
                if response.status_code != 200:
                    err_body = await response.aread()
                    yield f'{{"error": "Ollama error: {err_body.decode()}"}}\n'
                    return
                async for line in response.aiter_lines():
                    if line:
                        yield f"{line}\n"
        except httpx.ConnectError:
            yield '{"error": "Tidak dapat terhubung ke Ollama container."}\n'
        except Exception as e:
            yield json.dumps({"error": stream_error_message(e)}) + "\n"
        finally:
            await client.aclose()

    return StreamingResponse(stream_generator(), media_type="application/x-ndjson")
