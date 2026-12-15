"""Database layer supporting MongoDB Atlas (when configured) and SQLAlchemy (SQLite / AWS RDS)."""
from contextlib import contextmanager
import threading

import certifi
from sqlalchemy import Float, Integer, String, Text, create_engine, delete, select, text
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
        _active_mongo_uri = uri


def _ensure_image_columns(engine) -> None:
    """Safely add new optional metadata columns to existing SQLite/SQL tables."""
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(images)")).fetchall()}
            if "reference_image_id" not in cols:
                conn.execute(text("ALTER TABLE images ADD COLUMN reference_image_id VARCHAR(64) NOT NULL DEFAULT ''"))
            if "strength" not in cols:
                conn.execute(text("ALTER TABLE images ADD COLUMN strength FLOAT"))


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
            "created_at": doc.get("created_at", 0),
        }
    return {
        "username_key": doc.username_key,
        "username": doc.username,
        "email": doc.email,
        "password_hash": doc.password_hash,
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
    auth_provider: str = "local",
    google_sub: str | None = None,
    created_at: int = 0,
) -> None:
    if backend_name() == "mongodb":
        doc = {
            "username_key": username_key,
            "username": username,
            "password_hash": password_hash,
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
            auth_provider=auth_provider,
            google_sub=google_sub,
            created_at=created_at,
        ))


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
