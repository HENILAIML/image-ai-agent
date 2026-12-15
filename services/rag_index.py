"""Thread-safe CPU embedding singleton and atomic FAISS IndexIDMap store for local RAG."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import threading
import time

import numpy as np

import config
import db

logger = logging.getLogger(__name__)

_embed_lock = threading.Lock()
_embed_model = None
_embed_model_name: str | None = None

_index_lock = threading.Lock()
_faiss_index = None
_index_meta: dict | None = None
_faiss_checked = False
_faiss_mod = None


def _get_faiss():
    """Lazily import faiss-cpu, returning None if Windows DLL initialization fails."""
    global _faiss_checked, _faiss_mod
    if _faiss_checked:
        return _faiss_mod
    try:
        import faiss as _mod
        _faiss_mod = _mod
    except (ImportError, OSError) as exc:
        logger.warning("FAISS unavailable (%s); using exact NumPy cosine-similarity fallback.", exc)
        _faiss_mod = None
    _faiss_checked = True
    return _faiss_mod


class _NumpyIDMapIndex:
    """Exact inner-product ID-mapped vector index compatible with faiss.IndexIDMap."""

    def __init__(self, dim: int = 384):
        self.d = int(dim)
        self._ids = np.zeros((0,), dtype=np.int64)
        self._vecs = np.zeros((0, self.d), dtype=np.float32)

    @property
    def ntotal(self) -> int:
        return int(self._ids.shape[0])

    def add_with_ids(self, vecs: np.ndarray, ids: np.ndarray) -> None:
        v = np.asarray(vecs, dtype=np.float32)
        i = np.asarray(ids, dtype=np.int64)
        if v.size == 0:
            return
        self._vecs = np.vstack([self._vecs, v]) if self._vecs.size else v.copy()
        self._ids = np.concatenate([self._ids, i]) if self._ids.size else i.copy()

    def remove_ids(self, ids: np.ndarray) -> int:
        if self._ids.size == 0:
            return 0
        rem = set(np.asarray(ids, dtype=np.int64).tolist())
        keep_mask = np.array([int(x) not in rem for x in self._ids.tolist()], dtype=bool)
        removed = int(self._ids.shape[0] - int(np.sum(keep_mask)))
        self._ids = self._ids[keep_mask]
        self._vecs = self._vecs[keep_mask]
        return removed

    def search(self, q_vec: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
        q = np.asarray(q_vec, dtype=np.float32)
        if q.ndim == 1:
            q = q.reshape(1, -1)
        if self.ntotal == 0:
            return np.full((q.shape[0], k), -1.0, dtype=np.float32), np.full((q.shape[0], k), -1, dtype=np.int64)
        scores_all = q @ self._vecs.T
        n = min(int(k), self.ntotal)
        out_scores = np.full((q.shape[0], n), -1.0, dtype=np.float32)
        out_ids = np.full((q.shape[0], n), -1, dtype=np.int64)
        for r in range(q.shape[0]):
            order = np.argsort(-scores_all[r])[:n]
            out_scores[r] = scores_all[r, order]
            out_ids[r] = self._ids[order]
        return out_scores, out_ids

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(".npz.tmp")
        with open(tmp, "wb") as fh:
            np.savez(fh, dim=np.array([self.d], dtype=np.int64), ids=self._ids, vecs=self._vecs)
        _atomic_replace(tmp, path)

    @classmethod
    def load(cls, path: Path) -> "_NumpyIDMapIndex":
        with np.load(path, allow_pickle=False) as data:
            dim = int(data["dim"][0])
            obj = cls(dim)
            obj._ids = np.asarray(data["ids"], dtype=np.int64)
            obj._vecs = np.asarray(data["vecs"], dtype=np.float32)
            return obj


class EmbeddingMismatchError(RuntimeError):
    """Raised when the stored FAISS index was built with a different embedding model."""


def is_embedding_loaded() -> bool:
    """Return True if the embedding model is currently resident in memory."""
    return _embed_model is not None


def _index_paths() -> tuple[Path, Path]:
    base = config.get_rag_index_dir()
    return base / "index.faiss", base / "meta.json"


def _atomic_replace(tmp_path: Path, target_path: Path) -> None:
    """Windows-safe atomic replacement with brief retry on transient PermissionError."""
    for attempt in range(5):
        try:
            os.replace(str(tmp_path), str(target_path))
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def _load_embedding_model():
    global _embed_model, _embed_model_name
    target_model = config.RAG_EMBEDDING_MODEL
    if _embed_model is not None and _embed_model_name == target_model:
        return _embed_model
    with _embed_lock:
        if _embed_model is not None and _embed_model_name == target_model:
            return _embed_model
        from sentence_transformers import SentenceTransformer

        t0 = time.perf_counter()
        model = SentenceTransformer(target_model, device="cpu", local_files_only=True)
        _embed_model = model
        _embed_model_name = target_model
        logger.info("Loaded RAG embedding model=%s on cpu in %.2fs", target_model, time.perf_counter() - t0)
        return _embed_model


def get_tokenizer():
    """Return the tokenizer attached to the cached embedding model."""
    model = _load_embedding_model()
    return model.tokenizer


def embed_texts(texts: list[str]) -> np.ndarray:
    """Encode texts into L2-normalized float32 embeddings on CPU."""
    if not texts:
        return np.zeros((0, 384), dtype=np.float32)
    model = _load_embedding_model()
    vecs = model.encode(
        texts,
        batch_size=32,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return np.asarray(vecs, dtype=np.float32)


def _read_meta_file() -> dict | None:
    _, meta_path = _index_paths()
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _new_empty_index(dim: int = 384):
    faiss = _get_faiss()
    if faiss is not None:
        return faiss.IndexIDMap(faiss.IndexFlatIP(dim))
    return _NumpyIDMapIndex(dim)


def _ensure_index_loaded_locked():
    """Load or initialize the persistent vector index inside _index_lock."""
    global _faiss_index, _index_meta

    idx_path, _ = _index_paths()
    npz_path = idx_path.with_suffix(".npz")
    meta = _read_meta_file()
    faiss = _get_faiss()

    if meta is not None:
        stored_model = meta.get("embedding_model")
        if stored_model and stored_model != config.RAG_EMBEDDING_MODEL:
            raise EmbeddingMismatchError(
                f"Stored RAG index uses '{stored_model}', configured model is '{config.RAG_EMBEDDING_MODEL}'. "
                "Rebuild embeddings from the Admin RAG Dashboard."
            )
        if _faiss_index is None:
            if faiss is not None and idx_path.is_file():
                _faiss_index = faiss.read_index(str(idx_path))
            elif npz_path.is_file():
                _faiss_index = _NumpyIDMapIndex.load(npz_path)
        if _faiss_index is not None:
            _index_meta = meta
            return _faiss_index, _index_meta

    if _faiss_index is None:
        _faiss_index = _new_empty_index(384)
    _index_meta = {
        "embedding_model": config.RAG_EMBEDDING_MODEL,
        "dim": int(_faiss_index.d),
        "updated_at": int(time.time()),
    }
    return _faiss_index, _index_meta


def _persist_index_locked(idx, meta: dict) -> None:
    idx_path, meta_path = _index_paths()
    idx_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_meta = meta_path.with_suffix(".json.tmp")
    if isinstance(idx, _NumpyIDMapIndex):
        idx.save(idx_path.with_suffix(".npz"))
    else:
        faiss = _get_faiss()
        tmp_idx = idx_path.with_suffix(".faiss.tmp")
        faiss.write_index(idx, str(tmp_idx))
        _atomic_replace(tmp_idx, idx_path)
    tmp_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _atomic_replace(tmp_meta, meta_path)


def reset_index_cache() -> None:
    """Clear in-memory FAISS handle (used in isolated tests when storage path changes)."""
    global _faiss_index, _index_meta
    with _index_lock:
        _faiss_index = None
        _index_meta = None


def add_vectors(vector_ids: list[int], texts: list[str]) -> None:
    """Compute embeddings and atomically add vector_ids to the persistent FAISS index."""
    if not vector_ids:
        return
    if len(vector_ids) != len(texts):
        raise ValueError("vector_ids and texts lengths must match.")
    vecs = embed_texts(texts)
    ids_arr = np.asarray(vector_ids, dtype=np.int64)
    with _index_lock:
        idx, meta = _ensure_index_loaded_locked()
        if vecs.shape[1] != idx.d:
            raise EmbeddingMismatchError(f"Embedding dimension {vecs.shape[1]} != index dimension {idx.d}.")
        idx.add_with_ids(vecs, ids_arr)
        meta["embedding_model"] = config.RAG_EMBEDDING_MODEL
        meta["dim"] = int(idx.d)
        meta["updated_at"] = int(time.time())
        _persist_index_locked(idx, meta)


def remove_vectors(vector_ids: list[int]) -> int:
    """Remove vector IDs from FAISS and persist atomically."""
    if not vector_ids:
        return 0
    ids_arr = np.asarray([int(v) for v in vector_ids], dtype=np.int64)
    with _index_lock:
        idx, meta = _ensure_index_loaded_locked()
        if idx.ntotal == 0:
            return 0
        removed = int(idx.remove_ids(ids_arr))
        meta["updated_at"] = int(time.time())
        _persist_index_locked(idx, meta)
        return removed


def rebuild_from_db() -> dict:
    """Rebuild the FAISS index from all active chunks stored in the database."""
    global _faiss_index, _index_meta
    chunks = db.list_all_active_rag_chunks()
    texts = [c["text"] for c in chunks]
    ids = [int(c["vector_id"]) for c in chunks]
    vecs = embed_texts(texts) if texts else np.zeros((0, 384), dtype=np.float32)
    dim = int(vecs.shape[1]) if vecs.size else 384

    with _index_lock:
        fresh = _new_empty_index(dim)
        if ids:
            fresh.add_with_ids(vecs, np.asarray(ids, dtype=np.int64))
        meta = {
            "embedding_model": config.RAG_EMBEDDING_MODEL,
            "dim": dim,
            "updated_at": int(time.time()),
        }
        _faiss_index = fresh
        _index_meta = meta
        _persist_index_locked(fresh, meta)
    return {"rebuilt_chunks": len(ids), "embedding_model": config.RAG_EMBEDDING_MODEL, "dim": dim}


def get_index_status() -> dict:
    """Return lightweight index consistency metrics without loading the embedding model."""
    db_active_chunks = db.count_active_rag_chunks()
    meta = _read_meta_file()
    idx_path, _ = _index_paths()
    npz_path = idx_path.with_suffix(".npz")
    vector_count = 0
    if _faiss_index is not None:
        vector_count = int(_faiss_index.ntotal)
    elif idx_path.is_file():
        faiss = _get_faiss()
        if faiss is not None:
            try:
                vector_count = int(faiss.read_index(str(idx_path)).ntotal)
            except Exception:
                vector_count = -1
    elif npz_path.is_file():
        try:
            vector_count = _NumpyIDMapIndex.load(npz_path).ntotal
        except Exception:
            vector_count = -1

    stored_model = (meta or {}).get("embedding_model") or config.RAG_EMBEDDING_MODEL
    mismatch = bool(meta and meta.get("embedding_model") and meta.get("embedding_model") != config.RAG_EMBEDDING_MODEL)
    in_sync = (vector_count == db_active_chunks) and not mismatch
    return {
        "embedding_model": config.RAG_EMBEDDING_MODEL,
        "stored_embedding_model": stored_model,
        "embedding_loaded": is_embedding_loaded(),
        "vector_count": vector_count,
        "db_active_chunks": db_active_chunks,
        "in_sync": in_sync,
        "model_mismatch": mismatch,
        "updated_at": (meta or {}).get("updated_at"),
    }


def search_chunks(
    query: str,
    top_k: int | None = None,
    min_score: float | None = None,
    access_scope: str | None = "all_members",
) -> list[dict]:
    """Embed query on CPU and return top matching active chunks above similarity threshold."""
    clean_query = (query or "").strip()
    if not clean_query:
        return []
    k = max(1, int(top_k or config.RAG_TOP_K))
    threshold = float(config.RAG_SIMILARITY_THRESHOLD if min_score is None else min_score)

    q_vec = embed_texts([clean_query])
    with _index_lock:
        idx, _ = _ensure_index_loaded_locked()
        if idx.ntotal == 0:
            return []
        fetch_k = min(max(k * 3, k), int(idx.ntotal))
        scores, ids = idx.search(q_vec, fetch_k)

    raw_pairs: list[tuple[int, float]] = []
    for vid, score in zip(ids[0].tolist(), scores[0].tolist()):
        if vid < 0:
            continue
        if float(score) < threshold:
            continue
        raw_pairs.append((int(vid), float(score)))

    if not raw_pairs:
        return []

    chunk_map = {c["vector_id"]: c for c in db.get_active_rag_chunks_by_ids([vid for vid, _ in raw_pairs])}
    results: list[dict] = []
    for vid, score in raw_pairs:
        chunk = chunk_map.get(vid)
        if chunk is None:
            continue
        if access_scope and chunk.get("access_scope") not in (access_scope, "all_members", "public"):
            continue
        excerpt = chunk["text"].strip().replace("\n", " ")
        if len(excerpt) > 280:
            excerpt = excerpt[:277].rstrip() + "..."
        results.append({
            "vector_id": vid,
            "doc_id": chunk["doc_id"],
            "document_name": chunk["document_name"],
            "chunk_index": chunk["chunk_index"],
            "page_number": chunk["page_number"],
            "excerpt": excerpt,
            "text": chunk["text"],
            "score": round(score, 4),
        })
        if len(results) >= k:
            break
    return results
