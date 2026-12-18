"""Database layer supporting MongoDB Atlas (when configured) and SQLAlchemy (SQLite / AWS RDS)."""
from contextlib import contextmanager
import threading

import certifi
from sqlalchemy import Float, Integer, String, Text, create_engine, delete, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

import config

_db_lock = threading.Lock()
_sql_engine = None
_SessionFactory = None
_active_sql_url = None

_mongo_client = None
_mongo_db = None
_active_mongo_uri = None
_mongo_fallback_reason = ""


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(24), default="user", nullable=False)
    auth_provider: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    google_sub: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)


class ImageRecord(Base):
    __tablename__ = "images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    image_id: Mapped[str] = mapped_column(String(64), default="", index=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    user_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    negative_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), default="photo", nullable=False)
    source_image_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    num_frames: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    steps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    guidance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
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
    media_type: Mapped[str] = mapped_column(String(16), default="photo", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class RagDocument(Base):
    __tablename__ = "rag_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(64), default="admin", nullable=False)
    created_at: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class RagChunk(Base):
    __tablename__ = "rag_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)


def _create_sql_engine(url: str):
    kwargs = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def _ensure_sql_columns(engine) -> None:
    """Safely add newer columns if upgrading an existing SQLite/SQL table."""
    insp = inspect(engine)
    migrations = {
        "users": [("role", "VARCHAR(24) NOT NULL DEFAULT 'user'")],
        "images": [
            ("image_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("negative_prompt", "TEXT NOT NULL DEFAULT ''"),
            ("media_type", "VARCHAR(16) NOT NULL DEFAULT 'photo'"),
            ("source_image_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("duration_sec", "FLOAT NOT NULL DEFAULT 0.0"),
            ("num_frames", "INTEGER NOT NULL DEFAULT 0"),
            ("fps", "INTEGER NOT NULL DEFAULT 0"),
            ("steps", "INTEGER NOT NULL DEFAULT 0"),
            ("guidance", "FLOAT NOT NULL DEFAULT 0.0"),
        ],
        "prompt_history": [("media_type", "VARCHAR(16) NOT NULL DEFAULT 'photo'")],
    }
    with engine.begin() as conn:
        for table, cols in migrations.items():
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def _init_mongo(uri: str) -> None:
    global _mongo_client, _mongo_db, _active_mongo_uri
    from pymongo import ASCENDING, DESCENDING, MongoClient

    with _db_lock:
        if _mongo_db is not None and _active_mongo_uri == uri:
            return
        if _mongo_client is not None:
            _mongo_client.close()
        kwargs = {"serverSelectionTimeoutMS": 10000}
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
        _mongo_db.rag_chunks.create_index([("doc_id", ASCENDING), ("chunk_index", ASCENDING)])
        _active_mongo_uri = uri


def _init_sql(database_url: str) -> None:
    global _sql_engine, _SessionFactory, _active_sql_url
    with _db_lock:
        if _sql_engine is not None and _active_sql_url == database_url:
            return
        if _sql_engine is not None:
            _sql_engine.dispose()
        _sql_engine = _create_sql_engine(database_url)
        Base.metadata.create_all(_sql_engine)
        _ensure_sql_columns(_sql_engine)
        _SessionFactory = sessionmaker(bind=_sql_engine, autoflush=False, expire_on_commit=False)
        _active_sql_url = database_url


def backend_name() -> str:
    """Return active database backend ('mongodb' or 'sql')."""
    if _mongo_fallback_reason:
        return "sql"
    return "mongodb" if config.resolve_mongodb_uri() else "sql"


def get_fallback_reason() -> str:
    """Return reason if MongoDB fell back to SQL."""
    return _mongo_fallback_reason


def init_db(database_url: str | None = None) -> None:
    """Initialize active database backend (MongoDB Atlas if reachable, else SQL fallback)."""
    global _mongo_client, _mongo_db, _active_mongo_uri, _mongo_fallback_reason
    mongo_uri = config.resolve_mongodb_uri()
    if mongo_uri:
        try:
            _init_mongo(mongo_uri)
            _mongo_fallback_reason = ""
            return
        except Exception as exc:
            with _db_lock:
                if _mongo_client is not None:
                    try:
                        _mongo_client.close()
                    except Exception:
                        pass
                _mongo_client = None
                _mongo_db = None
                _active_mongo_uri = None
                _mongo_fallback_reason = f"MongoDB unreachable ({type(exc).__name__}); using local SQL fallback."
    else:
        _mongo_fallback_reason = ""
    _init_sql(database_url or config.DATABASE_URL)


def reset_db() -> None:
    """Dispose active connections (used between isolated tests)."""
    global _sql_engine, _SessionFactory, _active_sql_url, _mongo_client, _mongo_db, _active_mongo_uri, _mongo_fallback_reason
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
        _mongo_fallback_reason = ""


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
            "role": doc.get("role", "user"),
            "auth_provider": doc.get("auth_provider", "local"),
            "google_sub": doc.get("google_sub"),
            "created_at": doc.get("created_at", 0),
        }
    return {
        "username_key": doc.username_key,
        "username": doc.username,
        "email": doc.email,
        "password_hash": doc.password_hash,
        "role": getattr(doc, "role", "user") or "user",
        "auth_provider": doc.auth_provider,
        "google_sub": doc.google_sub,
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
    role: str = "user",
    auth_provider: str = "local",
    google_sub: str | None = None,
    created_at: int = 0,
) -> None:
    if backend_name() == "mongodb":
        doc = {
            "username_key": username_key,
            "username": username,
            "password_hash": password_hash,
            "role": role,
            "auth_provider": auth_provider,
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
            role=role,
            auth_provider=auth_provider,
            google_sub=google_sub,
            created_at=created_at,
        ))


def upsert_seed_user(username_key: str, username: str, password_hash: str, role: str, created_at: int) -> None:
    """Create or update a seeded admin/user credential from .env."""
    if backend_name() == "mongodb":
        _get_mongo_db().users.update_one(
            {"username_key": username_key},
            {
                "$set": {"username": username, "password_hash": password_hash, "role": role, "auth_provider": "local"},
                "$setOnInsert": {"created_at": created_at},
            },
            upsert=True,
        )
        return
    with session_scope() as s:
        user = s.execute(select(User).where(User.username_key == username_key)).scalar_one_or_none()
        if user is None:
            s.add(User(
                username_key=username_key,
                username=username,
                password_hash=password_hash,
                role=role,
                auth_provider="local",
                created_at=created_at,
            ))
        else:
            user.username = username
            user.password_hash = password_hash
            user.role = role


def link_google_sub(username_key: str, google_sub: str) -> None:
    if backend_name() == "mongodb":
        _get_mongo_db().users.update_one({"username_key": username_key}, {"$set": {"google_sub": google_sub}})
        return
    with session_scope() as s:
        user = s.execute(select(User).where(User.username_key == username_key)).scalar_one_or_none()
        if user is not None:
            user.google_sub = google_sub


# ---------------- IMAGE & VIDEO + PROMPT OPERATIONS ----------------

def save_image_and_prompt(record: dict, prompt_limit: int) -> None:
    limit = max(1, prompt_limit)
    user_key = record["user_key"]
    media_type = record.get("media_type", "photo")
    duration_sec = float(record.get("duration_sec", 0.0))
    image_id = str(record.get("id") or record.get("image_id") or "")
    source_image_id = str(record.get("source_image_id") or "")
    negative_prompt = str(record.get("negative_prompt") or "")
    num_frames = int(record.get("num_frames", 0) or 0)
    fps = int(record.get("fps", 0) or 0)
    steps = int(record.get("steps", 0) or 0)
    guidance = float(record.get("guidance", 0.0) or 0.0)

    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        mdb.images.insert_one({
            "image_id": image_id,
            "filename": record["file"],
            "user_key": user_key,
            "prompt": record["prompt"],
            "user_prompt": record.get("user_prompt", ""),
            "image_prompt": record.get("image_prompt", ""),
            "negative_prompt": negative_prompt,
            "mode": record.get("mode", "text"),
            "media_type": media_type,
            "source_image_id": source_image_id,
            "duration_sec": duration_sec,
            "num_frames": num_frames,
            "fps": fps,
            "steps": steps,
            "guidance": guidance,
            "width": record["width"],
            "height": record["height"],
            "seed": record["seed"],
            "created_at": record["time"],
        })
        mdb.prompt_history.insert_one({
            "user_key": user_key,
            "prompt": record["prompt"],
            "filename": record["file"],
            "media_type": media_type,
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
            image_id=image_id,
            filename=record["file"],
            user_key=user_key,
            prompt=record["prompt"],
            user_prompt=record.get("user_prompt", ""),
            image_prompt=record.get("image_prompt", ""),
            negative_prompt=negative_prompt,
            mode=record.get("mode", "text"),
            media_type=media_type,
            source_image_id=source_image_id,
            duration_sec=duration_sec,
            num_frames=num_frames,
            fps=fps,
            steps=steps,
            guidance=guidance,
            width=record["width"],
            height=record["height"],
            seed=record["seed"],
            created_at=record["time"],
        ))
        s.add(PromptHistory(
            user_key=user_key,
            prompt=record["prompt"],
            filename=record["file"],
            media_type=media_type,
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


def _row_to_media_dict(r, is_mongo: bool = False) -> dict:
    if is_mongo:
        fname = r["filename"]
        mtype = r.get("media_type", "video" if str(fname).lower().endswith((".mp4", ".webm")) else "photo")
        rec_id = r.get("image_id") or fname
        return {
            "id": rec_id,
            "image_id": rec_id,
            "filename": fname,
            "prompt": r["prompt"],
            "user_prompt": r.get("user_prompt", ""),
            "image_prompt": r.get("image_prompt", ""),
            "negative_prompt": r.get("negative_prompt", ""),
            "mode": r.get("mode", "text"),
            "media_type": mtype,
            "source_image_id": r.get("source_image_id", ""),
            "duration_sec": float(r.get("duration_sec", 0.0)),
            "num_frames": int(r.get("num_frames", 0) or 0),
            "fps": int(r.get("fps", 0) or 0),
            "steps": int(r.get("steps", 0) or 0),
            "guidance": float(r.get("guidance", 0.0) or 0.0),
            "width": r["width"],
            "height": r["height"],
            "seed": r["seed"],
            "created_at": r["created_at"],
            "user_key": r["user_key"],
        }

    fname = r.filename
    mtype = getattr(r, "media_type", "photo") or ("video" if str(fname).lower().endswith((".mp4", ".webm")) else "photo")
    rec_id = getattr(r, "image_id", "") or fname
    return {
        "id": rec_id,
        "image_id": rec_id,
        "filename": fname,
        "prompt": r.prompt,
        "user_prompt": r.user_prompt,
        "image_prompt": r.image_prompt,
        "negative_prompt": getattr(r, "negative_prompt", "") or "",
        "mode": r.mode,
        "media_type": mtype,
        "source_image_id": getattr(r, "source_image_id", "") or "",
        "duration_sec": float(getattr(r, "duration_sec", 0.0) or 0.0),
        "num_frames": int(getattr(r, "num_frames", 0) or 0),
        "fps": int(getattr(r, "fps", 0) or 0),
        "steps": int(getattr(r, "steps", 0) or 0),
        "guidance": float(getattr(r, "guidance", 0.0) or 0.0),
        "width": r.width,
        "height": r.height,
        "seed": r.seed,
        "created_at": r.created_at,
        "user_key": r.user_key,
    }


def list_images(user_key: str | None = None, limit: int = 100) -> list[dict]:
    if backend_name() == "mongodb":
        query = {"user_key": user_key} if user_key is not None else {}
        docs = list(
            _get_mongo_db().images.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        return [_row_to_media_dict(d, is_mongo=True) for d in docs]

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
    return [_row_to_media_dict(r, is_mongo=False) for r in rows]


def get_image_by_id(image_id: str, user_key: str) -> dict | None:
    """Look up an image/media record by its image_id (or fallback filename) for user_key."""
    key = (image_id or "").strip()
    if not key:
        return None
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        doc = mdb.images.find_one({"image_id": key, "user_key": user_key})
        if doc is None:
            doc = mdb.images.find_one({"filename": key, "user_key": user_key})
        return _row_to_media_dict(doc, is_mongo=True) if doc else None

    with session_scope() as s:
        row = s.execute(
            select(ImageRecord)
            .where(ImageRecord.image_id == key)
            .where(ImageRecord.user_key == user_key)
        ).scalar_one_or_none()
        if row is None:
            row = s.execute(
                select(ImageRecord)
                .where(ImageRecord.filename == key)
                .where(ImageRecord.user_key == user_key)
            ).scalar_one_or_none()
    return _row_to_media_dict(row, is_mongo=False) if row else None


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
            "media_type": d.get("media_type", "video" if str(d.get("filename", "")).endswith(".webm") else "photo"),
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
        "media_type": getattr(r, "media_type", "photo") or "photo",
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


# ---------------- RAG DOCUMENT OPERATIONS ----------------

def save_rag_document(
    doc_id: str,
    title: str,
    filename: str,
    char_count: int,
    chunks: list[str],
    uploaded_by: str,
    created_at: int,
) -> dict:
    doc_record = {
        "doc_id": doc_id,
        "title": title,
        "filename": filename,
        "char_count": char_count,
        "chunk_count": len(chunks),
        "uploaded_by": uploaded_by,
        "created_at": created_at,
    }
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        mdb.rag_documents.insert_one(dict(doc_record))
        if chunks:
            mdb.rag_chunks.insert_many([
                {"doc_id": doc_id, "title": title, "chunk_index": idx, "content": chunk}
                for idx, chunk in enumerate(chunks)
            ])
        return doc_record

    with session_scope() as s:
        s.add(RagDocument(**doc_record))
        for idx, chunk in enumerate(chunks):
            s.add(RagChunk(doc_id=doc_id, title=title, chunk_index=idx, content=chunk))
    return doc_record


def list_rag_documents() -> list[dict]:
    if backend_name() == "mongodb":
        docs = list(_get_mongo_db().rag_documents.find({}, {"_id": 0}).sort([("created_at", -1)]))
        return docs
    with session_scope() as s:
        rows = s.execute(select(RagDocument).order_by(RagDocument.created_at.desc(), RagDocument.id.desc())).scalars().all()
    return [{
        "doc_id": r.doc_id,
        "title": r.title,
        "filename": r.filename,
        "char_count": r.char_count,
        "chunk_count": r.chunk_count,
        "uploaded_by": r.uploaded_by,
        "created_at": r.created_at,
    } for r in rows]


def list_rag_chunks() -> list[dict]:
    if backend_name() == "mongodb":
        return list(_get_mongo_db().rag_chunks.find({}, {"_id": 0}))
    with session_scope() as s:
        rows = s.execute(select(RagChunk).order_by(RagChunk.id.asc())).scalars().all()
    return [{
        "doc_id": r.doc_id,
        "title": r.title,
        "chunk_index": r.chunk_index,
        "content": r.content,
    } for r in rows]


def delete_rag_document(doc_id: str) -> bool:
    if backend_name() == "mongodb":
        mdb = _get_mongo_db()
        res = mdb.rag_documents.delete_one({"doc_id": doc_id})
        mdb.rag_chunks.delete_many({"doc_id": doc_id})
        return res.deleted_count > 0
    with session_scope() as s:
        res = s.execute(delete(RagDocument).where(RagDocument.doc_id == doc_id))
        s.execute(delete(RagChunk).where(RagChunk.doc_id == doc_id))
        return res.rowcount > 0
