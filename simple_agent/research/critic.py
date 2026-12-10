"""Post-draft claim review. File-containing runs stay on the local comparison path."""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from .llm import ResearchLLM


class Verdict(BaseModel):
    claimId: str
    status: Literal["verified", "weak", "contested"]
    opposingSources: list[str] = Field(default_factory=list)
    criticNote: str


class SavedReview(Verdict):
    claim: str
    line: int = Field(ge=1)
    sources: list[str]
    quote: str


class Delta(BaseModel):
    kind: Literal["updates", "confirms", "contradicts"]
    fileSource: str
    webSource: str
    fileClaim: str
    webClaim: str


class Analysis(BaseModel):
    version: Literal[1]
    provider: str
    reviews: list[SavedReview]
    delta: list[Delta] | None


def saved_analysis(report):
    from pydantic import ValidationError

    try:
        return {"analysis": Analysis.model_validate(report.get("analysis")).model_dump()}
    except ValidationError:
        return {}


async def review_report(markdown, findings, sources, mode, model_preference="primary", *, cloud_documents=False):
    from .workflow import comparison_pairs

    lookup = {s["id"]: s for s in sources}
    lines = markdown.splitlines()
    reviews, evidence = [], []
    for f in findings:
        claim = f["claim"].strip()
        ids = [i for i in f["source_ids"] if i in lookup]
        matches = [(n, text) for n, text in enumerate(lines, 1) if claim and claim in text]
        line = next((n for n, text in matches if all(f"[{i}]" in text for i in ids)),
                    matches[0][0] if matches else None)
        if not line or any(r["claim"] == claim and r["sources"] == ids for r in reviews):
            continue
        quote = (f.get("quote") or "").strip()
        matched = bool(f.get("verified") and quote)
        entailed = matched and claim.casefold().strip(".") in quote.casefold()
        note = ("The quoted passage states this claim." if entailed else
                "Check whether the passage supports the full inference.")
        if len(ids) == 1:
            note += " Only one source is cited."
        reviews.append(dict(claimId=f"C{len(reviews)+1}", claim=claim, line=line,
                            sources=ids, quote=quote, status="verified" if entailed else "weak",
                            opposingSources=[], criticNote=note))
        evidence.append({**f, "source_ids": ids})

    pairs = {(id(a), id(b)) for a, b in comparison_pairs(evidence)}
    delta = []
    for j, right in enumerate(reviews):
        for i, left in enumerate(reviews[:j]):
            differs = (id(evidence[i]), id(evidence[j])) in pairs
            years = [set(re.findall(r"\b(?:19|20)\d{2}\b", r["claim"])) for r in (left, right)]
            if all(years) and years[0].isdisjoint(years[1]):
                differs = False
            agrees = left["claim"].casefold() == right["claim"].casefold()
            for a in left["sources"]:
                for b in right["sources"]:
                    if a == b:
                        continue
                    mixed = bool(lookup[a].get("document_id")) != bool(lookup[b].get("document_id"))
                    file, web = (a, b) if lookup[a].get("document_id") else (b, a)
                    web_review = right if web == b else left
                    revised = mixed and differs and re.search(r"\b(revised|supersedes|updated)\b", web_review["claim"], re.I)
                    if mixed and mode == "hybrid" and (agrees or differs):
                        delta.append(dict(kind="updates" if revised else "confirms" if agrees else "contradicts",
                                          fileSource=file, webSource=web, fileClaim=(left if file == a else right)["claimId"],
                                          webClaim=web_review["claimId"]))
                    if differs and not revised:
                        for r, other in ((left, b), (right, a)):
                            r["status"] = "contested"
                            if other not in r["opposingSources"]:
                                r["opposingSources"].append(other)
                            r["criticNote"] = "Comparable claims differ. Check the period, units and scope."
    provider = "local evidence rules"
    if (mode == "web" or cloud_documents) and reviews:
        try:
            llm = ResearchLLM(model_preference=model_preference)
            agent = llm._agent("critic", list[Verdict], "Independently red-team each draft claim. Check logical leaps, single-source reliance and direct contradictions. Cite only supplied opposing source IDs. Explain each verdict. Mere topical similarity is insufficient.")
            verdicts = await llm._run(agent, json.dumps({"claims": reviews, "passages": [
                {"id": s["id"], "text": (s.get("content") or s.get("excerpt") or s.get("snippet") or "")[:1600]} for s in sources]}))
            by_id = {v.claimId: v for v in verdicts}
            if set(by_id) != {r["claimId"] for r in reviews}:
                raise ValueError("Incomplete critic response")
            for r in reviews:
                v = by_id[r["claimId"]]
                opposing = [i for i in v.opposingSources if i in lookup and i not in r["sources"]]
                if v.status == "contested" and not opposing:
                    continue
                r.update(status=v.status, opposingSources=opposing, criticNote=v.criticNote)
            provider = "model critic"
        except Exception:
            provider = "local evidence rules (model critic unavailable)"
    return {"version": 1, "provider": provider, "reviews": reviews, "delta": delta if mode == "hybrid" else None}
