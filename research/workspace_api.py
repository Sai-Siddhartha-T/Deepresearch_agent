"""Local project API. All nested resources are resolved in project scope."""

import asyncio
import json
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import diagnostics, documents, workflow
from .critic import saved_analysis
from .privacy import guardrail_counts, redact, sanitize, url_contains_private_data
from .workspace_db import connect, migrate, require, uid

router = APIRouter(prefix="/api/workspace")


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    folder_id: str | None = None


class Edit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    folder_id: str | None = None


class Scope(BaseModel):
    folder_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=60)
    include_subfolders: bool = False


class Run(Scope):
    query: str = Field(min_length=1, max_length=4000)
    depth: Literal["quick", "deep"] = "deep"
    mode: Literal["web", "hybrid", "files"] = "files"
    cloud_documents: bool = False


class Review(Scope):
    angles: list[str] = Field(min_length=1, max_length=6)
    mode: Literal["web", "hybrid", "files"] | None = None


class Import(BaseModel):
    reports: list[dict] = Field(max_length=24)


def startup():
    migrate()
    documents.purge_originals()
    with connect() as db:
        db.execute("UPDATE runs SET status='queued' WHERE status='running'")
        queued = db.execute("SELECT id FROM runs WHERE status='queued'").fetchall()
        db.execute(
            "UPDATE documents SET status='queued',attempt=NULL WHERE status IN ('parsing','indexing')"
        )
        pending = db.execute(
            "SELECT project_id,id FROM documents WHERE status IN ('queued','parsing','indexing')"
        ).fetchall()
    for row in queued:
        workflow.pool.submit(workflow.run_worker, row[0])
    for row in pending:
        workflow.pool.submit(documents.index_document, *row)


def folder(db, p, f):
    require(db, "projects", p, p)
    if f:
        require(db, "folders", f, p)


def scope(db, p, s):
    folder(db, p, s.folder_id)
    for i in s.document_ids:
        d = require(db, "documents", i, p)
        if s.folder_id or not s.include_subfolders:
            target = d["folder_id"]
            while target and s.include_subfolders and target != s.folder_id:
                target = require(db, "folders", target, p)["folder_id"]
            if target != s.folder_id:
                raise HTTPException(422, "Selected document is outside the selected folder")
        if d["status"] != "ready":
            raise HTTPException(409, "Selected document is still unavailable")


@router.get("/projects")
def projects():
    with connect() as db:
        return sanitize([dict(r) for r in db.execute("SELECT * FROM projects ORDER BY name")])


@router.post("/projects")
def create_project(body: Name):
    p = uid()
    with connect() as db:
        db.execute("INSERT INTO projects VALUES(?,?)", (p, redact(body.name)))
        return require(db, "projects", p, p)


@router.get("/projects/{p}")
def project(p: str):
    with connect() as db:
        result = require(db, "projects", p, p)
        for table, cols in [
            ("folders", "id,name,folder_id"),
            ("documents", "id,name,folder_id,status,error"),
            ("runs", "id,query,status,folder_id,created"),
            ("reports", "id,title,folder_id,created"),
        ]:
            result[table] = [
                dict(r)
                for r in db.execute(
                    f"SELECT {cols} FROM {table} WHERE project_id=? ORDER BY rowid DESC", (p,)
                )
            ]
        return sanitize(result)


@router.patch("/projects/{p}")
def rename_project(p: str, body: Name):
    with connect() as db:
        require(db, "projects", p, p)
        db.execute("UPDATE projects SET name=? WHERE id=?", (redact(body.name), p))
    return {"id": p}


@router.delete("/projects/{p}")
def delete_project(p: str):
    with connect() as db:
        require(db, "projects", p, p)
        if db.execute(
            "SELECT 1 FROM runs WHERE project_id=? AND status IN ('running','queued')", (p,)
        ).fetchone():
            raise HTTPException(409, "Finish or cancel active runs before deleting the project")
        ids = [r[0] for r in db.execute("SELECT id FROM runs WHERE project_id=?", (p,))]
        db.execute("DELETE FROM projects WHERE id=?", (p,))
    documents.purge_originals()
    from langgraph.checkpoint.sqlite import SqliteSaver

    from .workspace_db import directory

    with SqliteSaver.from_conn_string(str(directory() / "graph.sqlite")) as cp:
        for i in ids:
            cp.delete_thread(i)
    return {"deleted": True}


@router.post("/projects/{p}/folders")
def create_folder(p: str, body: Name):
    i = uid()
    with connect() as db:
        folder(db, p, body.folder_id)
        db.execute("INSERT INTO folders VALUES(?,?,?,?)", (i, p, body.folder_id, redact(body.name)))
        return require(db, "folders", i, p)


@router.patch("/projects/{p}/{kind}/{i}")
def edit(p: str, kind: Literal["folders", "documents", "reports"], i: str, body: Edit):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        require(db, kind, i, p)
        if "folder_id" in body.model_fields_set:
            target = body.folder_id
            folder(db, p, target)
            while kind == "folders" and target:
                if target == i:
                    raise HTTPException(422, "A folder cannot contain itself")
                target = require(db, "folders", target, p)["folder_id"]
            db.execute(f"UPDATE {kind} SET folder_id=? WHERE id=?", (body.folder_id, i))
        if body.name:
            col = "title" if kind == "reports" else "name"
            db.execute(f"UPDATE {kind} SET {col}=? WHERE id=?", (redact(body.name), i))
    return {"id": i}


@router.delete("/projects/{p}/{kind}/{i}")
def remove(p: str, kind: Literal["folders", "documents", "reports"], i: str):
    if kind == "documents":
        documents.delete_document(p, i)
    else:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = require(db, kind, i, p)
            if kind == "folders":
                for table in ("folders", "documents", "reports", "runs"):
                    db.execute(
                        f"UPDATE {table} SET folder_id=? WHERE folder_id=? AND project_id=?",
                        (row["folder_id"], i, p),
                    )
            db.execute(f"DELETE FROM {kind} WHERE id=?", (i,))
    return {"deleted": True}


@router.post("/projects/{p}/documents")
async def upload(
    p: str,
    tasks: BackgroundTasks,
    file: Annotated[UploadFile, File()],
    folder_id: str | None = Form(None),
):
    content = await file.read(documents.MAX_BYTES + 1)
    if len(content) > documents.MAX_BYTES:
        raise HTTPException(413, "Maximum upload size is 8 MiB")
    row = await asyncio.to_thread(
        documents.upload, p, folder_id, file.filename or "unnamed", content
    )
    if row["status"] in {"queued", "failed"}:
        tasks.add_task(documents.index_document, p, row["id"])
    return {"id": row["id"], "status": row["status"]}


@router.get("/projects/{p}/documents/{i}/chunks/{chunk}")
def preview(p: str, i: str, chunk: str):
    return documents.preview(p, i, chunk)


@router.post("/projects/{p}/runs")
def create_run(p: str, body: Run):
    config = body.model_dump(exclude={"query"})
    i = uid()
    with connect() as db:
        scope(db, p, body)
        with guardrail_counts() as counts:
            query = redact(body.query.strip())
        if not query:
            raise HTTPException(422, "Enter a research question")
        db.execute(
            "INSERT INTO runs(id,project_id,folder_id,query,status,config) VALUES(?,?,?,?,'queued',?)",
            (i, p, body.folder_id, query, json.dumps(config)),
        )
        for category, count in counts.items():
            db.execute(
                "INSERT INTO events(run_id,stage) VALUES(?,?)",
                (i, f"Redacted {diagnostics.category(category)} ({count})"),
            )
    workflow.pool.submit(workflow.run_worker, i)
    return {"id": i, "status": "queued"}


@router.get("/projects/{p}/runs/{i}")
def get_run(p: str, i: str):
    with connect() as db:
        db.execute("BEGIN")
        row = require(db, "runs", i, p)
        row["config"] = json.loads(row["config"])
        row["plan"] = json.loads(row["plan"])
        row["diagnostics"] = diagnostics.snapshot(db, i)
        decision = db.execute("SELECT payload,created FROM decisions WHERE run_id=?", (i,)).fetchone()
        row["decision"] = (
            {"action": json.loads(decision["payload"]).get("action", "approved"), "created": decision["created"]}
            if decision else None
        )
        row["events"] = [
            dict(r)
            for r in db.execute(
                "SELECT seq,stage,elapsed,created FROM events WHERE run_id=? ORDER BY seq", (i,)
            )
        ]
        return sanitize(row)


@router.get("/projects/{p}/runs/{i}/diagnostics")
def run_diagnostics(p: str, i: str):
    with connect() as db:
        if not db.execute("SELECT 1 FROM runs WHERE id=? AND project_id=?", (i, p)).fetchone():
            raise HTTPException(404, "Run unavailable in this project")
        return diagnostics.snapshot(db, i)


@router.get("/projects/{p}/runs/{i}/events")
async def events(p: str, i: str, after: int = 0, last_event_id: Annotated[int, Header()] = 0):
    get_run(p, i)

    async def stream():
        cursor = max(0, after, last_event_id)
        while True:
            row = get_run(p, i)
            for ev in row["events"]:
                if ev["seq"] > cursor:
                    cursor = ev["seq"]
                    yield "id: " + str(cursor) + "\ndata: " + json.dumps(ev) + "\n\n"
            yield "data: " + json.dumps({"status": row["status"]}) + "\n\n"
            if row["status"] in {"completed", "failed", "cancelled", "awaiting_review"}:
                break
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/projects/{p}/runs/{i}/review")
def decide(p: str, i: str, body: Review):
    with guardrail_counts() as review_counts:
        angles = [redact(v.strip()) for v in body.angles]
    if any(not a or len(a) > 350 for a in angles) or len({a.casefold() for a in angles}) != len(angles):
        raise HTTPException(422, "Enter one to six distinct angles up to 350 characters each")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = require(db, "runs", i, p)
        config = json.loads(row["config"])
        config.update(body.model_dump(exclude={"angles"}, exclude_unset=True, exclude_none=False))
        if not config["mode"]:
            raise HTTPException(422, "Choose a source mode")
        if config["mode"] == "web":
            config.update(document_ids=[], cloud_documents=False)
        config["document_ids"] = sorted(set(config["document_ids"]))
        updates = {k: config[k] for k in ("folder_id", "include_subfolders", "document_ids", "mode", "cloud_documents")}
        payload = {"action": "approved", "angles": angles, "scope": updates}
        previous = db.execute("SELECT payload FROM decisions WHERE run_id=?", (i,)).fetchone()
        if previous:
            prior = json.loads(previous[0])
            if (prior.get("action", "approved") == "approved" and prior["angles"] == angles
                    and all(updates[k] == v for k, v in prior["scope"].items())):
                return {"id": i, "status": row["status"]}
            raise HTTPException(409, "A different review decision was already recorded")
        if row["status"] != "awaiting_review":
            raise HTTPException(409, "This run is not awaiting review")
        scope(db, p, Scope.model_validate(config))
        db.execute(
            "INSERT INTO decisions(run_id,payload) VALUES(?,?)",
            (i, json.dumps(payload)),
        )
        db.execute(
            "UPDATE runs SET status='queued',config=?,folder_id=?,plan=? WHERE id=?",
            (json.dumps(config), config["folder_id"], json.dumps(angles), i),
        )
        db.execute("INSERT INTO events(run_id,stage) VALUES(?, 'Plan approved')", (i,))
        db.executemany("INSERT INTO events(run_id,stage) VALUES(?,?)", [
            (i, f"Redacted {diagnostics.category(label)} ({count})") for label, count in review_counts.items()
        ])
    workflow.pool.submit(workflow.run_worker, i)
    return {"id": i, "status": "queued"}


@router.post("/projects/{p}/runs/{i}/cancel")
def cancel(p: str, i: str):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = require(db, "runs", i, p)
        changed = db.execute(
            "UPDATE runs SET status='cancelled' WHERE id=? AND status IN ('awaiting_review','running','queued')",
            (i,),
        ).rowcount
        if changed:
            db.execute("INSERT INTO events(run_id,stage) VALUES(?, 'Cancelled')", (i,))
            if row["status"] == "awaiting_review":
                db.execute("INSERT INTO decisions(run_id,payload) VALUES(?,?)",
                           (i, json.dumps({"action": "cancelled"})))
        return require(db, "runs", i, p)["status"]


@router.get("/projects/{p}/reports/{i}")
def report(p: str, i: str):
    with connect() as db:
        row = require(db, "reports", i, p)
        return sanitize({**json.loads(row["payload"]), "title": row["title"]})


@router.post("/projects/{p}/import")
def import_reports(p: str, body: Import):
    import hashlib

    with connect() as db:
        require(db, "projects", p, p)
        for r in body.reports:
            if not isinstance(r.get("markdown"), str) or len(r["markdown"]) > 500000:
                raise HTTPException(422, "Invalid report")
            i = hashlib.sha256((p + str(r.get("id", r["markdown"]))).encode()).hexdigest()
            inserted = db.execute(
                "INSERT OR IGNORE INTO import_receipts(report_id,project_id) VALUES(?,?)", (i, p)
            ).rowcount
            if not inserted:
                continue
            title = redact(str(r.get("title", "Imported report"))[:160])
            sources = browser_sources(r)
            payload = sanitize(
                {
                    "id": i,
                    "title": title,
                    "query": title,
                    "created": str(r.get("created", ""))[:45],
                    "markdown": r["markdown"],
                    "sources": sources,
                    **saved_analysis(r),
                }
            )
            db.execute(
                "INSERT OR IGNORE INTO reports(id,project_id,title,payload) VALUES(?,?,?,?)",
                (i, p, title, json.dumps(payload)),
            )
    return {"imported": True}


def browser_sources(report):
    items = report.get("sources", [])
    if not isinstance(items, list):
        raise HTTPException(422, "Invalid saved source list")
    sources = []
    for item in items[:200]:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        url = item["url"]
        try:
            parsed = urlsplit(url)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
                    or len(url) > 4096 or url_contains_private_data(url)):
                continue
        except ValueError:
            continue
        sources.append({k: item[k] for k in ("id", "title", "url", "domain", "tier", "fetched", "snippet", "excerpt")
                        if k in item and isinstance(item[k], (str, bool))})
    return sources


@router.post("/history/sanitize")
def sanitize_history(body: Import):
    reports = []
    for item in body.reports:
        if not isinstance(item.get("markdown"), str) or len(item["markdown"]) > 500_000:
            raise HTTPException(422, "Invalid saved report")
        safe = {k: item[k] for k in ("id", "title", "query", "created", "markdown", "stats") if k in item}
        safe.update(saved_analysis(item))
        safe["sources"] = browser_sources(item)
        reports.append(sanitize(safe))
    return reports


@router.get("/projects/{p}/reports/{i}/export")
def export_report(p: str, i: str):
    saved = report(p, i)
    return Response(
        saved["markdown"],
        media_type="text/markdown",
        headers={
            "Content-Disposition": "attachment; filename=research-report.md",
            "Cache-Control": "no-store",
        },
    )


@router.get("/projects/{p}/documents/{i}/original")
def download_original(p: str, i: str):
    with connect() as db:
        row = require(db, "documents", i, p)
    return FileResponse(
        documents.original_path(row["storage_key"]),
        filename=row["name"],
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
