"""End-to-end tests for Admin RAG Knowledge Base, Helping Agent Q&A, RBAC, and FAISS retrieval."""
from io import BytesIO
import os

import fitz
import pytest

os.environ["MONGODB_URI"] = ""
os.environ["MONGODB_PASSWORD"] = ""

import app as web_app
import auth
import config
import db
import model_loader
from services import rag_index


def _make_sample_pdf_bytes(pages_text: list[str]) -> bytes:
    doc = fitz.open()
    for txt in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), txt, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture()
def rag_client(tmp_path, monkeypatch):
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'rag_test.db').as_posix()}"

    monkeypatch.setattr(config, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(config, "DATABASE_URL", db_url)
    monkeypatch.setenv("MONGODB_URI", "")
    monkeypatch.setenv("MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "MONGODB_URI", "")
    monkeypatch.setattr(config, "MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "USERS_FILE", out_dir / "users.json")
    monkeypatch.setattr(config, "PROMPTS_FILE", out_dir / "prompts.json")
    monkeypatch.setattr(config, "SECRET_KEY_FILE", out_dir / ".secret_key")
    monkeypatch.setattr(config, "MOCK_MODEL", True)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "ragadmin")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "AdminPass!123")
    monkeypatch.setattr(config, "RAG_ADMIN_USERS", set())
    monkeypatch.setattr(config, "RAG_LLM_MODEL", "")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")

    db.reset_db()
    db.init_db(db_url)
    rag_index.reset_index_cache()
    auth._tokens.clear()
    auth.ensure_admin_user()
    model_loader.unload_model()
    model_loader.load_model()

    web_app.app.config["TESTING"] = True
    web_app.app.secret_key = auth.get_secret_key()
    with web_app.app.test_client() as client:
        yield client

    rag_index.reset_index_cache()
    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()


def _login(client, username: str, password: str) -> dict:
    res = client.post("/api/login", json={"username": username, "password": password})
    assert res.status_code == 200
    data = res.get_json()
    return {"Authorization": f"Bearer {data['token']}"}


def test_rbac_admin_vs_member_enforced_server_side(rag_client):
    # Unauthenticated calls fail with 401
    assert rag_client.get("/api/rag/admin/documents").status_code == 401
    assert rag_client.post("/api/rag/chat", json={"question": "hello"}).status_code == 401

    # Public registration cannot elevate privileges even with malicious payload
    reg = rag_client.post(
        "/api/register",
        json={"username": "member1", "password": "secret123", "is_admin": True},
    )
    assert reg.status_code == 201
    assert reg.get_json()["is_admin"] is False
    member_headers = {"Authorization": f"Bearer {reg.get_json()['token']}"}

    # Member cannot touch any admin RAG endpoint (403)
    assert rag_client.get("/api/rag/admin/documents", headers=member_headers).status_code == 403
    assert rag_client.get("/api/rag/admin/status", headers=member_headers).status_code == 403
    assert rag_client.post("/api/rag/admin/rebuild", headers=member_headers).status_code == 403
    assert rag_client.post("/api/rag/admin/search", json={"query": "test"}, headers=member_headers).status_code == 403

    pdf_bytes = _make_sample_pdf_bytes(["Company policy test page 1."])
    deny_upload = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(pdf_bytes), "guide.pdf")},
        content_type="multipart/form-data",
        headers=member_headers,
    )
    assert deny_upload.status_code == 403

    # Configured admin logs in cleanly and has access
    admin_headers = _login(rag_client, "ragadmin", "AdminPass!123")
    me_admin = rag_client.get("/api/me", headers=admin_headers).get_json()
    assert me_admin["is_admin"] is True
    assert rag_client.get("/api/rag/admin/status", headers=admin_headers).status_code == 200


def test_admin_upload_validation_rejects_spoofed_corrupt_and_duplicate_files(rag_client):
    admin_headers = _login(rag_client, "ragadmin", "AdminPass!123")

    # Spoofed PDF (.exe / plain text renamed to .pdf)
    bad_pdf = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(b"MZ_NOT_A_PDF"), "fake.pdf")},
        content_type="multipart/form-data",
        headers=admin_headers,
    )
    assert bad_pdf.status_code == 400
    assert "PDF" in bad_pdf.get_json()["error"]

    # Binary bytes in .txt
    bad_txt = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(b"abc\x00def"), "binary.txt")},
        content_type="multipart/form-data",
        headers=admin_headers,
    )
    assert bad_txt.status_code == 400
    assert "Binary" in bad_txt.get_json()["error"]

    # Unsupported extension
    bad_ext = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(b"hello"), "script.py")},
        content_type="multipart/form-data",
        headers=admin_headers,
    )
    assert bad_ext.status_code == 400
    assert "Unsupported format" in bad_ext.get_json()["error"]


def test_end_to_end_pdf_indexing_helping_agent_citations_and_deletion(rag_client):
    admin_headers = _login(rag_client, "ragadmin", "AdminPass!123")

    reg_a = rag_client.post("/api/register", json={"username": "alice_member", "password": "secret123"})
    alice_headers = {"Authorization": f"Bearer {reg_a.get_json()['token']}"}
    reg_b = rag_client.post("/api/register", json={"username": "bob_member", "password": "secret123"})
    bob_headers = {"Authorization": f"Bearer {reg_b.get_json()['token']}"}

    # Before upload, Helping Agent gracefully reports empty KB
    empty_chat = rag_client.post(
        "/api/rag/chat",
        json={"question": "How do I analyze a reference photo?"},
        headers=alice_headers,
    )
    assert empty_chat.status_code == 200
    assert empty_chat.get_json()["grounded"] is False
    assert empty_chat.get_json()["sources"] == []

    # Admin uploads a 2-page PDF manual
    pdf_bytes = _make_sample_pdf_bytes([
        "Company Image Studio Onboarding Manual.\n"
        "To generate an image, open Image Generation from the left sidebar, type a clear visual prompt, and click Send. "
        "Flux.2 Klein saves all generated outputs into your personal SQL Gallery.",
        "Reference Image Analysis Workflow.\n"
        "Upload a product photo on the Image Analysis page. SmolVLM extracts colors, objects, background, and composition. "
        "Then click Enhance Prompt to build a detailed prompt before generating a new variation.",
    ])
    up = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(pdf_bytes), "Studio_Onboarding_Guide.pdf")},
        content_type="multipart/form-data",
        headers=admin_headers,
    )
    assert up.status_code == 200
    doc = up.get_json()["document"]
    assert doc["status"] == "ready"
    assert doc["total_pages"] == 2
    assert doc["total_chunks"] >= 2
    doc_id = doc["doc_id"]

    # Duplicate upload (exact same SHA-256) returns 409
    dup = rag_client.post(
        "/api/rag/admin/documents?sync=1",
        data={"file": (BytesIO(pdf_bytes), "Studio_Onboarding_Guide.pdf")},
        content_type="multipart/form-data",
        headers=admin_headers,
    )
    assert dup.status_code == 409

    # Index consistency status check
    st = rag_client.get("/api/rag/admin/status", headers=admin_headers).get_json()
    assert st["index"]["in_sync"] is True
    assert st["index"]["vector_count"] == doc["total_chunks"]

    # Admin search returns similarity scores
    srch = rag_client.post(
        "/api/rag/admin/search",
        json={"query": "How does SmolVLM analyze a reference photo?", "top_k": 3},
        headers=admin_headers,
    )
    assert srch.status_code == 200
    hits = srch.get_json()["results"]
    assert len(hits) >= 1
    assert "score" in hits[0]

    # Member Helping Agent asks a question and gets grounded answer + page citations (without scores)
    ask = rag_client.post(
        "/api/rag/chat",
        json={"question": "How does reference image analysis with SmolVLM work?"},
        headers=alice_headers,
    )
    assert ask.status_code == 200
    chat_data = ask.get_json()
    assert chat_data["grounded"] is True
    assert "SmolVLM" in chat_data["answer"]
    assert len(chat_data["sources"]) >= 1
    first_src = chat_data["sources"][0]
    assert first_src["document_name"] == "Studio_Onboarding_Guide.pdf"
    assert first_src["page_number"] == 2
    assert "score" not in first_src
    conv_id = chat_data["conv_id"]

    # Conversation is visible to Alice, hidden from Bob
    assert rag_client.get(f"/api/rag/conversations/{conv_id}", headers=alice_headers).status_code == 200
    assert rag_client.get(f"/api/rag/conversations/{conv_id}", headers=bob_headers).status_code == 404

    # Completely irrelevant question refuses gracefully
    offtopic = rag_client.post(
        "/api/rag/chat",
        json={"question": "quantum astrophysics dark matter black hole thermodynamics"},
        headers=alice_headers,
    )
    assert offtopic.status_code == 200
    assert offtopic.get_json()["grounded"] is False

    # Admin rebuilds index cleanly
    reb = rag_client.post("/api/rag/admin/rebuild", headers=admin_headers)
    assert reb.status_code == 200
    assert reb.get_json()["rebuilt_chunks"] == doc["total_chunks"]

    # Admin deletes document -> chunks, FAISS vectors, and file are removed
    dele = rag_client.delete(f"/api/rag/admin/documents/{doc_id}", headers=admin_headers)
    assert dele.status_code == 200
    st_after = rag_client.get("/api/rag/admin/status", headers=admin_headers).get_json()
    assert st_after["index"]["vector_count"] == 0
    assert st_after["index"]["db_active_chunks"] == 0
