"""Admin-managed RAG knowledge base & grounded Help Agent (prevents hallucination)."""
from collections import Counter
from io import BytesIO
import math
from pathlib import Path
import re
import time
import uuid

import db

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
    for chunk, toks in zip(chunks, doc_tokens_list):
        if not toks:
            continue
        overlap_terms = q_set.intersection(toks)
        if not overlap_terms:
            continue

        c_counts = Counter(toks)
        c_vec = {t: cnt * idf.get(t, 1.0) for t, cnt in c_counts.items()}
        c_norm = math.sqrt(sum(v * v for v in c_vec.values())) or 1.0

        dot = sum(q_vec[t] * c_vec[t] for t in overlap_terms if t in c_vec)
        cosine = dot / (q_norm * c_norm)
        coverage = len(overlap_terms) / len(q_set)
        phrase_bonus = 0.25 if query.lower() in chunk["content"].lower() else 0.0
        score = (0.65 * cosine) + (0.35 * coverage) + phrase_bonus
        if score >= 0.14:
            scored.append((score, chunk))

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
    }
