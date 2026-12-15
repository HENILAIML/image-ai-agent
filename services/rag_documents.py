"""Validation, text extraction, chunking, and background FAISS indexing for RAG documents."""
from __future__ import annotations

import hashlib
from io import BytesIO
import logging
from pathlib import Path
import re
import threading
import time
import uuid
import zipfile

from werkzeug.utils import secure_filename

import config
import db
from services import rag_index

logger = logging.getLogger(__name__)

_doc_write_lock = threading.Lock()


class RagValidationError(ValueError):
    """Raised when an uploaded knowledge-base document fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _resolve_doc_path(stored_filename: str) -> Path:
    base = config.get_rag_upload_dir().resolve()
    candidate = (base / stored_filename).resolve()
    if candidate != base and base not in candidate.parents:
        raise RagValidationError("Invalid document path.", status_code=400)
    return candidate


def _extract_pdf_pages(raw: bytes) -> list[tuple[int | None, str]]:
    if not raw.lstrip().startswith(b"%PDF-"):
        raise RagValidationError("Invalid PDF file signature.")
    import fitz

    try:
        pdf = fitz.open(stream=raw, filetype="pdf")
    except Exception as exc:
        raise RagValidationError(f"Corrupted or unreadable PDF: {exc}") from exc

    try:
        if pdf.needs_pass:
            raise RagValidationError("Password-protected PDFs are not supported.")
        page_count = len(pdf)
        if page_count == 0:
            raise RagValidationError("PDF contains no pages.")
        if page_count > config.MAX_RAG_PAGES:
            raise RagValidationError(
                f"PDF has {page_count} pages, exceeding the limit of {config.MAX_RAG_PAGES} pages."
            )
        pages: list[tuple[int | None, str]] = []
        for idx in range(page_count):
            text = (pdf[idx].get_text("text") or "").strip()
            if text:
                pages.append((idx + 1, text))
        if not pages:
            raise RagValidationError(
                "No extractable text found in PDF. Scanned image-only PDFs are not supported."
            )
        return pages
    finally:
        pdf.close()


def _extract_docx_pages(raw: bytes) -> list[tuple[int | None, str]]:
    buf = BytesIO(raw)
    if not zipfile.is_zipfile(buf):
        raise RagValidationError("Invalid DOCX archive.")
    max_uncompressed = config.MAX_RAG_DOCX_UNCOMPRESSED_MB * 1024 * 1024
    try:
        with zipfile.ZipFile(BytesIO(raw), "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise RagValidationError("Invalid DOCX structure (missing word/document.xml).")
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > max_uncompressed:
                raise RagValidationError(
                    f"DOCX expanded content exceeds {config.MAX_RAG_DOCX_UNCOMPRESSED_MB} MB safety limit."
                )
    except RagValidationError:
        raise
    except zipfile.BadZipFile as exc:
        raise RagValidationError("Corrupted DOCX zip container.") from exc

    import docx

    try:
        doc = docx.Document(BytesIO(raw))
    except Exception as exc:
        raise RagValidationError(f"Unable to read DOCX content: {exc}") from exc

    blocks: list[str] = []
    for p in doc.paragraphs:
        txt = (p.text or "").strip()
        if txt:
            blocks.append(txt)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                blocks.append(" | ".join(cells))
    joined = "\n\n".join(blocks).strip()
    if not joined:
        raise RagValidationError("DOCX contains no extractable text.")
    return [(None, joined)]


def _extract_text_pages(raw: bytes) -> list[tuple[int | None, str]]:
    if b"\x00" in raw:
        raise RagValidationError("Binary files are not allowed as text/markdown documents.")
    text: str | None = None
    for enc in ("utf-8", "utf-8-sig"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise RagValidationError("Text/Markdown file must be valid UTF-8 text.")
    cleaned = text.strip()
    if not cleaned:
        raise RagValidationError("Uploaded document contains no text.")
    return [(None, cleaned)]


def extract_document_pages(ext: str, raw: bytes) -> tuple[list[tuple[int | None, str]], int]:
    """Validate content by actual file structure and return (pages, page_count)."""
    if ext == ".pdf":
        pages = _extract_pdf_pages(raw)
        import fitz
        pdf = fitz.open(stream=raw, filetype="pdf")
        try:
            total_pages = len(pdf)
        finally:
            pdf.close()
        return pages, total_pages
    if ext == ".docx":
        pages = _extract_docx_pages(raw)
        return pages, 1
    if ext in (".txt", ".md"):
        pages = _extract_text_pages(raw)
        return pages, 1
    raise RagValidationError("Unsupported document format. Allowed: PDF, DOCX, TXT, MD.")


def chunk_pages(pages: list[tuple[int | None, str]]) -> list[dict]:
    """Split extracted pages into bounded token chunks preserving page numbers."""
    tokenizer = rag_index.get_tokenizer()
    max_tokens = max(32, int(config.RAG_CHUNK_TOKENS))
    overlap = max(0, min(int(config.RAG_CHUNK_OVERLAP_TOKENS), max_tokens // 2))
    step = max(16, max_tokens - overlap)

    chunks: list[dict] = []
    chunk_idx = 0

    for page_num, text in pages:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        if not paragraphs:
            continue
        current_parts: list[str] = []
        current_tokens = 0

        def _flush_current() -> None:
            nonlocal current_parts, current_tokens, chunk_idx
            combined = "\n\n".join(current_parts).strip()
            if not combined:
                return
            chunks.append({
                "chunk_index": chunk_idx,
                "page_number": page_num,
                "text": combined,
            })
            chunk_idx += 1
            current_parts = []
            current_tokens = 0

        for para in paragraphs:
            token_ids = tokenizer.encode(para, add_special_tokens=False)
            if len(token_ids) <= max_tokens:
                if current_tokens + len(token_ids) > max_tokens and current_parts:
                    _flush_current()
                current_parts.append(para)
                current_tokens += len(token_ids)
                continue

            if current_parts:
                _flush_current()
            for start in range(0, len(token_ids), step):
                window = token_ids[start : start + max_tokens]
                if not window:
                    break
                piece = tokenizer.decode(window, skip_special_tokens=True).strip()
                if piece:
                    chunks.append({
                        "chunk_index": chunk_idx,
                        "page_number": page_num,
                        "text": piece,
                    })
                    chunk_idx += 1
                if start + max_tokens >= len(token_ids):
                    break

        if current_parts:
            _flush_current()

    if not chunks:
        raise RagValidationError("Document yielded zero indexable text chunks.")
    if len(chunks) > config.MAX_RAG_CHUNKS_PER_DOC:
        raise RagValidationError(
            f"Document generated {len(chunks)} chunks, exceeding limit of {config.MAX_RAG_CHUNKS_PER_DOC}."
        )
    return chunks


def _index_document_sync(doc_id: str, pages: list[tuple[int | None, str]], total_pages: int) -> dict:
    doc = db.get_rag_document(doc_id)
    if doc is None:
        raise ValueError(f"Unknown document {doc_id}")

    t0 = time.perf_counter()
    db.update_rag_document(doc_id, status="indexing", error_message="", updated_at=int(time.time()))
    new_vids: list[int] = []
    try:
        chunk_specs = chunk_pages(pages)
        now = int(time.time())
        chunk_rows = [
            {
                "doc_id": doc_id,
                "document_name": doc["filename"],
                "chunk_index": ch["chunk_index"],
                "page_number": ch["page_number"],
                "text": ch["text"],
                "embedding_model": config.RAG_EMBEDDING_MODEL,
                "doc_hash": doc["sha256"],
                "access_scope": doc["access_scope"],
                "state": "pending",
                "created_at": now,
            }
            for ch in chunk_specs
        ]
        new_vids = db.insert_rag_chunks(chunk_rows)
        with _doc_write_lock:
            rag_index.add_vectors(new_vids, [c["text"] for c in chunk_rows])
            old_vids = db.promote_rag_chunks(doc_id, new_vids)
            if old_vids:
                rag_index.remove_vectors(old_vids)

        db.update_rag_document(
            doc_id,
            status="ready",
            total_pages=total_pages,
            total_chunks=len(chunk_rows),
            error_message="",
            updated_at=int(time.time()),
        )
        logger.info(
            "Indexed RAG doc_id=%s chunks=%d pages=%d in %.2fs",
            doc_id,
            len(chunk_rows),
            total_pages,
            time.perf_counter() - t0,
        )
        return db.get_rag_document(doc_id) or doc
    except Exception as exc:
        logger.exception("Failed indexing RAG doc_id=%s: %s", doc_id, exc)
        if new_vids:
            try:
                with _doc_write_lock:
                    rag_index.remove_vectors(new_vids)
            except Exception:
                pass
            db.mark_rag_chunks_state(doc_id, "failed", from_state="pending")
        db.update_rag_document(
            doc_id,
            status="failed",
            error_message=str(exc)[:500],
            updated_at=int(time.time()),
        )
        return db.get_rag_document(doc_id) or doc


def ingest_uploaded_document(
    file_storage,
    uploader_key: str,
    access_scope: str = "all_members",
    background: bool = True,
) -> dict:
    """Validate, persist, and index an admin-uploaded company document."""
    if file_storage is None or not file_storage.filename:
        raise RagValidationError("Please choose a PDF, DOCX, TXT, or MD file to upload.")

    safe_name = secure_filename(file_storage.filename)
    if not safe_name or "." not in safe_name:
        raise RagValidationError("Filename must include a valid extension (.pdf, .docx, .txt, .md).")
    ext = Path(safe_name).suffix.lower()
    allowed_exts = {e if e.startswith(".") else f".{e}" for e in config.ALLOWED_RAG_EXTENSIONS}
    if ext not in allowed_exts:
        raise RagValidationError("Unsupported format. Upload PDF, DOCX, TXT, or MD files only.")

    raw = file_storage.read()
    if not raw:
        raise RagValidationError("Uploaded document is empty.")
    max_bytes = config.MAX_RAG_UPLOAD_MB * 1024 * 1024
    if len(raw) > max_bytes:
        raise RagValidationError(
            f"Document exceeds maximum upload size of {config.MAX_RAG_UPLOAD_MB} MB.",
            status_code=413,
        )

    sha = hashlib.sha256(raw).hexdigest()
    existing = db.get_rag_document_by_hash(sha)
    if existing is not None:
        raise RagValidationError(
            f"Duplicate document already indexed as '{existing['filename']}' ({existing['doc_id']}).",
            status_code=409,
        )

    pages, total_pages = extract_document_pages(ext, raw)

    doc_id = f"doc_{uuid.uuid4().hex[:16]}"
    stored_filename = f"{doc_id}{ext}"
    dest_path = _resolve_doc_path(stored_filename)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(raw)

    now = int(time.time())
    record = db.create_rag_document(
        doc_id=doc_id,
        filename=safe_name,
        stored_filename=stored_filename,
        file_ext=ext,
        file_size=len(raw),
        sha256=sha,
        uploader_key=uploader_key,
        created_at=now,
        status="queued",
        access_scope=access_scope or "all_members",
    )

    if background:
        worker = threading.Thread(
            target=_index_document_sync,
            args=(doc_id, pages, total_pages),
            daemon=True,
        )
        worker.start()
        return record
    return _index_document_sync(doc_id, pages, total_pages)


def reprocess_document(doc_id: str) -> dict:
    """Re-extract and re-index an existing stored document."""
    doc = db.get_rag_document(doc_id)
    if doc is None:
        raise RagValidationError("Document not found.", status_code=404)
    path = _resolve_doc_path(doc["stored_filename"])
    if not path.is_file():
        raise RagValidationError("Source document file is missing on disk.", status_code=404)
    raw = path.read_bytes()
    pages, total_pages = extract_document_pages(doc["file_ext"], raw)
    return _index_document_sync(doc_id, pages, total_pages)


def delete_document(doc_id: str) -> bool:
    """Delete document vectors from FAISS, database records, and source file from disk."""
    doc = db.get_rag_document(doc_id)
    if doc is None:
        return False
    with _doc_write_lock:
        deleted, vids = db.delete_rag_document_records(doc_id)
        if vids:
            try:
                rag_index.remove_vectors(vids)
            except Exception as exc:
                logger.warning("Failed removing vectors for doc_id=%s: %s", doc_id, exc)
    path = _resolve_doc_path(doc["stored_filename"])
    if path.is_file():
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("Failed deleting source file for doc_id=%s: %s", doc_id, exc)
    return deleted


def get_document_file_path(doc_id: str) -> tuple[dict, Path]:
    """Return (document_record, resolved_path) after verifying disk existence."""
    doc = db.get_rag_document(doc_id)
    if doc is None:
        raise RagValidationError("Document not found.", status_code=404)
    path = _resolve_doc_path(doc["stored_filename"])
    if not path.is_file():
        raise RagValidationError("Document file not found on disk.", status_code=404)
    return doc, path
