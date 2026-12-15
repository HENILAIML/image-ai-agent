"""Database layer supporting MongoDB Atlas (when configured) and SQLAlchemy (SQLite / AWS RDS)."""
from contextlib import contextmanager
import threading

import certifi
from sqlalchemy import Boolean, Float, Integer, String, Text, create_engine, delete, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

import config

_db_lock = threading.Lock()
_sql_engine = None
_SessionFactory = None
_active_sql_url = None

_mongo_client = None
_mongo_db = None
_active_mongo_uri = None


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auth_provider: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    google_sub: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)


class ImageRecord(Base):
    __tablename__ = "images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    user_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    reference_image_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    strength: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class PromptHistory(Base):
    __tablename__ = "prompt_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class RagDocument(Base):
    __tablename__ = "rag_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    uploader_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    access_scope: Mapped[str] = mapped_column(String(64), default="all_members", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    updated_at: Mapped[int] = mapped_column(Integer, nullable=False)


class RagChunk(Base):
    __tablename__ = "rag_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    doc_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    access_scope: Mapped[str] = mapped_column(String(64), default="all_members", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)


class RagConversation(Base):
    __tablename__ = "rag_conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conv_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    user_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="New Help Session", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class RagMessage(Base):
    __tablename__ = "rag_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conv_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    user_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


def _create_sql_engine(url: str):
    kwargs = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def _init_mongo(uri: str) -> None:
    global _mongo_client, _mongo_db, _active_mongo_uri
    from pymongo import ASCENDING, DESCENDING, MongoClient

    with _db_lock:
        if _mongo_db is not None and _active_mongo_uri == uri:
            return
        if _mongo_client is not None:
            _mongo_client.close()
        kwargs = {"serverSelectionTimeoutMS": 5000}
        if uri.startswith("mongodb+srv://") or "tls=true" in uri.lower() or "ssl=true" in uri.lower():
            kwargs["tlsCAFile"] = certifi.where()
        _mongo_client = MongoClient(uri, **kwargs)
        db_name = (config.MONGODB_DB_NAME or "multimind").strip() or "multimind"
        try:
            default_db = _mongo_client.get_default_database()
            if default_db is not None and default_db.name:
                db_name = default_db.name
        except Exception:
            pass
        _mongo_db = _mongo_client[db_name]
        _mongo_db.users.create_index([("username_key", ASCENDING)], unique=True)
        _mongo_db.users.create_index([("email", ASCENDING)], unique=True, sparse=True)
        _mongo_db.users.create_index([("google_sub", ASCENDING)], unique=True, sparse=True)
        _mongo_db.images.create_index([("filename", ASCENDING)], unique=True)
        _mongo_db.images.create_index([("user_key", ASCENDING), ("created_at", DESCENDING)])
        _mongo_db.prompt_history.create_index([("user_key", ASCENDING), ("created_at", DESCENDING)])
        _mongo_db.rag_documents.create_index([("doc_id", ASCENDING)], unique=True)
        _mongo_db.rag_documents.create_index([("sha256", ASCENDING)])
        _mongo_db.rag_chunks.create_index([("vector_id", ASCENDING)], unique=True)
        _mongo_db.rag_chunks.create_index([("doc_id", ASCENDING), ("state", ASCENDING)])
        _mongo_db.rag_conversations.create_index([("conv_id", ASCENDING)], unique=True)
        _mongo_db.rag_conversations.create_index([("user_key", ASCENDING), ("updated_at", DESCENDING)])
        _mongo_db.rag_messages.create_index([("conv_id", ASCENDING), ("created_at", ASCENDING)])
        _active_mongo_uri = uri


def _ensure_image_columns(engine) -> None:
    """Safely add new optional metadata columns to existing SQLite/SQL tables."""
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            img_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(images)")).fetchall()}
            if "reference_image_id" not in img_cols:
                conn.execute(text("ALTER TABLE images ADD COLUMN reference_image_id VARCHAR(64) NOT NULL DEFAULT ''"))
            if "strength" not in img_cols:
                conn.execute(text("ALTER TABLE images ADD COLUMN strength FLOAT"))
            user_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()}
            if "is_admin" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0"))


def _init_sql(database_url: str) -> None:
    global _sql_engine, _SessionFactory, _active_sql_url
    with _db_lock:
        if _sql_engine is not None and _active_sql_url == database_url:
            return
        if _sql_engine is not None:
            _sql_engine.dispose()
        _sql_engine = _create_sql_engine(database_url)
        Base.metadata.create_all(_sql_engine)
        _ensure_image_columns(_sql_engine)
        _SessionFactory = sessionmaker(bind=_sql_engine, autoflush=False, expire_on_commit=False)
        _active_sql_url = database_url


def backend_name() -> str:
    """Return active database backend ('mongodb' or 'sql')."""
    return "mongodb" if config.resolve_mongodb_uri() else "sql"


def init_db(database_url: str | None = None) -> None:
    """Initialize active database backend (MongoDB Atlas if URI configured, else SQL)."""
    mongo_uri = config.resolve_mongodb_uri()
    if mongo_uri:
        _init_mongo(mongo_uri)
        return
    _init_sql(database_url or config.DATABASE_URL)


def reset_db() -> None:
    """Dispose active connections (used between isolated tests)."""
    global _sql_engine, _SessionFactory, _active_sql_url, _mongo_client, _mongo_db, _active_mongo_uri
    with _db_lock:
        if _sql_engine is not None:
            _sql_engine.dispose()
        _sql_engine = None
        _SessionFactory = None
        _active_sql_url = None
        if _mongo_client is not None:
            _mongo_client.close()
        _mongo_client = None
        _mongo_db = None
        _active_mongo_uri = None


def _get_mongo_db():
    uri = config.resolve_mongodb_uri()
    if _mongo_db is None or _active_mongo_uri != uri:
        _init_mongo(uri)
    return _mongo_db


@contextmanager
def session_scope():
    """Provide a transactional SQLAlchemy session."""
    if _SessionFactory is None or _active_sql_url != config.DATABASE_URL:
        _init_sql(config.DATABASE_URL)
    db_sess = _SessionFactory()
    try:
        yield db_sess
        db_sess.commit()
    except Exception:
        db_sess.rollback()
        raise
    finally:
        db_sess.close()


def check_db_health() -> bool:
    """Verify database connectivity for /health checks."""
    try:
        if backend_name() == "mongodb":
            _get_mongo_db().command("ping")
            return True
        with session_scope() as s:
            s.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


# ---------------- USER OPERATIONS ----------------

def _user_doc_to_dict(doc) -> dict | None:
    if doc is None:
        return None
    if isinstance(doc, dict):
        return {
            "username_key": doc["username_key"],
            "username": doc["username"],
            "email": doc.get("email"),
            "password_hash": doc.get("password_hash"),
            "auth_provider": doc.get("auth_provider", "local"),
            "google_sub": doc.get("google_sub"),
            "is_admin": bool(doc.get("is_admin", False)),
            "created_at": doc.get("created_at", 0),
        }
    return {
        "username_key": doc.username_key,
        "username": doc.username,
        "email": doc.email,
        "password_hash": doc.password_hash,
        "auth_provider": doc.auth_provider,
        "google_sub": doc.google_sub,
        "is_admin": bool(getattr(doc, "is_admin", False)),
        "created_at": doc.created_at,
    }


def has_any_users() -> bool:
    if backend_name() == "mongodb":
        return _get_mongo_db().users.find_one({}, {"_id": 1}) is not None
    with session_scope() as s:
        return s.execute(select(User.id).limit(1)).scalar_one_or_none() is not None


def get_user_by_username(username_key: str) -> dict | None:
    if backend_name() == "mongodb":
        return _user_doc_to_dict(_get_mongo_db().users.find_one({"username_key": username_key}))
    with session_scope() as s:
        return _user_doc_to_dict(s.execute(select(User).where(User.username_key == username_key)).scalar_one_or_none())


def get_user_by_google_sub(sub: str) -> dict | None:
    if backend_name() == "mongodb":
        return _user_doc_to_dict(_get_mongo_db().users.find_one({"google_sub": sub}))
    with session_scope() as s:
        return _user_doc_to_dict(s.execute(select(User).where(User.google_sub == sub)).scalar_one_or_none())


def get_user_by_email(email: str) -> dict | None:
    if backend_name() == "mongodb":
        return _user_doc_to_dict(_get_mongo_db().users.find_one({"email": email}))
    with session_scope() as s:
        return _user_doc_to_dict(s.execute(select(User).where(User.email == email)).scalar_one_or_none())


def create_user(
    username_key: str,
    username: str,
    password_hash: str | None = None,
    email: str | None = None,
    auth_provider: str = "local",
    google_sub: str | None = None,
    created_at: int = 0,
    is_admin: bool = False,
) -> None:
    if backend_name() == "mongodb":
        doc = {
            "username_key": username_key,
            "username": username,
            "password_hash": password_hash,
            "auth_provider": auth_provider,
            "is_admin": bool(is_admin),
            "created_at": created_at,
        }
        if email:
            doc["email"] = email
        if google_sub:
            doc["google_sub"] = google_sub
        _get_mongo_db().users.insert_one(doc)
        return

    with session_scope() as s:
        s.add(User(
            username_key=username_key,
            username=username,
            email=email,
            password_hash=password_hash,
            auth_provider=auth_provider,
            google_sub=google_sub,
            is_admin=bool(is_admin),
            created_at=created_at,
        ))


def set_user_admin(username_key: str, is_admin: bool, password_hash: str | None = None) -> None:
    """Server-side helper to grant/revoke admin flag (and optionally update password)."""
    if backend_name() == "mongodb":
        upd = {"is_admin": bool(is_admin)}
        if password_hash is not None:
            upd["password_hash"] = password_hash
        _get_mongo_db().users.update_one({"username_key": username_key}, {"$set": upd})
        return
    with session_scope() as s:
        user = s.execute(select(User).where(User.username_key == username_key)).scalar_one_or_none()
        if user is not None:
            user.is_admin = bool(is_admin)
            if password_hash is not None:
                user.password_hash = password_hash


def link_google_sub(username_key: str, google_sub: str) -> None:
    if backend_name() == "mongodb":
        _get_mongo_db().users.update_one({"username_key": username_key}, {"$set": {"google_sub": google_sub}})
        return
    with session_scope() as s:
        user = s.execute(select(User).where(User.username_key == username_key)).scalar_one_or_none()
        if user is not None:
            user.google_sub = google_sub


# ---------------- IMAGE & PROMPT OPERATIONS ----------------

def save_image_and_prompt(record: dict, prompt_limit: int) -> None:
    limit = max(1, prompt_limit)
    user_key = record["user_key"]

    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        mdb.images.insert_one({
            "filename": record["file"],
            "user_key": user_key,
            "prompt": record["prompt"],
            "user_prompt": record["user_prompt"],
            "image_prompt": record["image_prompt"],
            "mode": record["mode"],
            "reference_image_id": record.get("reference_image_id", ""),
            "strength": record.get("strength"),
            "width": record["width"],
            "height": record["height"],
            "seed": record["seed"],
            "created_at": record["time"],
        })
        mdb.prompt_history.insert_one({
            "user_key": user_key,
            "prompt": record["prompt"],
            "filename": record["file"],
            "created_at": record["time"],
        })
        keep_docs = list(
            mdb.prompt_history.find({"user_key": user_key}, {"_id": 1})
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        keep_ids = [d["_id"] for d in keep_docs]
        if keep_ids:
            mdb.prompt_history.delete_many({"user_key": user_key, "_id": {"$nin": keep_ids}})
        return

    with session_scope() as s:
        s.add(ImageRecord(
            filename=record["file"],
            user_key=user_key,
            prompt=record["prompt"],
            user_prompt=record["user_prompt"],
            image_prompt=record["image_prompt"],
            mode=record["mode"],
            reference_image_id=record.get("reference_image_id", ""),
            strength=record.get("strength"),
            width=record["width"],
            height=record["height"],
            seed=record["seed"],
            created_at=record["time"],
        ))
        s.add(PromptHistory(
            user_key=user_key,
            prompt=record["prompt"],
            filename=record["file"],
            created_at=record["time"],
        ))
        s.flush()
        keep_ids = s.execute(
            select(PromptHistory.id)
            .where(PromptHistory.user_key == user_key)
            .order_by(PromptHistory.created_at.desc(), PromptHistory.id.desc())
            .limit(limit)
        ).scalars().all()
        if keep_ids:
            s.execute(
                delete(PromptHistory)
                .where(PromptHistory.user_key == user_key)
                .where(PromptHistory.id.notin_(keep_ids))
            )


def list_images(user_key: str | None = None, limit: int = 100) -> list[dict]:
    if backend_name() == "mongodb":
        query = {"user_key": user_key} if user_key is not None else {}
        docs = list(
            _get_mongo_db().images.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        return [{
            "filename": d["filename"],
            "prompt": d["prompt"],
            "user_prompt": d.get("user_prompt", ""),
            "image_prompt": d.get("image_prompt", ""),
            "mode": d.get("mode", "text"),
            "reference_image_id": d.get("reference_image_id", ""),
            "strength": d.get("strength"),
            "width": d["width"],
            "height": d["height"],
            "seed": d["seed"],
            "created_at": d["created_at"],
            "user_key": d["user_key"],
        } for d in docs]

    stmt = select(ImageRecord).order_by(ImageRecord.created_at.desc(), ImageRecord.id.desc()).limit(limit)
    if user_key is not None:
        stmt = (
            select(ImageRecord)
            .where(ImageRecord.user_key == user_key)
            .order_by(ImageRecord.created_at.desc(), ImageRecord.id.desc())
            .limit(limit)
        )
    with session_scope() as s:
        rows = s.execute(stmt).scalars().all()
    return [{
        "filename": r.filename,
        "prompt": r.prompt,
        "user_prompt": r.user_prompt,
        "image_prompt": r.image_prompt,
        "mode": r.mode,
        "reference_image_id": r.reference_image_id,
        "strength": r.strength,
        "width": r.width,
        "height": r.height,
        "seed": r.seed,
        "created_at": r.created_at,
        "user_key": r.user_key,
    } for r in rows]


def list_prompts(user_key: str, limit: int = 20) -> list[dict]:
    if backend_name() == "mongodb":
        docs = list(
            _get_mongo_db().prompt_history.find({"user_key": user_key})
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        return [{
            "prompt": d["prompt"],
            "filename": d.get("filename", ""),
            "created_at": d.get("created_at", 0),
        } for d in docs]

    with session_scope() as s:
        rows = s.execute(
            select(PromptHistory)
            .where(PromptHistory.user_key == user_key)
            .order_by(PromptHistory.created_at.desc(), PromptHistory.id.desc())
            .limit(limit)
        ).scalars().all()
    return [{
        "prompt": r.prompt,
        "filename": r.filename,
        "created_at": r.created_at,
    } for r in rows]


def image_owned_by(filename: str, user_key: str) -> bool:
    if backend_name() == "mongodb":
        return _get_mongo_db().images.find_one({"filename": filename, "user_key": user_key}, {"_id": 1}) is not None
    with session_scope() as s:
        row = s.execute(
            select(ImageRecord.id)
            .where(ImageRecord.filename == filename)
            .where(ImageRecord.user_key == user_key)
        ).scalar_one_or_none()
    return row is not None


def delete_image_record(filename: str, user_key: str) -> bool:
    if backend_name() == "mongodb":
        res = _get_mongo_db().images.delete_one({"filename": filename, "user_key": user_key})
        return res.deleted_count > 0
    with session_scope() as s:
        res = s.execute(
            delete(ImageRecord)
            .where(ImageRecord.filename == filename)
            .where(ImageRecord.user_key == user_key)
        )
        return res.rowcount > 0


# ---------------- RAG KNOWLEDGE BASE OPERATIONS ----------------

def _rag_doc_to_dict(doc) -> dict | None:
    if doc is None:
        return None
    if isinstance(doc, dict):
        return {
            "doc_id": doc["doc_id"],
            "filename": doc["filename"],
            "stored_filename": doc["stored_filename"],
            "file_ext": doc["file_ext"],
            "file_size": int(doc.get("file_size", 0)),
            "sha256": doc.get("sha256", ""),
            "uploader_key": doc.get("uploader_key", ""),
            "status": doc.get("status", "queued"),
            "total_pages": int(doc.get("total_pages", 0)),
            "total_chunks": int(doc.get("total_chunks", 0)),
            "access_scope": doc.get("access_scope", "all_members"),
            "error_message": doc.get("error_message", ""),
            "created_at": int(doc.get("created_at", 0)),
            "updated_at": int(doc.get("updated_at", 0)),
        }
    return {
        "doc_id": doc.doc_id,
        "filename": doc.filename,
        "stored_filename": doc.stored_filename,
        "file_ext": doc.file_ext,
        "file_size": int(doc.file_size),
        "sha256": doc.sha256,
        "uploader_key": doc.uploader_key,
        "status": doc.status,
        "total_pages": int(doc.total_pages),
        "total_chunks": int(doc.total_chunks),
        "access_scope": doc.access_scope,
        "error_message": doc.error_message or "",
        "created_at": int(doc.created_at),
        "updated_at": int(doc.updated_at),
    }


def _rag_chunk_to_dict(chunk) -> dict:
    if isinstance(chunk, dict):
        return {
            "vector_id": int(chunk["vector_id"]),
            "doc_id": chunk["doc_id"],
            "document_name": chunk["document_name"],
            "chunk_index": int(chunk["chunk_index"]),
            "page_number": chunk.get("page_number"),
            "text": chunk["text"],
            "embedding_model": chunk.get("embedding_model", ""),
            "doc_hash": chunk.get("doc_hash", ""),
            "access_scope": chunk.get("access_scope", "all_members"),
            "state": chunk.get("state", "pending"),
            "created_at": int(chunk.get("created_at", 0)),
        }
    return {
        "vector_id": int(chunk.id),
        "doc_id": chunk.doc_id,
        "document_name": chunk.document_name,
        "chunk_index": int(chunk.chunk_index),
        "page_number": chunk.page_number,
        "text": chunk.text,
        "embedding_model": chunk.embedding_model,
        "doc_hash": chunk.doc_hash,
        "access_scope": chunk.access_scope,
        "state": chunk.state,
        "created_at": int(chunk.created_at),
    }


def create_rag_document(
    doc_id: str,
    filename: str,
    stored_filename: str,
    file_ext: str,
    file_size: int,
    sha256: str,
    uploader_key: str,
    created_at: int,
    status: str = "queued",
    access_scope: str = "all_members",
) -> dict:
    payload = {
        "doc_id": doc_id,
        "filename": filename,
        "stored_filename": stored_filename,
        "file_ext": file_ext,
        "file_size": int(file_size),
        "sha256": sha256,
        "uploader_key": uploader_key,
        "status": status,
        "total_pages": 0,
        "total_chunks": 0,
        "access_scope": access_scope,
        "error_message": "",
        "created_at": int(created_at),
        "updated_at": int(created_at),
    }
    if backend_name() == "mongodb":
        _get_mongo_db().rag_documents.insert_one(dict(payload))
        return payload
    with session_scope() as s:
        s.add(RagDocument(**payload))
    return payload


def get_rag_document(doc_id: str) -> dict | None:
    if backend_name() == "mongodb":
        return _rag_doc_to_dict(_get_mongo_db().rag_documents.find_one({"doc_id": doc_id}))
    with session_scope() as s:
        return _rag_doc_to_dict(s.execute(select(RagDocument).where(RagDocument.doc_id == doc_id)).scalar_one_or_none())


def get_rag_document_by_hash(sha256: str) -> dict | None:
    if backend_name() == "mongodb":
        return _rag_doc_to_dict(
            _get_mongo_db().rag_documents.find_one({"sha256": sha256, "status": {"$ne": "failed"}})
        )
    with session_scope() as s:
        row = s.execute(
            select(RagDocument)
            .where(RagDocument.sha256 == sha256)
            .where(RagDocument.status != "failed")
            .limit(1)
        ).scalar_one_or_none()
        return _rag_doc_to_dict(row)


def list_rag_documents() -> list[dict]:
    if backend_name() == "mongodb":
        from pymongo import DESCENDING
        cursor = _get_mongo_db().rag_documents.find({}).sort("created_at", DESCENDING)
        return [_rag_doc_to_dict(d) for d in cursor]
    with session_scope() as s:
        rows = s.execute(select(RagDocument).order_by(RagDocument.created_at.desc(), RagDocument.id.desc())).scalars().all()
        return [_rag_doc_to_dict(r) for r in rows]


def update_rag_document(doc_id: str, **fields) -> None:
    if not fields:
        return
    if backend_name() == "mongodb":
        _get_mongo_db().rag_documents.update_one({"doc_id": doc_id}, {"$set": fields})
        return
    with session_scope() as s:
        row = s.execute(select(RagDocument).where(RagDocument.doc_id == doc_id)).scalar_one_or_none()
        if row is not None:
            for key, val in fields.items():
                setattr(row, key, val)


def insert_rag_chunks(chunks: list[dict]) -> list[int]:
    """Insert pending RAG chunks and return their assigned integer vector IDs."""
    if not chunks:
        return []
    if backend_name() == "mongodb":
        from pymongo import ReturnDocument
        mdb = _get_mongo_db()
        counter = mdb.counters.find_one_and_update(
            {"_id": "rag_chunk_id"},
            {"$inc": {"seq": len(chunks)}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        end_id = int(counter["seq"])
        start_id = end_id - len(chunks) + 1
        docs = []
        vids: list[int] = []
        for idx, ch in enumerate(chunks):
            vid = start_id + idx
            vids.append(vid)
            docs.append({
                "vector_id": vid,
                "doc_id": ch["doc_id"],
                "document_name": ch["document_name"],
                "chunk_index": int(ch["chunk_index"]),
                "page_number": ch.get("page_number"),
                "text": ch["text"],
                "embedding_model": ch["embedding_model"],
                "doc_hash": ch["doc_hash"],
                "access_scope": ch.get("access_scope", "all_members"),
                "state": ch.get("state", "pending"),
                "created_at": int(ch["created_at"]),
            })
        mdb.rag_chunks.insert_many(docs)
        return vids

    with session_scope() as s:
        objs = [
            RagChunk(
                doc_id=ch["doc_id"],
                document_name=ch["document_name"],
                chunk_index=int(ch["chunk_index"]),
                page_number=ch.get("page_number"),
                text=ch["text"],
                embedding_model=ch["embedding_model"],
                doc_hash=ch["doc_hash"],
                access_scope=ch.get("access_scope", "all_members"),
                state=ch.get("state", "pending"),
                created_at=int(ch["created_at"]),
            )
            for ch in chunks
        ]
        s.add_all(objs)
        s.flush()
        return [int(o.id) for o in objs]


def promote_rag_chunks(doc_id: str, new_vector_ids: list[int]) -> list[int]:
    """Activate new_vector_ids for doc_id and deactivate prior active chunks, returning deactivated IDs."""
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        old_rows = list(mdb.rag_chunks.find({"doc_id": doc_id, "state": "active"}, {"vector_id": 1}))
        old_ids = [int(r["vector_id"]) for r in old_rows if int(r["vector_id"]) not in new_vector_ids]
        if old_ids:
            mdb.rag_chunks.update_many(
                {"doc_id": doc_id, "vector_id": {"$in": old_ids}},
                {"$set": {"state": "inactive"}},
            )
        if new_vector_ids:
            mdb.rag_chunks.update_many(
                {"doc_id": doc_id, "vector_id": {"$in": [int(v) for v in new_vector_ids]}},
                {"$set": {"state": "active"}},
            )
        return old_ids

    with session_scope() as s:
        old_rows = s.execute(
            select(RagChunk.id)
            .where(RagChunk.doc_id == doc_id)
            .where(RagChunk.state == "active")
        ).scalars().all()
        new_set = {int(v) for v in new_vector_ids}
        old_ids = [int(rid) for rid in old_rows if int(rid) not in new_set]
        if old_ids:
            for row in s.execute(select(RagChunk).where(RagChunk.id.in_(old_ids))).scalars().all():
                row.state = "inactive"
        if new_set:
            for row in s.execute(select(RagChunk).where(RagChunk.id.in_(list(new_set)))).scalars().all():
                row.state = "active"
        return old_ids


def mark_rag_chunks_state(doc_id: str, state: str, from_state: str | None = None) -> list[int]:
    """Update state for chunks of doc_id and return affected vector IDs."""
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        q: dict = {"doc_id": doc_id}
        if from_state is not None:
            q["state"] = from_state
        vids = [int(r["vector_id"]) for r in mdb.rag_chunks.find(q, {"vector_id": 1})]
        if vids:
            mdb.rag_chunks.update_many(q, {"$set": {"state": state}})
        return vids

    with session_scope() as s:
        stmt = select(RagChunk).where(RagChunk.doc_id == doc_id)
        if from_state is not None:
            stmt = stmt.where(RagChunk.state == from_state)
        rows = s.execute(stmt).scalars().all()
        vids = [int(r.id) for r in rows]
        for r in rows:
            r.state = state
        return vids


def delete_rag_document_records(doc_id: str) -> tuple[bool, list[int]]:
    """Delete a RAG document and all of its chunks; returns (deleted, chunk_vector_ids)."""
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        vids = [int(r["vector_id"]) for r in mdb.rag_chunks.find({"doc_id": doc_id}, {"vector_id": 1})]
        mdb.rag_chunks.delete_many({"doc_id": doc_id})
        res = mdb.rag_documents.delete_one({"doc_id": doc_id})
        return res.deleted_count > 0, vids

    with session_scope() as s:
        vids = [int(rid) for rid in s.execute(select(RagChunk.id).where(RagChunk.doc_id == doc_id)).scalars().all()]
        s.execute(delete(RagChunk).where(RagChunk.doc_id == doc_id))
        res = s.execute(delete(RagDocument).where(RagDocument.doc_id == doc_id))
        return res.rowcount > 0, vids


def get_active_rag_chunks_by_ids(vector_ids: list[int]) -> list[dict]:
    if not vector_ids:
        return []
    int_ids = [int(v) for v in vector_ids]
    if backend_name() == "mongodb":
        cursor = _get_mongo_db().rag_chunks.find({"vector_id": {"$in": int_ids}, "state": "active"})
        return [_rag_chunk_to_dict(c) for c in cursor]
    with session_scope() as s:
        rows = s.execute(
            select(RagChunk)
            .where(RagChunk.id.in_(int_ids))
            .where(RagChunk.state == "active")
        ).scalars().all()
        return [_rag_chunk_to_dict(r) for r in rows]


def list_all_active_rag_chunks() -> list[dict]:
    if backend_name() == "mongodb":
        cursor = _get_mongo_db().rag_chunks.find({"state": "active"})
        return [_rag_chunk_to_dict(c) for c in cursor]
    with session_scope() as s:
        rows = s.execute(
            select(RagChunk)
            .where(RagChunk.state == "active")
            .order_by(RagChunk.id.asc())
        ).scalars().all()
        return [_rag_chunk_to_dict(r) for r in rows]


def count_active_rag_chunks() -> int:
    if backend_name() == "mongodb":
        return int(_get_mongo_db().rag_chunks.count_documents({"state": "active"}))
    with session_scope() as s:
        from sqlalchemy import func
        return int(s.execute(select(func.count(RagChunk.id)).where(RagChunk.state == "active")).scalar_one())


def create_rag_conversation(conv_id: str, user_key: str, title: str, created_at: int) -> dict:
    payload = {
        "conv_id": conv_id,
        "user_key": user_key,
        "title": title[:200],
        "created_at": int(created_at),
        "updated_at": int(created_at),
    }
    if backend_name() == "mongodb":
        _get_mongo_db().rag_conversations.insert_one(dict(payload))
        return payload
    with session_scope() as s:
        s.add(RagConversation(**payload))
    return payload


def list_rag_conversations(user_key: str, limit: int = 30) -> list[dict]:
    if backend_name() == "mongodb":
        from pymongo import DESCENDING
        cursor = (
            _get_mongo_db()
            .rag_conversations.find({"user_key": user_key})
            .sort("updated_at", DESCENDING)
            .limit(limit)
        )
        return [
            {
                "conv_id": c["conv_id"],
                "title": c.get("title", "New Help Session"),
                "created_at": int(c.get("created_at", 0)),
                "updated_at": int(c.get("updated_at", 0)),
            }
            for c in cursor
        ]
    with session_scope() as s:
        rows = s.execute(
            select(RagConversation)
            .where(RagConversation.user_key == user_key)
            .order_by(RagConversation.updated_at.desc(), RagConversation.id.desc())
            .limit(limit)
        ).scalars().all()
        return [
            {
                "conv_id": r.conv_id,
                "title": r.title,
                "created_at": int(r.created_at),
                "updated_at": int(r.updated_at),
            }
            for r in rows
        ]


def get_rag_conversation(conv_id: str, user_key: str) -> dict | None:
    import json
    if backend_name() == "mongodb":
        from pymongo import ASCENDING
        mdb = _get_mongo_db()
        conv = mdb.rag_conversations.find_one({"conv_id": conv_id, "user_key": user_key})
        if not conv:
            return None
        msgs = list(
            mdb.rag_messages.find({"conv_id": conv_id, "user_key": user_key}).sort("created_at", ASCENDING)
        )
        return {
            "conv_id": conv["conv_id"],
            "title": conv.get("title", "New Help Session"),
            "created_at": int(conv.get("created_at", 0)),
            "updated_at": int(conv.get("updated_at", 0)),
            "messages": [
                {
                    "role": m["role"],
                    "content": m["content"],
                    "sources": json.loads(m.get("sources_json") or "[]"),
                    "created_at": int(m.get("created_at", 0)),
                }
                for m in msgs
            ],
        }

    with session_scope() as s:
        conv = s.execute(
            select(RagConversation)
            .where(RagConversation.conv_id == conv_id)
            .where(RagConversation.user_key == user_key)
        ).scalar_one_or_none()
        if conv is None:
            return None
        msgs = s.execute(
            select(RagMessage)
            .where(RagMessage.conv_id == conv_id)
            .where(RagMessage.user_key == user_key)
            .order_by(RagMessage.created_at.asc(), RagMessage.id.asc())
        ).scalars().all()
        return {
            "conv_id": conv.conv_id,
            "title": conv.title,
            "created_at": int(conv.created_at),
            "updated_at": int(conv.updated_at),
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "sources": json.loads(m.sources_json or "[]"),
                    "created_at": int(m.created_at),
                }
                for m in msgs
            ],
        }


def add_rag_message(
    conv_id: str,
    user_key: str,
    role: str,
    content: str,
    sources_json: str,
    created_at: int,
    title_if_empty: str | None = None,
) -> None:
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        mdb.rag_messages.insert_one({
            "conv_id": conv_id,
            "user_key": user_key,
            "role": role,
            "content": content,
            "sources_json": sources_json,
            "created_at": int(created_at),
        })
        update_fields: dict = {"updated_at": int(created_at)}
        if title_if_empty:
            conv = mdb.rag_conversations.find_one({"conv_id": conv_id, "user_key": user_key})
            if conv and conv.get("title") in ("", "New Help Session"):
                update_fields["title"] = title_if_empty[:200]
        mdb.rag_conversations.update_one({"conv_id": conv_id, "user_key": user_key}, {"$set": update_fields})
        return

    with session_scope() as s:
        s.add(
            RagMessage(
                conv_id=conv_id,
                user_key=user_key,
                role=role,
                content=content,
                sources_json=sources_json,
                created_at=int(created_at),
            )
        )
        conv = s.execute(
            select(RagConversation)
            .where(RagConversation.conv_id == conv_id)
            .where(RagConversation.user_key == user_key)
        ).scalar_one_or_none()
        if conv is not None:
            conv.updated_at = int(created_at)
            if title_if_empty and conv.title in ("", "New Help Session"):
                conv.title = title_if_empty[:200]


def delete_rag_conversation(conv_id: str, user_key: str) -> bool:
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        mdb.rag_messages.delete_many({"conv_id": conv_id, "user_key": user_key})
        res = mdb.rag_conversations.delete_one({"conv_id": conv_id, "user_key": user_key})
        return res.deleted_count > 0
    with session_scope() as s:
        s.execute(
            delete(RagMessage)
            .where(RagMessage.conv_id == conv_id)
            .where(RagMessage.user_key == user_key)
        )
        res = s.execute(
            delete(RagConversation)
            .where(RagConversation.conv_id == conv_id)
            .where(RagConversation.user_key == user_key)
        )
        return res.rowcount > 0
