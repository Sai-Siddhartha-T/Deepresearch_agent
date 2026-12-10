"""Offline passage benchmark. Run with python -m research.evaluate."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import tempfile
import time
from contextlib import contextmanager
from unittest.mock import patch

import numpy as np
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from . import documents, workflow, workspace_db
from .citations import validate_evidence
from .models import Evidence, Source
from .search import DuckDuckGoSearch


def pdf_fixture(*pages):
    """Generate actual text-bearing PDF pages with the project's PDF dependency."""
    pdf = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for line in pages:
        page = pdf.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        content = DecodedStreamObject()
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content.set_data(f"BT /F1 12 Tf 40 700 Td ({escaped}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = pdf._add_object(content)
    buffer = io.BytesIO()
    pdf.write(buffer)
    return buffer.getvalue()


@contextmanager
def temporary_workspace():
    """Use an isolated temporary store and restore the caller's environment."""
    with tempfile.TemporaryDirectory() as path:
        prior = os.environ.get("FIELDNOTE_DATA_DIR")
        os.environ["FIELDNOTE_DATA_DIR"] = path
        try:
            workspace_db.migrate()
            yield
        finally:
            if prior is None:
                os.environ.pop("FIELDNOTE_DATA_DIR", None)
            else:
                os.environ["FIELDNOTE_DATA_DIR"] = prior


class FixtureSearch(DuckDuckGoSearch):
    async def _raw_search(self, query, limit):
        self.calls += 1
        return [{"title": "Synthetic bulletin", "href": "https://fixture.invalid/bulletin",
                 "body": "The public cobalt forecast is 150 tonnes."}]


def fixture_embedding(text):
    vector = np.zeros(documents.DIM, dtype=np.float32)
    for index, word in enumerate(("cobalt", "shipping", "sulfide", "director", "volcan")):
        vector[index] = float(word in text.casefold())
    return vector / max(1.0, np.linalg.norm(vector))


class FixtureModel:
    # Facts are authored independently of the retrieved text. A wrong page
    # must fail quote matching even when it belongs to the correct document.
    facts = {
        "Compare cobalt production guidance": {
            "forecast-q1.pdf": "Management expects cobalt production of 120 tonnes.",
            "forecast-q2.pdf": "Management revised cobalt production to 160 tonnes.",
            "Synthetic bulletin": "The public cobalt forecast is 150 tonnes.",
        },
        "Sulfide electrolyte capacity": {"battery.md": "Sulfide electrolyte samples retained 91 percent capacity."},
        "How many directors?": {"forecast-q2.pdf": "The company has eight directors."},
    }

    def __init__(self):
        self.input_tokens = self.output_tokens = 0

    def answer(self, query, sources):
        facts = self.facts.get(query, {})
        drafts = [Evidence(claim=facts[s.title], quote=facts[s.title], source_ids=[s.id])
                  for s in sources.values() if s.title in facts]
        # This fixture provider defines a token as a whitespace-separated word.
        self.input_tokens += len(query.split()) + sum(len(s.prompt_block().split()) for s in sources.values())
        self.output_tokens += sum(len(e.model_dump_json().split()) for e in drafts)
        return drafts


def supports(sources, lines, document, page, fact):
    for src in sources:
        if (src["document_id"], src["page"]) != (document, page):
            continue
        citation = f"[{src['id']}]({src['url']})"
        if any(fact in line.lower() and citation in line for line in lines):
            return True
    return False

def evaluate_reports(project, identifiers):
    # Two independently authored accounts disagree about the same trial.
    audit = documents.upload(project, None, "audit.pdf", pdf_fixture(
        "Shipping takes six days.",
        "The cobalt trial produced 90 tonnes.",
    ))
    log = documents.upload(project, None, "trial.pdf", pdf_fixture(
        "The cobalt trial produced 70 tonnes.",
    ))
    for doc in (audit, log):
        documents.index_document(project, doc["id"])

    cases = [
        ("How much cobalt did the trial produce according to the audit and trial log?",
         [(audit["id"], 2, "90 tonnes"), (log["id"], 1, "70 tonnes")], [audit["id"], log["id"]]),
        ("How many directors does the company have?",
         [(identifiers[1], 1, "eight directors")], identifiers),
        ("What volcanic eruption magnitude was recorded?", [], identifiers),
    ]
    samples = []
    for question, expected, scope in cases:
        state = {"query": question, "project": project, "angles": [], "config": {
            "mode": "files", "cloud_documents": False, "folder_id": None,
            "document_ids": scope, "include_subfolders": False,
        }}
        for stage in (workflow.classify, workflow.retrieve, workflow.analyze,
                      workflow.validate, workflow.synthesize):
            state.update(stage(state))
        sections = {}
        heading = ""
        for line in state["markdown"].splitlines():
            if line.startswith("## "):
                heading = line[3:]
            elif line.strip():
                sections.setdefault(heading, []).append(line)

        findings = sections.get("Document findings", [])
        checks = [supports(state["sources"], findings, *answer) for answer in expected]
        comparison = sections.get("Claims to reconcile", [])
        samples.append({
            "question": question,
            "expected_facts": [answer[2] for answer in expected],
            "correctly_cited": checks,
            "conflict_preserved": all(supports(state["sources"], comparison, *answer) for answer in expected)
                if len(expected) == 2 else None,
            "missing_evidence_acknowledged": bool(sections.get("Evidence gaps")) and not findings
                if not expected else None,
            "markdown": state["markdown"],
        })

    citations = [check for sample in samples for check in sample["correctly_cited"]]
    return {
        "provider": workflow.local_provider(),
        "correct_passage_rate": sum(citations) / len(citations),
        "conflict_retention_rate": sum(s["conflict_preserved"] for s in samples
                                       if s["conflict_preserved"] is not None)
                                   / sum(s["conflict_preserved"] is not None for s in samples),
        "gap_acknowledgement_rate": sum(s["missing_evidence_acknowledged"] for s in samples
                                        if s["missing_evidence_acknowledged"] is not None)
                                    / sum(s["missing_evidence_acknowledged"] is not None for s in samples),
        "samples": samples,
    }


def evaluate(embedding="fixture", report_provider="extractive"):
    started = time.perf_counter()
    model = FixtureModel()
    search = FixtureSearch()
    embed = {"local": documents._embed, "fixture": fixture_embedding}[embedding]
    model_id = documents.MODEL if embedding == "local" else "fixture-concept-v1"
    with temporary_workspace(), patch.object(documents, "_embed", embed), patch.object(documents, "MODEL", model_id), patch.dict(os.environ, {"FIELDNOTE_PRIVATE_TERMS": "{}"}):
        project = "benchmark"
        with workspace_db.connect() as db:
            db.execute("INSERT INTO projects VALUES(?,?)", (project, "Synthetic research"))
        fixtures = [
            (
                "forecast-q1.pdf",
                pdf_fixture(
                    "Management expects cobalt production of 120 tonnes.",
                    "Shipping takes six days.",
                ),
            ),
            (
                "forecast-q2.pdf",
                pdf_fixture(
                    "The company has eight directors.",
                    "Management revised cobalt production to 160 tonnes.",
                ),
            ),
            (
                "battery.md",
                b"# Lab notes\nSulfide electrolyte samples retained 91 percent capacity.",
            ),
        ]
        identifiers = []
        for name, data in fixtures:
            doc = documents.upload(project, None, name, data)
            documents.index_document(project, doc["id"])
            identifiers.append(doc["id"])
        questions = [
            ("Compare cobalt production guidance", {(identifiers[0], 1), (identifiers[1], 2)}),
            ("Sulfide electrolyte capacity", {(identifiers[2], None)}),
            ("How many directors?", {(identifiers[1], 1)}),
            ("Tectonic volcanism?", set()),
        ]
        embedding_calls = []

        def measured_embedding(text):
            embedding_calls.append(len(text))
            return embed(text)

        hits = expected = valid = matching = claims = abstain = unknown = 0
        samples = []
        for query, truth in questions:
            passages = documents.retrieve(
                project, None, [], query, limit=3, embedder=measured_embedding
            )
            retrieved = {(p["document_id"], p["page"]) for p in passages}
            hits += len(retrieved & truth)
            expected += len(truth)
            sources = {
                p["chunk_id"]: Source(id=p["chunk_id"], title=p["title"],
                                      url="local:" + p["chunk_id"], content=p["text"])
                for p in passages
            }
            for number, hit in enumerate(asyncio.run(search.search(query)), 1):
                key = f"W{number}"
                sources[key] = Source(id=key, title=hit.title, url=hit.url, snippet=hit.snippet)
            drafts = model.answer(query, sources)
            checked, _ = validate_evidence(drafts, set(sources), sources)
            claims += len(drafts)
            valid += sum(bool(e.source_ids) and all(i in sources for i in e.source_ids) for e in drafts)
            matching += sum(e.verified for e in checked)
            if not truth:
                unknown += 1
                abstain += int(not checked)
            samples.append(
                {
                    "question": query,
                    "findings": len(checked),
                    "web_candidates": len(sources) - len(passages),
                    "retrieved": len(passages),
                    "expected_passages": len(truth),
                    "hits": len(retrieved & truth),
                }
            )
        with patch.dict(os.environ, {"FIELDNOTE_LOCAL_PROVIDER": report_provider}):
            report_quality = evaluate_reports(project, identifiers)
        return {
            "report_quality": report_quality,
            "model": model_id,
            "search_provider": "fixture",
            "generation_provider": "fixture",
            "usage": {"searches": search.calls, "model_calls": len(questions),
                      "input_tokens": model.input_tokens, "output_tokens": model.output_tokens},
            "counts": {"expected_passages": expected, "hits": hits, "draft_findings": claims,
                       "valid_citations": valid, "matched_findings": matching, "unsupported_questions": unknown,
                       "abstentions": abstain},
            "k": 3,
            "local_query_embeddings": len(embedding_calls),
            "recall_at_k": hits / expected,
            "citation_validity": valid / max(1, claims),
            "quote_match_rate": matching / max(1, claims),
            "unsupported_abstention": abstain / unknown,
            "seconds": round(time.perf_counter() - started, 3),
            "samples": samples,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding", choices=("fixture", "local"), default="fixture")
    parser.add_argument("--report-provider", choices=("extractive", "ollama"), default="extractive")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.embedding, args.report_provider), indent=2))
