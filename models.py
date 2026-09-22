from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Subdomain = Literal[
    "Phonological Awareness",
    "Phonics and Word Study",
    "Vocabulary and Word Knowledge",
    "Book and Print Knowledge",
    "Comprehending and Analyzing Text",
]
Difficulty = Literal["easy", "medium", "hard"]
MeasurementProfile = Literal[
    "oral_word_accuracy",
    "oral_passage_fluency",
    "backend_scored",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SubdomainState(StrictModel):
    proficiency: float | None = Field(default=None, ge=0, le=100)
    difficulty: Difficulty | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    attempt_count: int = Field(default=0, ge=0)


class InitializeRequest(StrictModel):
    student_id: str | int
    grade: int = Field(ge=1, le=3)
    assessment_scores: dict[Subdomain, float] = Field(min_length=1)
    last_subdomain: Subdomain | None = None

    @field_validator("assessment_scores")
    @classmethod
    def validate_scores(cls, value: dict[Subdomain, float]) -> dict[Subdomain, float]:
        for score in value.values():
            if not 0 <= score <= 100:
                raise ValueError("assessment scores must be between 0 and 100")
        return value


class AttemptMeasurements(StrictModel):
    word_accuracy_percent: float | None = Field(default=None, ge=0, le=100)
    wcpm: float | None = Field(default=None, ge=0)
    experimental_prosody_indicator: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    comprehension_score: float | None = Field(default=None, ge=0, le=100)
    task_score: float | None = Field(default=None, ge=0, le=100)
    teacher_validated_score: float | None = Field(default=None, ge=0, le=100)


class Performance(StrictModel):
    measurement_profile: MeasurementProfile
    measurements: AttemptMeasurements
    quality_flags: list[str] = Field(default_factory=list)
    scoring_profile_version: str | None = Field(default=None, max_length=100)


class CompletedActivity(StrictModel):
    activity_id: str | int | None = None
    bundle_id: str | int | None = None
    subdomain: Subdomain
    competency_code: str = Field(min_length=1, max_length=100)
    activity_type: str = Field(min_length=1, max_length=100)
    difficulty: Difficulty

    @field_validator("competency_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("activity_type")
    @classmethod
    def normalize_activity_type(cls, value: str) -> str:
        return value.strip().casefold()


class HistoryAttempt(StrictModel):
    subdomain: Subdomain
    difficulty: Difficulty
    score: float = Field(ge=0, le=100)
    competency_code: str | None = None
    activity_id: str | int | None = None
    accepted: bool = True


class RecommendRequest(StrictModel):
    student_id: str | int
    grade: int = Field(ge=1, le=3)
    completed_activity: CompletedActivity
    performance: Performance
    current_state: dict[Subdomain, SubdomainState] = Field(min_length=1)
    recent_history: list[HistoryAttempt] = Field(default_factory=list, max_length=50)


class ActivitySelectionQuery(StrictModel):
    grade: int
    subdomain: Subdomain
    difficulty: Difficulty


class Recommendation(StrictModel):
    subdomain: Subdomain
    difficulty: Difficulty
    proficiency: float | None = None
    reason_codes: list[str]
    activity_query: ActivitySelectionQuery


DifficultyDecision = Literal[
    "move_up",
    "stay",
    "move_down",
    "initialize",
    "retry",
]


class CompletedSubdomainUpdate(StrictModel):
    subdomain: Subdomain
    competency_code: str
    attempt_accepted: bool
    previous_proficiency: float | None
    attempt_score: float | None
    updated_proficiency: float | None
    previous_difficulty: Difficulty | None
    updated_difficulty: Difficulty
    difficulty_decision: DifficultyDecision
    confidence: float
    reason_codes: list[str]
    diagnostic_metrics: dict[str, float | None]


class InitializeResponse(StrictModel):
    student_id: str | int
    grade: int
    subdomain_states: dict[Subdomain, SubdomainState]
    next_recommendation: Recommendation
    policy_version: str


class RecommendResponse(StrictModel):
    student_id: str | int
    grade: int
    completed_subdomain_update: CompletedSubdomainUpdate
    updated_state: dict[Subdomain, SubdomainState]
    next_recommendation: Recommendation
    policy_version: str
