"""Admin-managed RAG knowledge base & grounded Help Agent (prevents hallucination)."""
from collections import Counter
from io import BytesIO
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid

import numpy as np

import config
import db

_embed_lock = threading.Lock()
_embed_state = {
    "loaded": False,
    "loading": False,
    "failed": False,
    "error": "",
    "model": None,
    "model_id": "",
}


def _aux_models_enabled() -> bool:
    """Return True when real Help Agent embedding model should load."""
    return (not config.MOCK_MODEL) or os.environ.get("LOAD_AUX_MODELS", "").lower() in ("1", "true", "yes")


def get_help_model_status() -> dict:
    """Return current load status of the Help Agent embedding model."""
    model_id = (config.RAG_EMBEDDING_MODEL or "").strip()
    disabled = not model_id or model_id.lower() in ("none", "off", "disabled")
    with _embed_lock:
        loaded = bool(_embed_state["loaded"] and _embed_state["model"] is not None)
        loading = bool(_embed_state["loading"])
        failed = bool(_embed_state["failed"])
        err = _embed_state["error"]

    if not _aux_models_enabled():
        status = "mock"
    elif disabled:
        status = "disabled"
    elif loaded:
        status = "ready"
    elif loading:
        status = "loading"
    elif failed:
        status = "error"
    else:
        status = "idle"

    return {
        "status": status,
        "model": model_id,
        "loaded": loaded,
        "mock_mode": not _aux_models_enabled(),
        "error": err,
    }


def _load_help_model(force_retry: bool = False):
    """Lazy-load SentenceTransformer embedding model once for semantic Help Agent retrieval."""
    model_id = (config.RAG_EMBEDDING_MODEL or "").strip()
    if (not _aux_models_enabled()) or not model_id or model_id.lower() in ("none", "off", "disabled"):
        return None

    with _embed_lock:
        if _embed_state["loaded"] and _embed_state["model"] is not None and _embed_state["model_id"] == model_id:
            return _embed_state["model"]
        if force_retry:
            _embed_state["failed"] = False
            _embed_state["error"] = ""
        if _embed_state["failed"]:
            return None
        _embed_state["loading"] = True

    try:
        from sentence_transformers import SentenceTransformer

        try:
            model = SentenceTransformer(model_id, device="cpu", local_files_only=True)
        except Exception:
            model = SentenceTransformer(model_id, device="cpu")

        with _embed_lock:
            _embed_state.update(
                loaded=True,
                loading=False,
                failed=False,
                error="",
                model=model,
                model_id=model_id,
            )
        return model
    except Exception as exc:
        with _embed_lock:
            _embed_state["loading"] = False
            _embed_state["failed"] = True
            _embed_state["error"] = f"{type(exc).__name__}: {exc}"
        return None


def preload_help_model(force_retry: bool = False) -> dict:
    """Load the Help Agent embedding model on demand and return its status."""
    _load_help_model(force_retry=force_retry)
    return get_help_model_status()


def start_loading() -> None:
    """Start loading the Help Agent embedding model in the background at server boot."""
    if _aux_models_enabled():
        threading.Thread(target=preload_help_model, daemon=True).start()

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for", "from",
    "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "tell",
    "that", "the", "this", "to", "use", "what", "when", "where", "which", "who",
    "with", "you", "your",
}


def extract_text_from_file(filename: str, raw_bytes: bytes) -> str:
    """Extract clean plain text from .txt, .md, .json, .csv, .pdf, or .docx files."""
    ext = Path(filename or "").suffix.lower()
    if not raw_bytes:
        raise ValueError("Uploaded document is empty.")

    if ext in (".txt", ".md", ".markdown", ".csv", ".json", ".log", ".yaml", ".yml", ""):
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1", errors="ignore")
        return text.strip()

    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
        if not text:
            raise ValueError("PDF contains no readable text.")
        return text

    if ext == ".docx":
        from docx import Document

        doc = Document(BytesIO(raw_bytes))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        text = "\n\n".join(parts)
        if not text:
            raise ValueError("DOCX contains no readable text.")
        return text

    raise ValueError("Unsupported file type. Upload .txt, .md, .pdf, .docx, .csv, or .json.")


def chunk_text(text: str, chunk_size: int = 520, overlap: int = 80) -> list[str]:
    """Split documentation into overlapping readable chunks."""
    clean = re.sub(r"\r\n?", "\n", (text or "").strip())
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    if not clean:
        return []

    paragraphs = [p.strip() for p in clean.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= chunk_size:
            current = f"{current}\n\n{para}".strip() if current else para
            continue
        if current:
            chunks.append(current)
            tail = current[-overlap:].strip() if overlap > 0 and len(current) > overlap else ""
            current = f"{tail} {para}".strip() if tail else para
        else:
            current = para

        while len(current) > chunk_size:
            cut = current.rfind(" ", 0, chunk_size)
            if cut < chunk_size // 2:
                cut = chunk_size
            piece = current[:cut].strip()
            if piece:
                chunks.append(piece)
            start_next = max(0, cut - overlap)
            current = current[start_next:].strip()

    if current:
        chunks.append(current)
    return chunks


def add_document(title: str, content_text: str, filename: str = "", uploaded_by: str = "admin") -> dict:
    """Validate, chunk, and store an admin documentation entry in the RAG store."""
    clean_title = (title or Path(filename).stem or "Untitled Document").strip()[:200]
    clean_text = (content_text or "").strip()
    if len(clean_text) < 5:
        raise ValueError("Document content is too short.")

    chunks = chunk_text(clean_text)
    if not chunks:
        raise ValueError("Could not extract any text chunks from this document.")

    doc_id = f"doc_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    return db.save_rag_document(
        doc_id=doc_id,
        title=clean_title,
        filename=Path(filename).name if filename else "",
        char_count=len(clean_text),
        chunks=chunks,
        uploaded_by=uploaded_by,
        created_at=int(time.time()),
    )


def _tokenize(text: str) -> list[str]:
    tokens = _TOKEN_RE.findall((text or "").lower())
    return [t for t in tokens if t not in _STOPWORDS]


def answer_help_question(question: str, top_k: int = 3) -> dict:
    """Answer strictly from indexed Admin RAG documents; refuse when unsupported."""
    query = (question or "").strip()
    if not query:
        raise ValueError("Please type a question first.")

    chunks = db.list_rag_chunks()
    if not chunks:
        return {
            "answer": (
                "No documentation has been uploaded to the Help knowledge base yet. "
                "Please contact an administrator to upload documentation first."
            ),
            "grounded": False,
            "sources": [],
            "matches": 0,
        }

    q_tokens = _tokenize(query)
    if not q_tokens:
        return {
            "answer": (
                "I couldn't identify specific keywords in your question. "
                "Try asking using concrete terms from your team's documentation."
            ),
            "grounded": False,
            "sources": [],
            "matches": 0,
        }

    embed_model = _load_help_model()
    semantic_scores = None
    if embed_model is not None:
        try:
            texts = [f"{c.get('title', '')}: {c.get('content', '')}" for c in chunks]
            vecs = embed_model.encode([query] + texts, normalize_embeddings=True)
            q_emb = np.asarray(vecs[0], dtype=np.float32)
            c_embs = np.asarray(vecs[1:], dtype=np.float32)
            semantic_scores = (c_embs @ q_emb).tolist()
        except Exception:
            semantic_scores = None

    doc_tokens_list = [_tokenize(f"{c.get('title', '')} {c.get('content', '')}") for c in chunks]
    num_docs = len(doc_tokens_list)
    df: Counter[str] = Counter()
    for toks in doc_tokens_list:
        for tok in set(toks):
            df[tok] += 1

    idf = {tok: math.log((num_docs + 1) / (freq + 1)) + 1.0 for tok, freq in df.items()}
    q_counts = Counter(q_tokens)
    q_vec = {t: cnt * idf.get(t, 1.0) for t, cnt in q_counts.items()}
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scored = []
    q_set = set(q_tokens)
    for idx, (chunk, toks) in enumerate(zip(chunks, doc_tokens_list)):
        overlap_terms = q_set.intersection(toks) if toks else set()
        lex_score = 0.0
        if overlap_terms:
            c_counts = Counter(toks)
            c_vec = {t: cnt * idf.get(t, 1.0) for t, cnt in c_counts.items()}
            c_norm = math.sqrt(sum(v * v for v in c_vec.values())) or 1.0
            dot = sum(q_vec[t] * c_vec[t] for t in overlap_terms if t in c_vec)
            cosine = dot / (q_norm * c_norm)
            coverage = len(overlap_terms) / len(q_set)
            phrase_bonus = 0.25 if query.lower() in chunk["content"].lower() else 0.0
            lex_score = (0.65 * cosine) + (0.35 * coverage) + phrase_bonus

        sem_score = float(semantic_scores[idx]) if semantic_scores is not None else 0.0
        if semantic_scores is not None:
            combined = (0.65 * sem_score) + (0.35 * lex_score)
            if sem_score >= 0.32 or (overlap_terms and combined >= 0.22):
                scored.append((combined, chunk))
        elif lex_score >= 0.14:
            scored.append((lex_score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return {
            "answer": (
                "I couldn't find verified information about that in the uploaded documentation. "
                "I only answer from admin-uploaded docs to avoid guessing — please ask an admin to add documentation for this topic."
            ),
            "grounded": False,
            "sources": [],
            "matches": 0,
            "semantic_model_loaded": embed_model is not None,
        }

    top_hits = scored[:top_k]
    sources: list[str] = []
    snippets: list[str] = []
    for _score, chunk in top_hits:
        title = chunk["title"]
        if title not in sources:
            sources.append(title)
        snippets.append(f"[{title}] {chunk['content']}")

    answer = "Based on the uploaded documentation:\n\n" + "\n\n".join(snippets)
    return {
        "answer": answer,
        "grounded": True,
        "sources": sources,
        "matches": len(top_hits),
        "semantic_model_loaded": embed_model is not None,
    }
