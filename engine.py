from __future__ import annotations
from copy import deepcopy
from typing import Iterable
from config import settings
from models import CompetencyKey, CompetencyState, CurrentState, Difficulty, HistoryAttempt, Performance

COMPETENCY_ORDER: list[CompetencyKey] = ["foundational_reading", "reading_fluency", "reading_comprehension"]
DIFFICULTY_ORDER: list[Difficulty] = ["easy", "medium", "hard"]

def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))

def round_score(value: float) -> float:
    return round(clamp(value), 2)

def difficulty_from_proficiency(score: float) -> Difficulty:
    if score <= settings.easy_max:
        return "easy"
    if score <= settings.medium_max:
        return "medium"
    return "hard"

def _weighted_score(performance: Performance, weights: dict[str, float], required_fields: Iterable[str]) -> float:
    missing = [name for name in required_fields if getattr(performance, name, None) is None]
    if missing:
        raise ValueError("Missing required performance metric(s): " + ", ".join(missing))
    total_weight = 0.0
    score = 0.0
    for field_name, weight in weights.items():
        value = getattr(performance, field_name, None)
        if value is None:
            continue
        score += float(value) * float(weight)
        total_weight += float(weight)
    if total_weight <= 0:
        raise ValueError("No usable performance metrics were supplied.")
    return round_score(score / total_weight)

def calculate_attempt_score(competency: CompetencyKey, performance: Performance) -> tuple[float, list[str]]:
    if competency == "foundational_reading":
        return _weighted_score(performance, settings.foundational_weights, ("accuracy_score", "speed_score")), ["FOUNDATIONAL_SCORE_FROM_ACCURACY_AND_SPEED", "ACCURACY_WEIGHTED_MOST"]
    if competency == "reading_fluency":
        return _weighted_score(performance, settings.fluency_weights, ("accuracy_score", "speed_score", "prosody_score")), ["FLUENCY_SCORE_FROM_ACCURACY_SPEED_PROSODY"]
    if competency == "reading_comprehension":
        return _weighted_score(performance, settings.comprehension_weights, ("comprehension_score",)), ["COMPREHENSION_SCORE_FROM_QUESTION_PERFORMANCE"]
    raise ValueError(f"Unsupported competency: {competency}")

def update_proficiency(previous: float | None, attempt_score: float) -> float:
    if previous is None:
        return round_score(attempt_score)
    alpha = clamp(settings.ema_alpha, 0.0, 1.0)
    return round_score((float(previous) * (1.0 - alpha)) + (attempt_score * alpha))

def _rank(difficulty: Difficulty) -> int:
    return DIFFICULTY_ORDER.index(difficulty)

def _one_step_toward(current: Difficulty, target: Difficulty) -> Difficulty:
    cr, tr = _rank(current), _rank(target)
    if tr > cr:
        return DIFFICULTY_ORDER[cr + 1]
    if tr < cr:
        return DIFFICULTY_ORDER[cr - 1]
    return current

def stabilized_difficulty(*, previous_difficulty: Difficulty | None, updated_proficiency: float, competency: CompetencyKey, recent_history: list[HistoryAttempt], current_attempt_score: float) -> tuple[Difficulty, str, list[str]]:
    target = difficulty_from_proficiency(updated_proficiency)
    if previous_difficulty is None:
        return target, "initialize", ["DIFFICULTY_INITIALIZED_FROM_PROFICIENCY"]
    if target == previous_difficulty:
        return previous_difficulty, "stay", ["PROFICIENCY_REMAINS_IN_CURRENT_BAND"]
    candidate = _one_step_toward(previous_difficulty, target)
    evidence_needed = max(1, settings.level_change_evidence_count)
    scores = [x.score for x in recent_history if x.competency == competency] + [current_attempt_score]
    recent = scores[-evidence_needed:]
    if len(recent) < evidence_needed:
        return previous_difficulty, "stay", ["WAITING_FOR_LEVEL_CHANGE_EVIDENCE"]
    pr, cr = _rank(previous_difficulty), _rank(candidate)
    if cr > pr:
        boundary = settings.easy_max + 1 if candidate == "medium" else settings.medium_max + 1
        if all(s >= boundary for s in recent):
            return candidate, "move_up", ["REPEATED_EVIDENCE_SUPPORTS_MOVE_UP"]
        return previous_difficulty, "stay", ["MOVE_UP_EVIDENCE_NOT_STABLE_YET"]
    boundary = settings.medium_max + 1 if previous_difficulty == "hard" else settings.easy_max + 1
    if all(s < boundary for s in recent):
        return candidate, "move_down", ["REPEATED_EVIDENCE_SUPPORTS_MOVE_DOWN"]
    return previous_difficulty, "stay", ["MOVE_DOWN_EVIDENCE_NOT_STABLE_YET"]

def _next_rotation_competency(available: list[CompetencyKey], history: list[HistoryAttempt]) -> CompetencyKey:
    if not history:
        return available[0]
    last = history[-1].competency
    start = COMPETENCY_ORDER.index(last) + 1 if last in COMPETENCY_ORDER else 0
    for offset in range(len(COMPETENCY_ORDER)):
        key = COMPETENCY_ORDER[(start + offset) % len(COMPETENCY_ORDER)]
        if key in available:
            return key
    return available[0]

def choose_next_competency(state: CurrentState, recent_history: list[HistoryAttempt]) -> tuple[CompetencyKey, list[str]]:
    prof = {k: float(getattr(state, k).proficiency) for k in COMPETENCY_ORDER if getattr(state, k).proficiency is not None}
    if not prof:
        raise ValueError("No competency has a proficiency score. Initialize the student first.")
    available = [k for k in COMPETENCY_ORDER if k in prof]
    spread = max(prof.values()) - min(prof.values())
    if spread < settings.significant_gap:
        return _next_rotation_competency(available, recent_history), ["BALANCED_ROTATION", "COMPETENCY_SCORES_ARE_CLOSE"]
    ranked = sorted(prof.items(), key=lambda item: (item[1], COMPETENCY_ORDER.index(item[0])))
    weakest = ranked[0][0]
    history_keys = [h.competency for h in recent_history]
    max_same = max(1, settings.max_same_competency_in_row)
    if len(history_keys) >= max_same and all(k == weakest for k in history_keys[-max_same:]) and len(ranked) > 1:
        return ranked[1][0], ["MAINTENANCE_ROTATION_AFTER_REPEATED_WEAKNESS_FOCUS", "AVOID_OVERFOCUS_ON_SINGLE_COMPETENCY"]
    return weakest, ["LOWEST_COMPETENCY_SCORE", "SIGNIFICANT_COMPETENCY_GAP"]

def initial_state_from_scores(foundational_reading: float | None, reading_fluency: float | None, reading_comprehension: float | None) -> CurrentState:
    def make(score: float | None) -> CompetencyState:
        if score is None:
            return CompetencyState(proficiency=None, difficulty=None, confidence=0.0, attempt_count=0)
        return CompetencyState(proficiency=round_score(score), difficulty=difficulty_from_proficiency(score), confidence=settings.initial_confidence, attempt_count=0)
    return CurrentState(foundational_reading=make(foundational_reading), reading_fluency=make(reading_fluency), reading_comprehension=make(reading_comprehension))

def update_competency_state(state: CurrentState, competency: CompetencyKey, attempt_score: float, recent_history: list[HistoryAttempt]) -> tuple[CurrentState, dict]:
    copied = deepcopy(state)
    target: CompetencyState = getattr(copied, competency)
    prev_prof, prev_diff = target.proficiency, target.difficulty
    updated_prof = update_proficiency(prev_prof, attempt_score)
    updated_diff, decision, diff_reasons = stabilized_difficulty(previous_difficulty=prev_diff, updated_proficiency=updated_prof, competency=competency, recent_history=recent_history, current_attempt_score=attempt_score)
    target.proficiency = updated_prof
    target.difficulty = updated_diff
    target.attempt_count += 1
    target.confidence = round(min(settings.confidence_max, max(target.confidence, settings.initial_confidence) + settings.confidence_step), 2)
    setattr(copied, competency, target)
    return copied, {"previous_proficiency": prev_prof, "updated_proficiency": updated_prof, "previous_difficulty": prev_diff, "updated_difficulty": updated_diff, "difficulty_decision": decision, "confidence": target.confidence, "difficulty_reason_codes": diff_reasons}

def recommendation_for_state(state: CurrentState, recent_history: list[HistoryAttempt]) -> tuple[CompetencyKey, Difficulty | None, float | None, list[str]]:
    competency, reasons = choose_next_competency(state, recent_history)
    selected = getattr(state, competency)
    return competency, selected.difficulty, selected.proficiency, reasons
