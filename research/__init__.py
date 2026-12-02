"""Deep research pipeline: DuckDuckGo discovery, parallel deep dives, synthesis."""

from .config import Settings
from .models import Intent, IntentKind, ResearchAngle, ResearchReport, Source
from .pipeline import ResearchPipeline

__all__ = [
    "Intent",
    "IntentKind",
    "ResearchAngle",
    "ResearchPipeline",
    "ResearchReport",
    "Settings",
    "Source",
]
