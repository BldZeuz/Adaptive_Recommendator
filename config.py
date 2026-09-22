from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = "MATATAG Adaptive Reading Recommender API"
    version: str = "2.0.0"
    policy_version: str = "subdomain-adaptation-v2.0"
    app_api_key: str = os.getenv("APP_API_KEY", "").strip()

    # Proficiency is a smoothed application estimate, not an official CRLA or
    # Phil-IRI classification.
    ema_alpha: float = float(os.getenv("EMA_ALPHA", "0.30"))
    initial_easy_max: float = float(os.getenv("INITIAL_EASY_MAX", "59"))
    initial_medium_max: float = float(os.getenv("INITIAL_MEDIUM_MAX", "84"))

    # Difficulty changes require repeated evidence at the currently assigned
    # difficulty. These are explicit application policy values.
    promote_threshold: float = float(os.getenv("PROMOTE_THRESHOLD", "85"))
    support_threshold: float = float(os.getenv("SUPPORT_THRESHOLD", "60"))
    level_change_evidence_count: int = int(
        os.getenv("LEVEL_CHANGE_EVIDENCE_COUNT", "2")
    )

    significant_gap: float = float(os.getenv("SIGNIFICANT_GAP", "10"))
    max_same_subdomain_in_row: int = int(
        os.getenv("MAX_SAME_SUBDOMAIN_IN_ROW", "2")
    )
    initial_confidence: float = float(os.getenv("INITIAL_CONFIDENCE", "0.60"))
    confidence_step: float = float(os.getenv("CONFIDENCE_STEP", "0.08"))
    confidence_max: float = float(os.getenv("CONFIDENCE_MAX", "0.95"))

    # Attempts with these Reading API flags should be retried and must not
    # update proficiency.
    blocking_quality_flags: tuple[str, ...] = (
        "no_recognized_speech",
        "low_asr_confidence",
        "very_short_recording",
        "low_active_speech_ratio",
    )


settings = Settings()
