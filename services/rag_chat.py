"""Grounded RAG Q&A service (Helping Agent) for team members and admins."""
from __future__ import annotations

from collections import deque
import gc
import json
import logging
import re
import threading
import time
import uuid

import torch

import config
import db
from services.inference_lock import JobBusyError, acquire_job_lock
from services import rag_index
from utils.device import get_device_and_dtype

logger = logging.getLogger(__name__)

_rate_lock = threading.Lock()
_user_rate_buckets: dict[str, deque[float]] = {}

_llm_lock = threading.Lock()
_llm_tokenizer = None
_llm_model = None
_llm_model_id: str | None = None

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "me", "my", "of", "on",
    "or", "our", "should", "that", "the", "this", "to", "use", "using",
    "we", "what", "when", "where", "which", "who", "why", "with", "you",
}


class RagRateLimitError(RuntimeError):
    """Raised when a user exceeds the per-minute Helping Agent question rate limit."""


def is_llm_loaded() -> bool:
    return _llm_model is not None


def _check_rate_limit(user_key: str) -> None:
    limit = max(1, int(config.RAG_CHAT_RATE_LIMIT))
    now = time.monotonic()
    with _rate_lock:
        bucket = _user_rate_buckets.setdefault(user_key, deque())
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            raise RagRateLimitError("Rate limit reached. Please wait a minute before asking again.")
        bucket.append(now)


def _load_llm_if_configured():
    """Load an explicitly configured and locally cached Hugging Face chat LLM lazily."""
    global _llm_tokenizer, _llm_model, _llm_model_id
    model_id = (config.RAG_LLM_MODEL or "").strip()
    if not model_id:
        return None, None
    if _llm_model is not None and _llm_model_id == model_id:
        return _llm_tokenizer, _llm_model
    with _llm_lock:
        if _llm_model is not None and _llm_model_id == model_id:
            return _llm_tokenizer, _llm_model
        from transformers import AutoModelForCausalLM, AutoTokenizer

        device, dtype, _ = get_device_and_dtype()
        tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
        mdl = AutoModelForCausalLM.from_pretrained(
            model_id,
            torch_dtype=dtype,
            low_cpu_mem_usage=True,
            local_files_only=True,
        )
        mdl.to(device)
        mdl.eval()
        _llm_tokenizer = tok
        _llm_model = mdl
        _llm_model_id = model_id
        logger.info("Loaded RAG LLM=%s on %s", model_id, device)
        return _llm_tokenizer, _llm_model


def _unload_llm() -> None:
    global _llm_tokenizer, _llm_model, _llm_model_id
    with _llm_lock:
        _llm_model = None
        _llm_tokenizer = None
        _llm_model_id = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _generate_with_local_llm(question: str, chunks: list[dict]) -> str | None:
    model_id = (config.RAG_LLM_MODEL or "").strip()
    if not model_id:
        return None

    context_blocks = []
    for idx, ch in enumerate(chunks, start=1):
        loc = f"page {ch['page_number']}" if ch.get("page_number") else "document excerpt"
        context_blocks.append(f"[{idx}] ({ch['document_name']} — {loc})\n{ch['text']}")
    context_text = "\n\n".join(context_blocks)

    with acquire_job_lock(timeout=2.0):
        try:
            tok, mdl = _load_llm_if_configured()
            if tok is None or mdl is None:
                return None
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are the internal Helping Agent. Answer strictly using the provided "
                        "document excerpts. Cite sources inline as [1], [2]. If the excerpts do not "
                        "contain the answer, say so plainly."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Context:\n{context_text}\n\nQuestion: {question}",
                },
            ]
            prompt_text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            inputs = tok(prompt_text, return_tensors="pt", truncation=True, max_length=config.RAG_MAX_CONTEXT_TOKENS)
            device = next(mdl.parameters()).device
            inputs = {k: v.to(device) for k, v in inputs.items()}
            with torch.inference_mode():
                out = mdl.generate(**inputs, max_new_tokens=220, do_sample=False)
            gen_ids = out[0][inputs["input_ids"].shape[1] :]
            return tok.decode(gen_ids, skip_special_tokens=True).strip()
        except torch.cuda.OutOfMemoryError:
            _unload_llm()
            logger.warning("CUDA OOM while running RAG LLM; falling back to grounded extractive answer.")
            return None
        except Exception as exc:
            logger.warning("Local RAG LLM unavailable (%s); falling back to grounded extractive answer.", exc)
            return None


def _synthesize_extractive_answer(question: str, chunks: list[dict]) -> str:
    """Build a clear, grounded answer strictly from retrieved chunk sentences with citations."""
    q_terms = {
        tok for tok in re.findall(r"[a-z0-9]+", question.lower())
        if len(tok) > 1 and tok not in _STOPWORDS
    }
    scored_lines: list[tuple[float, int, str]] = []
    seen_norm: set[str] = set()

    for idx, ch in enumerate(chunks, start=1):
        raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", ch["text"].strip())
        for sent in raw_sentences:
            cleaned = re.sub(r"\s+", " ", sent).strip()
            if len(cleaned) < 18:
                continue
            norm = cleaned.lower()
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            s_terms = set(re.findall(r"[a-z0-9]+", norm))
            overlap = len(q_terms & s_terms) if q_terms else 0
            rank = float(ch["score"]) + overlap * 0.25
            scored_lines.append((rank, idx, cleaned))

    if not scored_lines:
        lines = []
        for idx, ch in enumerate(chunks[:3], start=1):
            snippet = ch["excerpt"]
            lines.append(f"- {snippet} [{idx}]")
        return "Based on the indexed company documents:\n\n" + "\n".join(lines)

    scored_lines.sort(key=lambda item: item[0], reverse=True)
    selected = scored_lines[:4]
    bullets = [f"- {text} [{idx}]" for _, idx, text in selected]
    return "Based on the company knowledge base:\n\n" + "\n".join(bullets)


def _format_member_sources(chunks: list[dict]) -> list[dict]:
    """Return citation records without exposing raw vector scores to members."""
    sources = []
    for idx, ch in enumerate(chunks, start=1):
        sources.append({
            "index": idx,
            "doc_id": ch["doc_id"],
            "document_name": ch["document_name"],
            "page_number": ch["page_number"],
            "excerpt": ch["excerpt"],
        })
    return sources


def answer_question(
    user_key: str,
    question: str,
    conv_id: str | None = None,
) -> dict:
    """Retrieve grounded document chunks, produce a cited answer, and persist chat history."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Please enter a question.")
    if len(clean_q) > config.RAG_MAX_QUESTION_CHARS:
        raise ValueError(f"Question exceeds maximum length of {config.RAG_MAX_QUESTION_CHARS} characters.")

    _check_rate_limit(user_key)

    t0 = time.perf_counter()
    now = int(time.time())

    if conv_id:
        existing_conv = db.get_rag_conversation(conv_id, user_key)
        if existing_conv is None:
            raise LookupError("Conversation not found.")
    else:
        conv_id = f"conv_{uuid.uuid4().hex[:16]}"
        title = clean_q[:60] + ("..." if len(clean_q) > 60 else "")
        db.create_rag_conversation(conv_id=conv_id, user_key=user_key, title=title, created_at=now)

    ready_docs = [d for d in db.list_rag_documents() if d["status"] == "ready"]
    if not ready_docs:
        answer = (
            "No company documents have been indexed yet. Ask an administrator to upload PDF, "
            "DOCX, TXT, or Markdown guides in the Admin RAG Dashboard."
        )
        sources: list[dict] = []
        grounded = False
    else:
        chunks = rag_index.search_chunks(
            clean_q,
            top_k=config.RAG_TOP_K,
            min_score=config.RAG_SIMILARITY_THRESHOLD,
            access_scope="all_members",
        )
        if not chunks:
            answer = (
                "I could not find relevant information in the uploaded company documents to answer "
                "that question. Try rephrasing or ask an admin to add documentation covering this topic."
            )
            sources = []
            grounded = False
        else:
            llm_answer = _generate_with_local_llm(clean_q, chunks)
            answer = llm_answer or _synthesize_extractive_answer(clean_q, chunks)
            sources = _format_member_sources(chunks)
            grounded = True

    db.add_rag_message(
        conv_id=conv_id,
        user_key=user_key,
        role="user",
        content=clean_q,
        sources_json="[]",
        created_at=now,
        title_if_empty=clean_q[:60],
    )
    db.add_rag_message(
        conv_id=conv_id,
        user_key=user_key,
        role="assistant",
        content=answer,
        sources_json=json.dumps(sources),
        created_at=int(time.time()),
    )

    elapsed = round(time.perf_counter() - t0, 3)
    logger.info(
        "RAG answer user_key=%s conv_id=%s grounded=%s sources=%d elapsed=%.3fs",
        user_key,
        conv_id,
        grounded,
        len(sources),
        elapsed,
    )
    return {
        "conv_id": conv_id,
        "question": clean_q,
        "answer": answer,
        "grounded": grounded,
        "sources": sources,
        "elapsed_seconds": elapsed,
    }
