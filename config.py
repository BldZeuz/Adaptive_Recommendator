from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    app_name: str = "Adaptive Reading Recommender API"
    version: str = "1.0.0"
    app_api_key: str = os.getenv("APP_API_KEY", "").strip()
    ema_alpha: float = float(os.getenv("EMA_ALPHA", "0.30"))
    easy_max: float = float(os.getenv("EASY_MAX", "59"))
    medium_max: float = float(os.getenv("MEDIUM_MAX", "79"))
    significant_gap: float = float(os.getenv("SIGNIFICANT_GAP", "10"))
    max_same_competency_in_row: int = int(os.getenv("MAX_SAME_COMPETENCY_IN_ROW", "2"))
    level_change_evidence_count: int = int(os.getenv("LEVEL_CHANGE_EVIDENCE_COUNT", "2"))
    initial_confidence: float = float(os.getenv("INITIAL_CONFIDENCE", "0.60"))
    confidence_step: float = float(os.getenv("CONFIDENCE_STEP", "0.08"))
    confidence_max: float = float(os.getenv("CONFIDENCE_MAX", "0.95"))
    foundational_weights: dict[str, float] = field(default_factory=lambda: {"accuracy_score": 0.80, "speed_score": 0.20})
    fluency_weights: dict[str, float] = field(default_factory=lambda: {"accuracy_score": 0.40, "speed_score": 0.35, "prosody_score": 0.25})
    comprehension_weights: dict[str, float] = field(default_factory=lambda: {"comprehension_score": 1.00})


settings = Settings()
