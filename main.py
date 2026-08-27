from __future__ import annotations
from fastapi import Depends, FastAPI, Header, HTTPException
from config import settings
from engine import calculate_attempt_score, initial_state_from_scores, recommendation_for_state, update_competency_state
from models import CompletedCompetencyUpdate, HistoryAttempt, InitializeRequest, InitializeResponse, RecommendRequest, RecommendResponse, Recommendation

app = FastAPI(title=settings.app_name, version=settings.version, description="Deterministic adaptive recommendation service for Grade 1-3 reading intervention.")

def require_app_key(x_app_key: str | None = Header(default=None, alias="X-App-Key")) -> None:
    if settings.app_api_key and x_app_key != settings.app_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-App-Key.")

@app.get("/")
def root():
    return {"name": settings.app_name, "version": settings.version, "status": "ok", "docs": "/docs"}

@app.get("/health")
def health():
    return {"status": "ok", "service": "adaptive-recommender", "version": settings.version, "engine": "deterministic-rule-based", "llm_required": False}

@app.get("/config", dependencies=[Depends(require_app_key)])
def config():
    return {"version": settings.version, "ema_alpha": settings.ema_alpha, "difficulty_thresholds": {"easy_max": settings.easy_max, "medium_max": settings.medium_max}, "significant_gap": settings.significant_gap, "max_same_competency_in_row": settings.max_same_competency_in_row, "level_change_evidence_count": settings.level_change_evidence_count, "weights": {"foundational_reading": settings.foundational_weights, "reading_fluency": settings.fluency_weights, "reading_comprehension": settings.comprehension_weights}}

@app.post("/initialize", response_model=InitializeResponse, dependencies=[Depends(require_app_key)])
def initialize(payload: InitializeRequest):
    scores = payload.assessment_scores
    state = initial_state_from_scores(scores.foundational_reading, scores.reading_fluency, scores.reading_comprehension)
    history = []
    if payload.last_competency is not None:
        selected_state = getattr(state, payload.last_competency)
        if selected_state.proficiency is not None:
            history.append(HistoryAttempt(competency=payload.last_competency, difficulty=selected_state.difficulty or "medium", score=selected_state.proficiency))
    comp, diff, prof, reasons = recommendation_for_state(state, history)
    return InitializeResponse(student_id=payload.student_id, grade=payload.grade, competency_states=state, next_recommendation=Recommendation(competency=comp, difficulty=diff, proficiency=prof, reason_codes=["INITIAL_PLACEMENT"] + reasons))

@app.post("/recommend", response_model=RecommendResponse, dependencies=[Depends(require_app_key)])
def recommend(payload: RecommendRequest):
    competency = payload.completed_activity.competency
    try:
        attempt_score, score_reasons = calculate_attempt_score(competency, payload.performance)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    updated_state, info = update_competency_state(payload.current_state, competency, attempt_score, payload.recent_history)
    next_history = list(payload.recent_history)
    next_history.append(HistoryAttempt(competency=competency, difficulty=payload.completed_activity.difficulty, score=attempt_score, activity_id=payload.completed_activity.activity_id))
    try:
        next_comp, next_diff, next_prof, next_reasons = recommendation_for_state(updated_state, next_history)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    completed_update = CompletedCompetencyUpdate(competency=competency, previous_proficiency=info["previous_proficiency"], attempt_score=attempt_score, updated_proficiency=info["updated_proficiency"], previous_difficulty=info["previous_difficulty"], updated_difficulty=info["updated_difficulty"], difficulty_decision=info["difficulty_decision"], confidence=info["confidence"], reason_codes=score_reasons + info["difficulty_reason_codes"])
    return RecommendResponse(student_id=payload.student_id, grade=payload.grade, completed_competency_update=completed_update, updated_state=updated_state, next_recommendation=Recommendation(competency=next_comp, difficulty=next_diff, proficiency=next_prof, reason_codes=next_reasons))
