"""Markdown rendering for a :class:`ResearchReport`."""

from __future__ import annotations

from .models import Evidence, ResearchReport, Source
from .privacy import redact


def _cite(ids: list[str], source_map: dict[str, Source]) -> str:
    links: list[str] = []
    for source_id in ids:
        source = source_map.get(source_id)
        if source is None:
            continue
        title = " ".join(source.title.split())
        if len(title) > 60:
            title = title[:57].rstrip() + "..."
        title = title.replace("[", "(").replace("]", ")")
        links.append(f"[{source_id}: {title}](<{source.url}>)")
    return ", ".join(links)


def _evidence_line(item: Evidence, source_map: dict[str, Source]) -> str:
    cites = _cite(item.source_ids, source_map)
    confidence = item.confidence
    if item.verified:
        badge = "exact quote matched"
    else:
        badge = "no exact quote match"
    line = f"- {item.claim.strip()} — {cites} _(confidence: {confidence}, {badge})_"
    if item.quote:
        quote = redact(item.quote.strip())
        if "[REDACTED_" in quote:
            line += f"\n  > Redacted excerpt: {quote}"
        else:
            line += f'\n  > "{quote}"' 
    return line


def render_markdown(report: ResearchReport, *, include_sources: bool = True) -> str:
    source_map = report.source_map()
    generated = report.generated_at.strftime("%Y-%m-%d %H:%M UTC")
    stats = report.stats

    lines: list[str] = []
    lines.append(f"# Deep Research Report: {report.intent.subject}")
    lines.append("")
    meta_bits = [
        f"**Query:** {report.query}",
        f"**Detected:** {report.intent.kind.value}"
        + (f" — {report.intent.ticker}" if report.intent.ticker else ""),
        f"**Generated:** {generated}",
        f"**Coverage:** {len(report.sections)} angles · {stats.sources} sources "
        f"({stats.sources_fetched} fetched) · {stats.claims} claims "
        f"({stats.claims_verified} quote-verified"
        + (f", {stats.claims_dropped} uncited dropped" if stats.claims_dropped else "")
        + f") · {stats.searches} searches · {stats.elapsed_seconds:.0f}s",
    ]
    lines.extend(meta_bits)
    cited = {i for section in report.sections for finding in section.evidence for i in finding.source_ids if i in source_map}
    tiers = {tier: sum(source_map[i].tier.value == tier for i in cited) for tier in ("primary", "reputable", "other")}
    gaps = {q for section in report.sections for q in section.open_questions}
    lines.append(f"**Evidence quality:** {len(cited)} of {len(source_map)} supplied web sources cited "
                 f"({tiers['primary']} primary, {tiers['reputable']} reputable, {tiers['other']} other). "
                 f"{stats.claims - stats.claims_verified} cited findings without an exact quote match, "
                 f"{len(report.conflicts)} conflict flags, {len(gaps)} open questions.")
    if report.intent.context:
        lines.append("**Context:** " + ", ".join(report.intent.context))
    lines.append("")

    lines.append("## Executive summary")
    lines.append("")
    lines.append(report.executive_summary.strip() or "_No summary produced._")
    lines.append("")

    if report.key_takeaways:
        lines.append("### Key takeaways")
        lines.append("")
        for item in report.key_takeaways:
            cites = _cite(item.source_ids, source_map)
            suffix = f" — {cites}" if cites else ""
            lines.append(f"- {item.point.strip()}{suffix}")
        lines.append("")

    for section in report.sections:
        lines.append(f"## {section.index}. {section.title}")
        lines.append("")
        if section.summary:
            lines.append(section.summary.strip())
            lines.append("")
        if section.evidence:
            lines.append("**Key findings**")
            lines.append("")
            for item in section.evidence:
                lines.append(_evidence_line(item, source_map))
            lines.append("")
        else:
            lines.append("_No sourced findings were extracted for this angle._")
            lines.append("")
        if section.open_questions:
            lines.append("**Open questions**")
            lines.append("")
            for question in section.open_questions:
                lines.append(f"- {question.strip()}")
            lines.append("")

    lines.append("## Risks and uncertainties")
    lines.append("")
    if report.risks:
        for risk in report.risks:
            cites = _cite(risk.source_ids, source_map)
            suffix = f" — {cites}" if cites else ""
            lines.append(f"- {risk.risk.strip()}{suffix}")
    else:
        lines.append("- No specific risks were surfaced by the collected sources.")
    lines.append("")

    lines.append("## Conflicting information")
    lines.append("")
    if report.conflicts:
        for conflict in report.conflicts:
            cites = _cite(conflict.source_ids, source_map)
            suffix = f" — {cites}" if cites else ""
            lines.append(f"- **{conflict.topic.strip()}:** {conflict.detail.strip()}{suffix}")
    else:
        lines.append("- No direct contradictions were found across the collected sources.")
    lines.append("")

    lines.append("## What to watch next")
    lines.append("")
    if report.watch_next:
        for item in report.watch_next:
            lines.append(f"- {item.strip()}")
    else:
        lines.append("- No follow-up indicators were identified.")
    lines.append("")

    if report.warnings:
        lines.append("## Research notes and limitations")
        lines.append("")
        for warning in report.warnings:
            lines.append(f"- {warning.strip()}")
        lines.append("")

    if include_sources and report.sources:
        lines.append("## Sources")
        lines.append("")
        for source in report.sources:
            flags = source.tier.value
            if source.fetched:
                flags += ", full text"
            lines.append(f"- **[{source.id}]** [{source.title}]({source.url}) — _{flags}_")
            if source.snippet:
                lines.append(f"  - {source.snippet.strip()[:280]}")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "_Method: DuckDuckGo discovery search -> 3-4 planned angles -> one DuckDuckGo "
        "search per angle -> page fetch and extraction -> per-angle extraction with "
        "source-id citations -> cross-section synthesis. Claims without a resolvable "
        "source id are dropped; quotes are checked against the fetched text._"
    )
    return redact("\n".join(lines).strip()) + "\n"
