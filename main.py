from __future__ import annotations

import hmac
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException

from config import settings
from engine import (
    GRADE_SUBDOMAINS,
    calculate_attempt_score,
    initial_state_from_scores,
    recommendation_for_state,
    update_subdomain_state,
    validate_grade_subdomains,
)
from models import (
    ActivitySelectionQuery,
    CompletedSubdomainUpdate,
    HistoryAttempt,
    InitializeRequest,
    InitializeResponse,
    RecommendRequest,
    RecommendResponse,
    Recommendation,
    Subdomain,
)


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Deterministic Grade 1-3 recommender using MATATAG reading subdomains, "
        "curriculum-tagged activities, and Reading API v4 measurements."
    ),
)


def require_app_key(
    x_app_key: str | None = Header(default=None, alias="X-App-Key"),
) -> None:
    if not settings.app_api_key:
        return
    if x_app_key is None or not hmac.compare_digest(x_app_key, settings.app_api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing X-App-Key.")


def build_recommendation(
    *,
    grade: int,
    subdomain: Subdomain,
    difficulty: str,
    proficiency: float | None,
    reason_codes: list[str],
) -> Recommendation:
    return Recommendation(
        subdomain=subdomain,
        difficulty=difficulty,
        proficiency=proficiency,
        reason_codes=reason_codes,
        activity_query=ActivitySelectionQuery(
            grade=grade,
            subdomain=subdomain,
            difficulty=difficulty,
        ),
    )


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "name": settings.app_name,
        "version": settings.version,
        "policy_version": settings.policy_version,
        "status": "ok",
        "docs": "/docs",
        "workflow": (
            "generator tags -> activity result -> subdomain update -> "
            "next subdomain and selected difficulty"
        ),
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "adaptive-recommender",
        "version": settings.version,
        "policy_version": settings.policy_version,
        "engine": "deterministic-rule-based",
        "llm_required": False,
        "api_key_configured": bool(settings.app_api_key),
    }


@app.get("/metadata")
def metadata() -> dict[str, Any]:
    return {
        "grades": [1, 2, 3],
        "subdomains_by_grade": {
            str(grade): subdomains for grade, subdomains in GRADE_SUBDOMAINS.items()
        },
        "difficulty_levels": ["easy", "medium", "hard"],
        "measurement_profiles": [
            "oral_word_accuracy",
            "oral_passage_fluency",
            "backend_scored",
        ],
        "policy": {
            "difficulty_is": "selected activity demand",
            "wcpm": "diagnostic only until locally calibrated",
            "prosody": "experimental diagnostic only",
            "classification": "formative application estimate, not official CRLA/Phil-IRI",
        },
    }


@app.get("/config", dependencies=[Depends(require_app_key)])
def config() -> dict[str, Any]:
    return {
        "version": settings.version,
        "policy_version": settings.policy_version,
        "ema_alpha": settings.ema_alpha,
        "initial_placement_thresholds": {
            "easy_max": settings.initial_easy_max,
            "medium_max": settings.initial_medium_max,
        },
        "difficulty_evidence": {
            "promote_threshold": settings.promote_threshold,
            "support_threshold": settings.support_threshold,
            "required_attempts": settings.level_change_evidence_count,
        },
        "significant_gap": settings.significant_gap,
        "max_same_subdomain_in_row": settings.max_same_subdomain_in_row,
        "blocking_quality_flags": list(settings.blocking_quality_flags),
    }


@app.post(
    "/initialize",
    response_model=InitializeResponse,
    dependencies=[Depends(require_app_key)],
)
def initialize(payload: InitializeRequest) -> InitializeResponse:
    try:
        state = initial_state_from_scores(
            payload.grade,
            payload.assessment_scores,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    history: list[HistoryAttempt] = []
    if payload.last_subdomain is not None:
        if payload.last_subdomain not in state:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Subdomain '{payload.last_subdomain}' is not available "
                    f"for Grade {payload.grade}."
                ),
            )
        selected = state[payload.last_subdomain]
        if selected.proficiency is not None:
            history.append(
                HistoryAttempt(
                    subdomain=payload.last_subdomain,
                    difficulty=selected.difficulty or "easy",
                    score=selected.proficiency,
                )
            )

    subdomain, difficulty, proficiency, reasons = recommendation_for_state(
        grade=payload.grade,
        state=state,
        recent_history=history,
    )
    recommendation = build_recommendation(
        grade=payload.grade,
        subdomain=subdomain,
        difficulty=difficulty,
        proficiency=proficiency,
        reason_codes=["INITIAL_PLACEMENT", *reasons],
    )
    return InitializeResponse(
        student_id=payload.student_id,
        grade=payload.grade,
        subdomain_states=state,
        next_recommendation=recommendation,
        policy_version=settings.policy_version,
    )


@app.post(
    "/recommend",
    response_model=RecommendResponse,
    dependencies=[Depends(require_app_key)],
)
def recommend(payload: RecommendRequest) -> RecommendResponse:
    try:
        validate_grade_subdomains(
            payload.grade,
            set(payload.current_state),
            require_complete=True,
        )
        validate_grade_subdomains(
            payload.grade,
            {item.subdomain for item in payload.recent_history},
            require_complete=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    activity = payload.completed_activity
    if activity.subdomain not in GRADE_SUBDOMAINS[payload.grade]:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Subdomain '{activity.subdomain}' is not available "
                f"for Grade {payload.grade}."
            ),
        )

    try:
        evaluation = calculate_attempt_score(
            subdomain=activity.subdomain,
            activity_type=activity.activity_type,
            performance=payload.performance,
        )
        updated_state, info = update_subdomain_state(
            state=payload.current_state,
            subdomain=activity.subdomain,
            completed_difficulty=activity.difficulty,
            evaluation=evaluation,
            recent_history=payload.recent_history,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    next_history = list(payload.recent_history)
    if evaluation.accepted and evaluation.score is not None:
        next_history.append(
            HistoryAttempt(
                subdomain=activity.subdomain,
                competency_code=activity.competency_code,
                difficulty=activity.difficulty,
                score=evaluation.score,
                activity_id=activity.activity_id,
                accepted=True,
            )
        )

    if not evaluation.accepted:
        selected = updated_state[activity.subdomain]
        next_subdomain = activity.subdomain
        next_difficulty = selected.difficulty or activity.difficulty
        next_proficiency = selected.proficiency
        next_reasons = [
            "RETRY_REJECTED_ATTEMPT",
            "PROFICIENCY_NOT_UPDATED",
        ]
    else:
        try:
            (
                next_subdomain,
                next_difficulty,
                next_proficiency,
                next_reasons,
            ) = recommendation_for_state(
                grade=payload.grade,
                state=updated_state,
                recent_history=next_history,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    measurements = payload.performance.measurements
    diagnostic_metrics = {
        "wcpm": measurements.wcpm,
        "experimental_prosody_indicator": (
            measurements.experimental_prosody_indicator
        ),
    }
    completed_update = CompletedSubdomainUpdate(
        subdomain=activity.subdomain,
        competency_code=activity.competency_code,
        attempt_accepted=bool(info["attempt_accepted"]),
        previous_proficiency=info["previous_proficiency"],
        attempt_score=info["attempt_score"],
        updated_proficiency=info["updated_proficiency"],
        previous_difficulty=info["previous_difficulty"],
        updated_difficulty=info["updated_difficulty"],
        difficulty_decision=info["difficulty_decision"],
        confidence=info["confidence"],
        reason_codes=info["reason_codes"],
        diagnostic_metrics=diagnostic_metrics,
    )
    recommendation = build_recommendation(
        grade=payload.grade,
        subdomain=next_subdomain,
        difficulty=next_difficulty,
        proficiency=next_proficiency,
        reason_codes=next_reasons,
    )
    return RecommendResponse(
        student_id=payload.student_id,
        grade=payload.grade,
        completed_subdomain_update=completed_update,
        updated_state=updated_state,
        next_recommendation=recommendation,
        policy_version=settings.policy_version,
    )
