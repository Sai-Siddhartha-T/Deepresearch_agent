"""Offline project-scoped document ingestion and evidence boundaries."""

import io
import json

import pytest
from fastapi import HTTPException
from pypdf import PdfWriter

from research import documents as docs
from research import workspace_db as store
from research.evaluate import evaluate, pdf_fixture


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDNOTE_DATA_DIR", str(tmp_path))
    store.migrate()
    with store.connect() as db:
        db.executemany(
            "INSERT INTO projects(id,name) VALUES(?,?)", [("alpha", "One"), ("beta", "Two")]
        )
        db.executemany(
            "INSERT INTO folders(id,project_id,folder_id,name) VALUES(?,?,?,?)",
            [("parent", "alpha", None, "A"), ("sub", "alpha", "parent", "B")],
        )
    return tmp_path


def test_upload_scope_redaction_and_deletion(workspace):
    content = b"# Results\nCobalt capacity increased. Contact synthetic@example.org."
    doc = docs.upload("alpha", "sub", "synthetic@example.org.md", content)
    assert doc["status"] == "queued"
    assert "example.org" not in doc["name"]
    assert docs.upload("alpha", "sub", "synthetic@example.org.md", content)["id"] == doc["id"]
    docs.index_document("alpha", doc["id"])
    docs.index_document("alpha", doc["id"])
    assert not docs.retrieve("alpha", "parent", [], "cobalt")
    assert not docs.retrieve("beta", None, [], "cobalt")
    with pytest.raises(HTTPException):
        docs.retrieve("beta", None, [doc["id"]], "cobalt")
    hits = docs.retrieve("alpha", "parent", [], "cobalt", include_subfolders=True)
    assert len(hits) == 1 and hits[0]["redacted"]
    assert "synthetic@example.org" not in json.dumps(hits)
    assert "[REDACTED_EMAIL]" in hits[0]["text"]
    hit = docs.preview("alpha", doc["id"], hits[0]["chunk_id"])
    assert hit["section"].endswith("Results")
    with pytest.raises(docs.DocumentError):
        docs.preview("beta", doc["id"], hit["chunk_id"])
    docs.delete_document("alpha", doc["id"])
    with pytest.raises(docs.DocumentError):
        docs.preview("alpha", doc["id"], hit["chunk_id"])
    assert list((workspace / "originals").iterdir()) == []
    with store.connect() as db:
        assert not db.execute(
            "SELECT * FROM document_fts WHERE document_fts MATCH 'cobalt'"
        ).fetchall()


def test_validation_and_pdf_errors(workspace):
    for name, data in [
        ("../data.md", b"x"),
        ("data.pdf", b"plain"),
        ("data.txt", b"\x00"),
        ("data.bin", b"x"),
    ]:
        with pytest.raises(docs.DocumentError):
            docs.upload("alpha", None, name, data)
    encrypted = PdfWriter()
    encrypted.add_blank_page(100, 100)
    encrypted.encrypt("test")
    stream = io.BytesIO()
    encrypted.write(stream)
    for data, message in [
        (b"%PDF-corrupt", "corrupt"),
        (stream.getvalue(), "encrypted"),
        (pdf_fixture(" "), "OCR"),
    ]:
        doc = docs.upload("alpha", None, "test.pdf", data)
        docs.index_document("alpha", doc["id"])
        with store.connect() as db:
            row = store.require(db, "documents", doc["id"], "alpha")
            assert row["status"] == "failed" and message in row["error"]
        assert not docs.retrieve("alpha", None, [doc["id"]], "test")


def test_offline_benchmark(monkeypatch):
    from socket import socket
    original_connect = socket.connect
    def forbid_network(sock, address):
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return original_connect(sock, address)
        raise AssertionError("The evaluation must use offline providers")
    monkeypatch.setattr(socket, "connect", forbid_network)
    result = evaluate()
    assert result["recall_at_k"] == result["quote_match_rate"] == result["citation_validity"] == 1
    assert result["unsupported_abstention"] == 1
    assert result["usage"]["model_calls"] == result["usage"]["searches"] == 4
    assert result["usage"]["input_tokens"] > 0 and result["usage"]["output_tokens"] > 0
    assert result["counts"]["draft_findings"] == 5
    quality = result["report_quality"]
    assert quality["correct_passage_rate"] == 1
    assert quality["conflict_retention_rate"] == 1
    assert quality["gap_acknowledgement_rate"] == 1
    unsupported = result["samples"][-1]
    assert unsupported["web_candidates"] > 0 and unsupported["findings"] == 0


def test_retry_atomicity_and_nonoverlapping_budget(workspace, monkeypatch):
    body = " ".join(f"Cobalt production projection for region {n}." for n in range(150))
    doc = docs.upload("alpha", None, "projection.txt", body.encode())
    embed = docs._embed
    def offline(_text):
        raise RuntimeError("index unavailable")

    monkeypatch.setattr(docs, "_embed", offline)
    docs.index_document("alpha", doc["id"])
    with store.connect() as db:
        assert store.require(db, "documents", doc["id"], "alpha")["status"] == "failed"
        assert not db.execute("SELECT 1 FROM chunks").fetchone()
    monkeypatch.setattr(docs, "_embed", embed)
    docs.index_document("alpha", doc["id"])
    hits = docs.retrieve("alpha", None, [doc["id"]], "cobalt", budget=2900)
    assert len(hits) >= 2 and sum(len(h["text"]) for h in hits) <= 2900
    by_offset = sorted(hits, key=lambda h: h["start"])
    assert all(a["end"] <= b["start"] for a, b in zip(by_offset, by_offset[1:], strict=False))
