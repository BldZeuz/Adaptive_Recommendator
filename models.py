from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, model_validator

CompetencyKey = Literal["foundational_reading", "reading_fluency", "reading_comprehension"]
Difficulty = Literal["easy", "medium", "hard"]

class CompetencyState(BaseModel):
    proficiency: float | None = Field(default=None, ge=0, le=100)
    difficulty: Difficulty | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    attempt_count: int = Field(default=0, ge=0)

class AssessmentScores(BaseModel):
    foundational_reading: float | None = Field(default=None, ge=0, le=100)
    reading_fluency: float | None = Field(default=None, ge=0, le=100)
    reading_comprehension: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def require_at_least_one_score(self):
        if all(getattr(self, k) is None for k in ("foundational_reading", "reading_fluency", "reading_comprehension")):
            raise ValueError("At least one assessment competency score is required.")
        return self

class InitializeRequest(BaseModel):
    student_id: str | int
    grade: int = Field(ge=1, le=3)
    assessment_scores: AssessmentScores
    last_competency: CompetencyKey | None = None

class Performance(BaseModel):
    accuracy_score: float | None = Field(default=None, ge=0, le=100)
    speed_score: float | None = Field(default=None, ge=0, le=100)
    prosody_score: float | None = Field(default=None, ge=0, le=100)
    comprehension_score: float | None = Field(default=None, ge=0, le=100)

class CompletedActivity(BaseModel):
    activity_id: str | int | None = None
    bundle_id: str | int | None = None
    competency: CompetencyKey
    difficulty: Difficulty

class HistoryAttempt(BaseModel):
    competency: CompetencyKey
    difficulty: Difficulty
    score: float = Field(ge=0, le=100)
    activity_id: str | int | None = None

class CurrentState(BaseModel):
    foundational_reading: CompetencyState
    reading_fluency: CompetencyState
    reading_comprehension: CompetencyState

class RecommendRequest(BaseModel):
    student_id: str | int
    grade: int = Field(ge=1, le=3)
    completed_activity: CompletedActivity
    performance: Performance
    current_state: CurrentState
    recent_history: list[HistoryAttempt] = Field(default_factory=list)

class Recommendation(BaseModel):
    competency: CompetencyKey
    difficulty: Difficulty | None
    reason_codes: list[str]
    proficiency: float | None = None

class CompletedCompetencyUpdate(BaseModel):
    competency: CompetencyKey
    previous_proficiency: float | None
    attempt_score: float
    updated_proficiency: float
    previous_difficulty: Difficulty | None
    updated_difficulty: Difficulty
    difficulty_decision: Literal["move_up", "stay", "move_down", "initialize"]
    confidence: float
    reason_codes: list[str]

class InitializeResponse(BaseModel):
    student_id: str | int
    grade: int
    competency_states: CurrentState
    next_recommendation: Recommendation

class RecommendResponse(BaseModel):
    student_id: str | int
    grade: int
    completed_competency_update: CompletedCompetencyUpdate
    updated_state: CurrentState
    next_recommendation: Recommendation
