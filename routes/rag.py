"""Blueprint for Admin RAG document management and Member Helping Agent Q&A."""
from __future__ import annotations

import logging
import secrets

from flask import Blueprint, g, jsonify, request, send_file, session

import auth
import db
from services import rag_chat, rag_documents, rag_index
from services.inference_lock import JobBusyError

logger = logging.getLogger(__name__)

rag_bp = Blueprint("rag", __name__, url_prefix="/api/rag")


def _verify_csrf_if_cookie_session():
    """Verify CSRF header when authenticated via cookie session after /api/me issued a token."""
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return None
    expected = session.get("csrf_token")
    if not expected:
        return None
    provided = request.headers.get("X-CSRF-Token", "")
    if not provided or not secrets.compare_digest(str(expected), str(provided)):
        return jsonify({"error": "Invalid or missing CSRF token."}), 403
    return None


@rag_bp.get("/admin/status")
@auth.admin_required
def admin_rag_status():
    """Return RAG index consistency and document summary without loading models."""
    docs = db.list_rag_documents()
    counts = {"total": len(docs), "ready": 0, "indexing": 0, "queued": 0, "failed": 0}
    for d in docs:
        st = d.get("status", "queued")
        counts[st] = counts.get(st, 0) + 1
    return jsonify({
        "documents": counts,
        "index": rag_index.get_index_status(),
        "llm_loaded": rag_chat.is_llm_loaded(),
    })


@rag_bp.get("/admin/documents")
@auth.admin_required
def list_admin_documents():
    """List all uploaded knowledge-base documents (admin-only)."""
    docs = db.list_rag_documents()
    return jsonify({"documents": docs, "index": rag_index.get_index_status()})


@rag_bp.post("/admin/documents")
@auth.admin_required
def upload_admin_document():
    """Upload and index a company document (PDF, DOCX, TXT, MD) — admin-only."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err

    uploaded = request.files.get("file") or request.files.get("document")
    access_scope = (request.form.get("access_scope") or "all_members").strip() or "all_members"
    sync_flag = (request.args.get("sync") or request.form.get("sync") or "").strip().lower() in ("1", "true", "yes")
    try:
        doc = rag_documents.ingest_uploaded_document(
            uploaded,
            uploader_key=g.current_user.lower(),
            access_scope=access_scope,
            background=not sync_flag,
        )
        code = 200 if sync_flag and doc.get("status") == "ready" else 202
        return jsonify({"document": doc}), code
    except rag_documents.RagValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except Exception as exc:
        logger.exception("Unexpected error uploading RAG document")
        return jsonify({"error": f"Document upload failed: {exc}"}), 500


@rag_bp.get("/admin/documents/<doc_id>")
@auth.admin_required
def get_admin_document(doc_id: str):
    """Fetch status and metadata for a single RAG document."""
    doc = db.get_rag_document(doc_id)
    if doc is None:
        return jsonify({"error": "Document not found."}), 404
    return jsonify({"document": doc})


@rag_bp.get("/admin/documents/<doc_id>/file")
@auth.admin_required
def download_admin_document(doc_id: str):
    """Download the stored source file for an admin-uploaded document."""
    try:
        doc, path = rag_documents.get_document_file_path(doc_id)
    except rag_documents.RagValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    return send_file(path, download_name=doc["filename"], as_attachment=True)


@rag_bp.post("/admin/documents/<doc_id>/reprocess")
@auth.admin_required
def reprocess_admin_document(doc_id: str):
    """Re-extract and re-index an existing RAG document."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err
    try:
        doc = rag_documents.reprocess_document(doc_id)
        return jsonify({"document": doc})
    except rag_documents.RagValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except Exception as exc:
        logger.exception("Failed reprocessing doc_id=%s", doc_id)
        return jsonify({"error": f"Reprocess failed: {exc}"}), 500


@rag_bp.delete("/admin/documents/<doc_id>")
@auth.admin_required
def delete_admin_document(doc_id: str):
    """Delete a RAG document, its DB chunks, its FAISS vectors, and its source file."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err
    deleted = rag_documents.delete_document(doc_id)
    if not deleted:
        return jsonify({"error": "Document not found."}), 404
    return jsonify({"deleted": True, "doc_id": doc_id})


@rag_bp.post("/admin/rebuild")
@auth.admin_required
def rebuild_admin_index():
    """Rebuild the entire FAISS index from stored active chunks (admin-only)."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err
    try:
        info = rag_index.rebuild_from_db()
        return jsonify({"ok": True, **info})
    except Exception as exc:
        logger.exception("Failed rebuilding FAISS index")
        return jsonify({"error": f"Rebuild failed: {exc}"}), 500


@rag_bp.post("/admin/search")
@auth.admin_required
def admin_search_preview():
    """Admin-only vector retrieval test endpoint returning chunks with similarity scores."""
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "Please enter a search query."}), 400
    top_k = data.get("top_k", 5)
    min_score = data.get("min_score", 0.0)
    try:
        results = rag_index.search_chunks(query, top_k=int(top_k), min_score=float(min_score), access_scope=None)
        return jsonify({"query": query, "results": results})
    except rag_index.EmbeddingMismatchError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception as exc:
        logger.exception("Admin search failed")
        return jsonify({"error": f"Search failed: {exc}"}), 500


@rag_bp.post("/chat")
@auth.login_required
def rag_help_chat():
    """Team Member Helping Agent Q&A backed strictly by uploaded company documents."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err

    data = request.get_json(silent=True) or {}
    question = data.get("question") or ""
    conv_id = (data.get("conv_id") or "").strip() or None
    try:
        result = rag_chat.answer_question(
            user_key=g.current_user.lower(),
            question=question,
            conv_id=conv_id,
        )
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except rag_chat.RagRateLimitError as exc:
        return jsonify({"error": str(exc)}), 429
    except JobBusyError as exc:
        return jsonify({"error": str(exc)}), 503
    except rag_index.EmbeddingMismatchError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        logger.exception("RAG chat failed")
        return jsonify({"error": f"Helping Agent failed: {exc}"}), 500


@rag_bp.get("/conversations")
@auth.login_required
def list_user_conversations():
    """List Helping Agent conversations belonging to the current user."""
    convs = db.list_rag_conversations(g.current_user.lower())
    return jsonify({"conversations": convs})


@rag_bp.get("/conversations/<conv_id>")
@auth.login_required
def get_user_conversation(conv_id: str):
    """Fetch a single Helping Agent conversation belonging to the current user."""
    conv = db.get_rag_conversation(conv_id, g.current_user.lower())
    if conv is None:
        return jsonify({"error": "Conversation not found."}), 404
    return jsonify({"conversation": conv})


@rag_bp.delete("/conversations/<conv_id>")
@auth.login_required
def delete_user_conversation(conv_id: str):
    """Delete a Helping Agent conversation belonging to the current user."""
    csrf_err = _verify_csrf_if_cookie_session()
    if csrf_err is not None:
        return csrf_err
    if not db.delete_rag_conversation(conv_id, g.current_user.lower()):
        return jsonify({"error": "Conversation not found."}), 404
    return jsonify({"deleted": True, "conv_id": conv_id})
