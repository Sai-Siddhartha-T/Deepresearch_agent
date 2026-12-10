"""Tunable settings for the deep research pipeline."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True, slots=True)
class Settings:
    """Budget and behaviour knobs.

    Every value can be overridden with an environment variable so the same
    code path works for a quick demo run and for a deeper offline batch.
    """

    # Models (primary first, fallback second).
    primary_model: str = "gemini-3.5-flash-lite"
    fallback_model: str = "gemini-3.1-flash-lite"

    # Planning
    num_angles: int = 4
    discovery_results: int = 8

    # Deep dives
    results_per_angle: int = 6
    fetch_top_n: int = 3
    max_content_chars: int = 6000

    # Network behaviour
    page_timeout: float = 15.0
    search_min_interval: float = 1.0
    search_timeout: float = 20.0

    # Concurrency
    max_parallel_angles: int = 4
    fetch_concurrency: int = 6
    llm_concurrency: int = 3

    # Which model the UI asked for: "primary" (with fallback) or "fallback".
    model_preference: str = "primary"

    def __post_init__(self):
        limits = {"num_angles": (1, 6), "discovery_results": (1, 16), "results_per_angle": (1, 12),
                  "fetch_top_n": (0, 8), "max_content_chars": (1, 12000), "page_timeout": (0.1, 60),
                  "search_timeout": (0.1, 60), "search_min_interval": (0, 30),
                  "max_parallel_angles": (1, 6), "fetch_concurrency": (1, 12), "llm_concurrency": (1, 6)}
        for key, (minimum, maximum) in limits.items():
            value = getattr(self, key)
            if not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"Configure {key} between {minimum} and {maximum}.")

    @classmethod
    def from_env(cls) -> Settings:
        # ``slots=True`` turns class attributes into member descriptors, so the
        # defaults have to be read from an instance.
        base = cls()
        return cls(
            primary_model=os.getenv("RESEARCH_PRIMARY_MODEL") or base.primary_model,
            fallback_model=os.getenv("RESEARCH_FALLBACK_MODEL") or base.fallback_model,
            num_angles=_env_int("RESEARCH_NUM_ANGLES", base.num_angles),
            discovery_results=_env_int("RESEARCH_DISCOVERY_RESULTS", base.discovery_results),
            results_per_angle=_env_int("RESEARCH_RESULTS_PER_ANGLE", base.results_per_angle),
            fetch_top_n=_env_int("RESEARCH_FETCH_TOP_N", base.fetch_top_n),
            max_content_chars=_env_int("RESEARCH_MAX_CONTENT_CHARS", base.max_content_chars),
            page_timeout=_env_float("RESEARCH_PAGE_TIMEOUT", base.page_timeout),
            search_min_interval=_env_float("RESEARCH_SEARCH_MIN_INTERVAL", base.search_min_interval),
            search_timeout=_env_float("RESEARCH_SEARCH_TIMEOUT", base.search_timeout),
            max_parallel_angles=_env_int("RESEARCH_MAX_PARALLEL_ANGLES", base.max_parallel_angles),
            fetch_concurrency=_env_int("RESEARCH_FETCH_CONCURRENCY", base.fetch_concurrency),
            llm_concurrency=_env_int("RESEARCH_LLM_CONCURRENCY", base.llm_concurrency),
            model_preference=os.getenv("RESEARCH_MODEL_PREFERENCE") or base.model_preference,
        )
