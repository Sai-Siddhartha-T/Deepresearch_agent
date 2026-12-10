"""Local bounded document ingestion and project-scoped passage retrieval."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

import numpy as np

MAX_BYTES = 8 * 1024 * 1024
MAX_PAGES = 160
MAX_CHARS = 400_000
MAX_CHUNKS = 900
MODEL = "local-hashed-lsi-v1"
DIM = 256
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 folder_id TEXT REFERENCES folders(id) ON DELETE CASCADE, name TEXT NOT NULL,
 storage_key TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, format TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL, error TEXT, attempt TEXT, embedding_model TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS document_duplicates ON documents(project_id,ifnull(folder_id,''),name,digest);
CREATE INDEX IF NOT EXISTS document_scope ON documents(project_id,folder_id,status);
CREATE TABLE IF NOT EXISTS chunks(
 rowid INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 page INTEGER, section TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
 text TEXT NOT NULL, redacted INTEGER NOT NULL, vector BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chunk_document ON chunks(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS document_fts USING fts5(text,content='chunks',content_rowid='rowid',tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS chunk_insert AFTER INSERT ON chunks BEGIN
 INSERT INTO document_fts(rowid,text) VALUES(new.rowid,new.text); END;
CREATE TRIGGER IF NOT EXISTS chunk_delete AFTER DELETE ON chunks BEGIN
 INSERT INTO document_fts(document_fts,rowid,text) VALUES('delete',old.rowid,old.text); END;
CREATE TABLE IF NOT EXISTS discarded_originals(storage_key TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS document_discard AFTER DELETE ON documents BEGIN
 INSERT OR IGNORE INTO discarded_originals VALUES(old.storage_key); END;
"""


class DocumentError(ValueError):
    """A safe, user-facing document error."""


def _db():
    from . import workspace_db

    return workspace_db


def _clean(value):
    from research.privacy import redact

    return redact(value)


def original_path(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise DocumentError("Invalid storage key.")
    return _db().directory() / "originals" / key


def _public(row):
    return {
        k: row[k]
        for k in (
            "id",
            "project_id",
            "folder_id",
            "name",
            "status",
            "error",
            "version",
            "created_at",
        )
    }


def upload(project_id, folder_id, name, data):
    if not data or len(data) > MAX_BYTES:
        raise DocumentError("Upload a nonempty file up to 8 MiB.")
    if (
        not name
        or len(name) > 250
        or any(c in name for c in ("/", "\\", "\x00"))
        or any(ord(c) < 32 for c in name)
    ):
        raise DocumentError("Upload a filename without a directory path.")
    ext = Path(name).suffix.lower()
    if ext not in (".md", ".txt", ".pdf"):
        raise DocumentError("Choose a PDF, Markdown, or plain-text file.")
    if (ext == ".pdf") != data.startswith(b"%PDF-"):
        raise DocumentError("The file contents do not match the filename.")
    if ext != ".pdf":
        _decode_text(data)
    name = _clean(name)
    digest = hashlib.sha256(data).hexdigest()
    key = uuid.uuid4().hex
    path = original_path(key)
    wrote = False
    try:
        with _db().connect() as db:
            db.execute("BEGIN IMMEDIATE")
            _db().require(db, "projects", project_id, project_id)
            if folder_id:
                _db().require(db, "folders", folder_id, project_id)
            prior = db.execute(
                "SELECT * FROM documents WHERE project_id=? AND folder_id IS ? AND name=? AND digest=?",
                (project_id, folder_id, name, digest),
            ).fetchone()
            if prior:
                return _public(prior)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as f:
                wrote = True
                f.write(data)
            identifier = str(uuid.uuid4())
            db.execute(
                """INSERT INTO documents(id,project_id,folder_id,name,storage_key,digest,format,status,embedding_model)
                   VALUES(?,?,?,?,?,?,?,'queued',?)""",
                (identifier, project_id, folder_id, name, key, digest, ext, MODEL),
            )
            return _public(
                db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            )
    except BaseException:
        if wrote:
            path.unlink(missing_ok=True)
        raise


def _decode_text(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DocumentError("Text files must use UTF-8 encoding.") from None
    if any(ord(c) < 32 and c not in "\n\r\t" for c in text):
        raise DocumentError("The file contains binary data.")
    if len(text) > MAX_CHARS:
        raise DocumentError("Document exceeds the extracted-text limit.")
    return text


def _extract(path, ext):
    if ext == ".pdf":
        from pypdf import PdfReader

        logging.disable(logging.CRITICAL)
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                raise DocumentError("PDF is encrypted. Upload an unlocked copy.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError("PDF exceeds the 160-page limit.")
            parts = []
            size = 0
            for i, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ""
                size += len(text)
                if size > MAX_CHARS:
                    raise DocumentError("Document exceeds the extracted-text limit.")
                if text.strip():
                    parts.append((i, "Page " + str(i), text))
            if not parts:
                raise DocumentError("PDF has no readable text. Run OCR first.")
            return parts
        except DocumentError:
            raise
        except Exception:
            raise DocumentError("The PDF is corrupt or unreadable.") from None
    text = _decode_text(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = re.split(r"(?m)(?=^#{1,6}\s)", text) if ext == ".md" else [text]
    result = []
    for index, block in enumerate(paragraphs, 1):
        if block.strip():
            heading = re.match(r"^#{1,6}\s+([^\n]+)", block)
            label = f"Section {index}"
            if heading:
                label += " · " + heading[1][:120]
            result.append((None, label, block))
    if not result:
        raise DocumentError("The file contains no readable text.")
    return result


_STOP = set(
    "the an a and to in of for was were what which how from by with is does did are as at on it about that compare between two other do has have be than this their more less or".split()
)


def _terms(text):
    return [
        word
        for word in re.findall(r"[^\W_]+", text.casefold())
        if len(word) > 1 and word not in _STOP
    ]


def _embed(text):
    """A local term-frequency vector. Retrieval projects it onto scoped latent topics."""
    vector = np.zeros(DIM, dtype=np.float32)
    for word, count in Counter(_terms(text)).items():
        index = (
            int.from_bytes(hashlib.blake2s(word.encode(), digest_size=4).digest(), "little") % DIM
        )
        vector[index] += 1 + np.log(count)
    length = np.linalg.norm(vector)
    return vector / length if length else vector


def _pieces(text):
    start = 0
    while start < len(text):
        end = min(start + 1000, len(text))
        if end < len(text):
            split = text.rfind(" ", start + 650, end)
            if split > start:
                end = split
        yield start, end, text[start:end]
        if end >= len(text):
            break
        start = max(start + 1, end - 100)


def index_document(project_id, id):
    attempt = uuid.uuid4().hex
    with _db().connect() as db:
        doc = _db().require(db, "documents", id, project_id)
        updated = db.execute(
            """UPDATE documents SET status='parsing',error=NULL,attempt=?
                            WHERE id=? AND project_id=? AND status IN ('queued','failed')""",
            (attempt, id, project_id),
        )
        if not updated.rowcount:
            return
    try:
        path = original_path(doc["storage_key"])
        if doc["format"] == ".pdf":
            # A separate process allows a hard deadline even inside the PDF parser.
            task = subprocess.run(
                [sys.executable, "-m", "research.documents", "--parse", str(path)],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                timeout=25,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                check=True,
            )
            parsed = json.loads(task.stdout)
            if "error" in parsed:
                raise DocumentError(parsed["error"])
            parts = parsed["parts"]
        else:
            parts = _extract(path, doc["format"])
        with _db().connect() as db:
            if not db.execute(
                "UPDATE documents SET status='indexing' WHERE id=? AND attempt=?", (id, attempt)
            ).rowcount:
                return
        chunks = []
        for page, section, raw in parts:
            text = _clean(raw).strip()
            safe_section = _clean(section)
            for start, end, piece in _pieces(text):
                chunk_id = f"{id}-v{doc['version']}-{len(chunks) + 1}"
                chunks.append(
                    (
                        chunk_id,
                        id,
                        page,
                        safe_section,
                        start,
                        end,
                        piece,
                        raw.strip() != text,
                        _embed(piece).tobytes(),
                    )
                )
                if len(chunks) > MAX_CHUNKS:
                    raise DocumentError("Document exceeds the passage limit.")
        with _db().connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM documents WHERE id=? AND attempt=?", (id, attempt)
            ).fetchone():
                return
            db.execute("DELETE FROM chunks WHERE document_id=?", (id,))
            db.executemany(
                """INSERT INTO chunks(id,document_id,page,section,start,end,text,redacted,vector)
                            VALUES(?,?,?,?,?,?,?,?,?)""",
                chunks,
            )
            db.execute(
                "UPDATE documents SET status='ready',attempt=NULL WHERE id=? AND attempt=?",
                (id, attempt),
            )
    except Exception as exc:
        message = (
            str(exc)
            if isinstance(exc, DocumentError)
            else "Indexing failed. Retry or upload a smaller document."
        )
        if isinstance(exc, subprocess.TimeoutExpired):
            message = "PDF parsing exceeded the processing deadline."
        with _db().connect() as db:
            db.execute(
                "UPDATE documents SET status='failed',error=?,attempt=NULL WHERE id=? AND attempt=?",
                (message, id, attempt),
            )


_PASSAGE = """c.document_id,c.id AS chunk_id,c.page,c.section,c.start,c.end,c.text,
              c.redacted,d.name AS title,d.version,d.embedding_model"""


def preview(project_id, document_id, chunk_id):
    with _db().connect() as db:
        row = db.execute(
            f"""SELECT {_PASSAGE} FROM chunks c JOIN documents d ON c.document_id=d.id
                          WHERE d.project_id=? AND d.status='ready' AND d.id=? AND c.id=?""",
            (project_id, document_id, chunk_id),
        ).fetchone()
        if not row:
            raise DocumentError("This passage is unavailable or its document was deleted.")
        passage = dict(row)
        for key in ("text", "title", "section"):
            safe = _clean(passage[key])
            passage["redacted"] = bool(passage["redacted"] or passage[key] != safe)
            passage[key] = safe
        return passage


def delete_document(project_id, id):
    with _db().connect() as db:
        _db().require(db, "documents", id, project_id)
        db.execute("DELETE FROM documents WHERE id=? AND project_id=?", (id, project_id))
    purge_originals()


def purge_originals():
    with _db().connect() as db:
        for (key,) in db.execute("SELECT storage_key FROM discarded_originals").fetchall():
            original_path(key).unlink(missing_ok=True)
            db.execute("DELETE FROM discarded_originals WHERE storage_key=?", (key,))


def retrieve(
    project_id,
    folder_id,
    document_ids,
    question,
    *,
    include_subfolders=False,
    limit=8,
    budget=9000,
    embedder=None,
):
    """Rank FTS and local LSI candidates only inside the validated scope."""
    tokens = list(dict.fromkeys(_terms(_clean(question))))[:48]
    if not tokens or limit <= 0 or budget <= 0:
        return []
    limit = min(limit, 24)
    ids = list(dict.fromkeys(document_ids or []))
    if len(ids) > 100:
        raise DocumentError("Select at most 100 documents.")
    with _db().connect() as db:
        db.execute("BEGIN")
        _db().require(db, "projects", project_id, project_id)
        conditions = ["d.project_id=?", "d.status='ready'"]
        params = [project_id]
        if folder_id:
            _db().require(db, "folders", folder_id, project_id)
            if include_subfolders:
                conditions.append("""d.folder_id IN (WITH RECURSIVE tree(id) AS
                    (SELECT ? UNION SELECT f.id FROM folders f JOIN tree t ON f.folder_id=t.id WHERE f.project_id=?)
                    SELECT id FROM tree)""")
                params.extend([folder_id, project_id])
            else:
                conditions.append("d.folder_id=?")
                params.append(folder_id)
        elif not include_subfolders and not ids:
            conditions.append("d.folder_id IS NULL")
        if ids:
            for identifier in ids:
                _db().require(db, "documents", identifier, project_id)
            conditions.append("d.id IN (" + ",".join("?" for _ in ids) + ")")
            params.extend(ids)
        where = " AND ".join(conditions)
        joins = " FROM chunks c JOIN documents d ON d.id=c.document_id "
        # Bound local memory explicitly. Prompt users to narrow scope if needed.
        rows = db.execute(
            f"SELECT c.rowid,c.vector {joins} WHERE {where} ORDER BY c.rowid LIMIT 20001", params
        ).fetchall()
        if len(rows) > 20000:
            raise DocumentError("Select a smaller folder or fewer documents to search.")
        if not rows:
            return []
        match = " OR ".join('"' + t + '"' for t in tokens)
        # FTS5 computes BM25 statistics over its entire table, even with a WHERE
        # filter. Build the ranking corpus from this bounded scope so unrelated
        # projects cannot change inverse document frequencies.
        db.execute("""CREATE VIRTUAL TABLE temp.scoped_fts USING
                      fts5(text, tokenize='porter unicode61')""")
        db.execute(f"INSERT INTO scoped_fts(rowid,text) SELECT c.rowid,c.text {joins} WHERE {where}", params)
        lexical = db.execute(
            "SELECT rowid FROM scoped_fts WHERE scoped_fts MATCH ? ORDER BY rank,rowid LIMIT ?",
            (match, limit * 5),
        ).fetchall()
        vectors = np.stack([np.frombuffer(r["vector"], dtype=np.float32) for r in rows])
        query = (embedder or _embed)(" ".join(tokens))
        # Local latent semantic indexing learns correlations between terms in this scope.
        # The fixed-size covariance matrix limits the cost independently of document count.
        basis = np.linalg.eigh(vectors.T @ vectors)[1][:, -min(48, len(rows), DIM) :]
        query_topics = query @ basis
        topics = vectors @ basis
        similarity = (topics @ query_topics) / np.maximum(
            np.linalg.norm(topics, axis=1) * np.linalg.norm(query_topics), 1e-8
        )
        # Absolute cosine avoids returning unrelated hits for tiny, rank-one corpora.
        strength = (vectors @ query + similarity) / 2
        candidates = Counter({r["rowid"]: 1 / (60 + rank) for rank, r in enumerate(lexical, 1)})
        for rank, index in enumerate(np.argsort(-strength)[: limit * 5], 1):
            if strength[index] >= 0.25 and (
                vectors[index] @ query >= 0.05 or (lexical and len(rows) >= 5)
            ):
                candidates[rows[index]["rowid"]] += 1 / (60 + rank)
        result = []
        seen = set()
        for rowid, _ in candidates.most_common():
            row = dict(
                db.execute(
                    f"SELECT {_PASSAGE} {joins} WHERE c.rowid=? AND {where}", [rowid, *params]
                ).fetchone()
            )
            canonical = row["text"].strip().casefold()
            overlaps = any(
                hit["document_id"] == row["document_id"] and hit["section"] == row["section"]
                and hit["start"] < row["end"] and row["start"] < hit["end"]
                for hit in result
            )
            if overlaps or canonical in seen:
                continue
            if len(row["text"]) > budget:
                continue
            seen.add(canonical)
            result.append(row)
            budget -= len(row["text"])
            if len(result) >= limit:
                break
        return result


if __name__ == "__main__" and sys.argv[1:2] == ["--parse"]:
    try:
        print(json.dumps({"parts": _extract(Path(sys.argv[2]), ".pdf")}))
    except DocumentError as error:
        print(json.dumps({"error": str(error)}))
