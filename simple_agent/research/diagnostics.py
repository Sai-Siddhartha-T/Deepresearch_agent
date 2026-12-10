"""Numeric per-run telemetry. Never retain provider inputs, URLs or exception text."""

import json
import re
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

from .privacy import guardrail_counts
from .workspace_db import connect

USAGE = ("searches", "retry_count", "model_calls", "input_tokens", "output_tokens")
STAGES = {"classify", "plan", "review", "retrieve", "analyze", "validate", "synthesize", "save"}
_usage = ContextVar("stage_usage", default=None)


def record(key, amount=1):
    counts = _usage.get()
    if counts is not None and key in USAGE and type(amount) is int and amount >= 0:
        counts[key] += amount


def category(label):
    return label if label in {"EMAIL", "SECRET", "PAYMENT", "NATIONAL_ID", "PHONE", "IDENTIFIER"} else "CUSTOM"


@contextmanager
def measure(run_id, stage, transaction=None):
    if stage not in STAGES:
        raise ValueError("Unknown research stage")
    counts = Counter()
    token = _usage.set(counts)
    started = time.monotonic()
    try:
        with guardrail_counts() as redactions:
            yield
    finally:
        elapsed = time.monotonic() - started
        _usage.reset(token)
        with (nullcontext(transaction) if transaction is not None else connect()) as db:
            # The project may have been deleted after cancellation.
            db.execute("""INSERT INTO stage_usage(run_id,stage,elapsed,usage)
                          SELECT id,?,?,? FROM runs WHERE id=?""",
                       (stage, elapsed, json.dumps(counts), run_id))
            for label, n in redactions.items():
                db.execute("""INSERT INTO events(run_id,stage) SELECT id,? FROM runs WHERE id=?""",
                           (f"Redacted {category(label)} ({n})", run_id))


def snapshot(db, run_id):
    stages = []
    usage = dict(searches=0, model_calls=0, retry_count=0, input_tokens=None, output_tokens=None)
    for row in db.execute("SELECT stage,elapsed,usage FROM stage_usage WHERE run_id=? ORDER BY rowid", (run_id,)):
        stages.append({"stage": row["stage"], "seconds": round(row["elapsed"], 4)})
        for key, value in json.loads(row["usage"]).items():
            if key in USAGE:
                usage[key] = (usage[key] or 0) + value
    guardrails = Counter()
    for (label,) in db.execute("SELECT stage FROM events WHERE run_id=? AND stage LIKE 'Redacted %'", (run_id,)):
        match = re.fullmatch(r"Redacted ([A-Z_]+) \((\d+)\)", label)
        if match:
            guardrails[category(match[1])] += int(match[2])
    return {"stages": stages, "usage": usage, "guardrails": dict(guardrails)}
