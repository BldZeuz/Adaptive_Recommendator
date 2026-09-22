from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from config import settings
from models import (
    Difficulty,
    HistoryAttempt,
    Performance,
    Subdomain,
    SubdomainState,
)


GRADE_SUBDOMAINS: dict[int, list[Subdomain]] = {
    1: [
        "Phonological Awareness",
        "Phonics and Word Study",
        "Vocabulary and Word Knowledge",
        "Book and Print Knowledge",
        "Comprehending and Analyzing Text",
    ],
    2: [
        "Phonological Awareness",
        "Phonics and Word Study",
        "Vocabulary and Word Knowledge",
        "Comprehending and Analyzing Text",
    ],
    3: [
        "Phonics and Word Study",
        "Vocabulary and Word Knowledge",
        "Comprehending and Analyzing Text",
    ],
}

DIFFICULTY_ORDER: list[Difficulty] = ["easy", "medium", "hard"]

BACKEND_SCORED_TYPES = {
    "rhyming",
    "multiple_choice",
    "true_false",
    "fill_in_blank",
    "word_matching",
    "word_sorting",
    "vocabulary",
    "reading_comprehension",
    "sequencing",
}

WORD_ACCURACY_TYPES = {
    "phonics",
    "phonics_reading",
    "sight_words",
    "sight_word_reading",
    "word_reading",
}

PASSAGE_READING_TYPES = {
    "oral_reading",
    "sentence_reading",
    "passage_reading",
    "timed_reading",
    "repeated_reading",
    "reading_comprehension",
}


@dataclass(frozen=True)
class AttemptEvaluation:
    accepted: bool
    score: float | None
    reason_codes: list[str]


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def round_score(value: float) -> float:
    return round(clamp(value), 2)


def difficulty_from_initial_score(score: float) -> Difficulty:
    if score <= settings.initial_easy_max:
        return "easy"
    if score <= settings.initial_medium_max:
        return "medium"
    return "hard"


def validate_grade_subdomains(
    grade: int,
    subdomains: set[str],
    *,
    require_complete: bool,
) -> None:
    allowed = set(GRADE_SUBDOMAINS[grade])
    invalid = sorted(subdomains - allowed)
    if invalid:
        raise ValueError(
            f"Subdomain(s) not available for Grade {grade}: {', '.join(invalid)}"
        )

    if require_complete:
        missing = sorted(allowed - subdomains)
        if missing:
            raise ValueError(
                "current_state is missing Grade "
                f"{grade} subdomain(s): {', '.join(missing)}"
            )


def initial_state_from_scores(
    grade: int,
    assessment_scores: dict[Subdomain, float],
) -> dict[Subdomain, SubdomainState]:
    validate_grade_subdomains(
        grade,
        set(assessment_scores),
        require_complete=False,
    )

    state: dict[Subdomain, SubdomainState] = {}
    for subdomain in GRADE_SUBDOMAINS[grade]:
        score = assessment_scores.get(subdomain)
        if score is None:
            state[subdomain] = SubdomainState()
        else:
            state[subdomain] = SubdomainState(
                proficiency=round_score(score),
                difficulty=difficulty_from_initial_score(score),
                confidence=settings.initial_confidence,
                attempt_count=0,
            )
    return state


def _required_score(value: float | None, message: str) -> float:
    if value is None:
        raise ValueError(message)
    return round_score(value)


def calculate_attempt_score(
    *,
    subdomain: Subdomain,
    activity_type: str,
    performance: Performance,
) -> AttemptEvaluation:
    measurements = performance.measurements
    reasons: list[str] = []
    normalized_type = activity_type.strip().casefold()

    if (
        performance.measurement_profile == "backend_scored"
        and normalized_type not in BACKEND_SCORED_TYPES
    ):
        raise ValueError(
            "backend_scored measurement_profile does not match "
            f"activity_type '{normalized_type}'."
        )
    if (
        performance.measurement_profile == "oral_word_accuracy"
        and normalized_type not in WORD_ACCURACY_TYPES
    ):
        raise ValueError(
            "oral_word_accuracy measurement_profile does not match "
            f"activity_type '{normalized_type}'."
        )
    if (
        performance.measurement_profile == "oral_passage_fluency"
        and normalized_type not in PASSAGE_READING_TYPES
    ):
        raise ValueError(
            "oral_passage_fluency measurement_profile does not match "
            f"activity_type '{normalized_type}'."
        )

    blocking = sorted(
        set(performance.quality_flags).intersection(settings.blocking_quality_flags)
    )
    if blocking:
        return AttemptEvaluation(
            accepted=False,
            score=None,
            reason_codes=[
                "ATTEMPT_REJECTED_FOR_AUDIO_QUALITY",
                *[f"QUALITY_FLAG_{flag.upper()}" for flag in blocking],
            ],
        )

    if "constrained_vocabulary_may_inflate_accuracy" in performance.quality_flags:
        reasons.append("CONSTRAINED_VOCABULARY_RESULT_USE_WITH_CAUTION")

    if measurements.teacher_validated_score is not None:
        return AttemptEvaluation(
            accepted=True,
            score=round_score(measurements.teacher_validated_score),
            reason_codes=["TEACHER_VALIDATED_SCORE_USED", *reasons],
        )

    if performance.measurement_profile == "backend_scored":
        score = _required_score(
            measurements.task_score,
            "backend_scored performance requires measurements.task_score",
        )
        return AttemptEvaluation(
            accepted=True,
            score=score,
            reason_codes=["SCORE_FROM_DETERMINISTIC_TASK_RESULT", *reasons],
        )

    if subdomain == "Comprehending and Analyzing Text":
        value = (
            measurements.comprehension_score
            if measurements.comprehension_score is not None
            else measurements.task_score
        )
        score = _required_score(
            value,
            "Comprehending and Analyzing Text requires a comprehension_score "
            "or task_score from answered items.",
        )
        return AttemptEvaluation(
            accepted=True,
            score=score,
            reason_codes=["SCORE_FROM_COMPREHENSION_ITEMS", *reasons],
        )

    if subdomain in {"Phonological Awareness", "Book and Print Knowledge"}:
        score = _required_score(
            measurements.task_score,
            f"{subdomain} requires a backend-scored task_score.",
        )
        return AttemptEvaluation(
            accepted=True,
            score=score,
            reason_codes=["SCORE_FROM_DETERMINISTIC_TASK_RESULT", *reasons],
        )

    if subdomain == "Vocabulary and Word Knowledge":
        if normalized_type in {"sight_words", "sight_word_reading", "word_reading"}:
            score = _required_score(
                measurements.word_accuracy_percent,
                "Oral vocabulary/word reading requires word_accuracy_percent.",
            )
            return AttemptEvaluation(
                accepted=True,
                score=score,
                reason_codes=["SCORE_FROM_WORD_READING_ACCURACY", *reasons],
            )

        score = _required_score(
            measurements.task_score,
            "Vocabulary activities require a backend-scored task_score.",
        )
        return AttemptEvaluation(
            accepted=True,
            score=score,
            reason_codes=["SCORE_FROM_VOCABULARY_TASK", *reasons],
        )

    if subdomain == "Phonics and Word Study":
        if normalized_type in BACKEND_SCORED_TYPES:
            score = _required_score(
                measurements.task_score,
                "This Phonics and Word Study activity requires task_score.",
            )
            return AttemptEvaluation(
                accepted=True,
                score=score,
                reason_codes=["SCORE_FROM_DETERMINISTIC_TASK_RESULT", *reasons],
            )

        score = _required_score(
            measurements.word_accuracy_percent,
            "Oral Phonics and Word Study requires word_accuracy_percent.",
        )
        if measurements.wcpm is not None:
            reasons.append("WCPM_RECORDED_AS_DIAGNOSTIC_ONLY")
        if measurements.experimental_prosody_indicator is not None:
            reasons.append("PROSODY_RECORDED_AS_EXPERIMENTAL_ONLY")
        return AttemptEvaluation(
            accepted=True,
            score=score,
            reason_codes=["SCORE_FROM_WORD_READING_ACCURACY", *reasons],
        )

    raise ValueError(f"Unsupported subdomain: {subdomain}")


def update_proficiency(previous: float | None, attempt_score: float) -> float:
    if previous is None:
        return round_score(attempt_score)
    alpha = clamp(settings.ema_alpha, 0.0, 1.0)
    return round_score((float(previous) * (1.0 - alpha)) + (attempt_score * alpha))


def _rank(difficulty: Difficulty) -> int:
    return DIFFICULTY_ORDER.index(difficulty)


def _move_one(current: Difficulty, direction: int) -> Difficulty:
    return DIFFICULTY_ORDER[max(0, min(2, _rank(current) + direction))]


def stabilized_difficulty(
    *,
    previous_difficulty: Difficulty | None,
    completed_difficulty: Difficulty,
    subdomain: Subdomain,
    recent_history: list[HistoryAttempt],
    current_attempt_score: float,
) -> tuple[Difficulty, str, list[str]]:
    if previous_difficulty is None:
        return (
            difficulty_from_initial_score(current_attempt_score),
            "initialize",
            ["DIFFICULTY_INITIALIZED_FROM_FIRST_ACCEPTED_ATTEMPT"],
        )

    if completed_difficulty != previous_difficulty:
        return (
            previous_difficulty,
            "stay",
            ["COMPLETED_DIFFICULTY_DIFFERS_FROM_ASSIGNED_DIFFICULTY"],
        )

    evidence_needed = max(1, settings.level_change_evidence_count)
    prior_scores = [
        item.score
        for item in recent_history
        if item.accepted
        and item.subdomain == subdomain
        and item.difficulty == previous_difficulty
    ]
    evidence = (prior_scores + [current_attempt_score])[-evidence_needed:]

    if len(evidence) < evidence_needed:
        return (
            previous_difficulty,
            "stay",
            ["WAITING_FOR_REPEATED_DIFFICULTY_EVIDENCE"],
        )

    if all(score >= settings.promote_threshold for score in evidence):
        if previous_difficulty == "hard":
            return previous_difficulty, "stay", ["MAINTAIN_HARD_AFTER_STRONG_EVIDENCE"]
        return (
            _move_one(previous_difficulty, 1),
            "move_up",
            ["REPEATED_EVIDENCE_SUPPORTS_MOVE_UP"],
        )

    if all(score < settings.support_threshold for score in evidence):
        if previous_difficulty == "easy":
            return previous_difficulty, "stay", ["MAINTAIN_EASY_AND_PROVIDE_SUPPORT"]
        return (
            _move_one(previous_difficulty, -1),
            "move_down",
            ["REPEATED_EVIDENCE_SUPPORTS_MOVE_DOWN"],
        )

    return previous_difficulty, "stay", ["PERFORMANCE_WITHIN_STAY_BAND"]


def update_subdomain_state(
    *,
    state: dict[Subdomain, SubdomainState],
    subdomain: Subdomain,
    completed_difficulty: Difficulty,
    evaluation: AttemptEvaluation,
    recent_history: list[HistoryAttempt],
) -> tuple[dict[Subdomain, SubdomainState], dict[str, object]]:
    copied = deepcopy(state)
    target = copied[subdomain]
    previous_proficiency = target.proficiency
    previous_difficulty = target.difficulty

    if not evaluation.accepted or evaluation.score is None:
        retry_difficulty = previous_difficulty or completed_difficulty
        return copied, {
            "attempt_accepted": False,
            "previous_proficiency": previous_proficiency,
            "attempt_score": None,
            "updated_proficiency": previous_proficiency,
            "previous_difficulty": previous_difficulty,
            "updated_difficulty": retry_difficulty,
            "difficulty_decision": "retry",
            "confidence": target.confidence,
            "reason_codes": evaluation.reason_codes,
        }

    updated_proficiency = update_proficiency(previous_proficiency, evaluation.score)
    updated_difficulty, decision, difficulty_reasons = stabilized_difficulty(
        previous_difficulty=previous_difficulty,
        completed_difficulty=completed_difficulty,
        subdomain=subdomain,
        recent_history=recent_history,
        current_attempt_score=evaluation.score,
    )

    target.proficiency = updated_proficiency
    target.difficulty = updated_difficulty
    target.attempt_count += 1
    target.confidence = round(
        min(
            settings.confidence_max,
            max(target.confidence, settings.initial_confidence)
            + settings.confidence_step,
        ),
        2,
    )
    copied[subdomain] = target

    return copied, {
        "attempt_accepted": True,
        "previous_proficiency": previous_proficiency,
        "attempt_score": evaluation.score,
        "updated_proficiency": updated_proficiency,
        "previous_difficulty": previous_difficulty,
        "updated_difficulty": updated_difficulty,
        "difficulty_decision": decision,
        "confidence": target.confidence,
        "reason_codes": [*evaluation.reason_codes, *difficulty_reasons],
    }


def _next_rotation_subdomain(
    grade: int,
    available: list[Subdomain],
    history: list[HistoryAttempt],
) -> Subdomain:
    order = GRADE_SUBDOMAINS[grade]
    accepted_history = [item for item in history if item.accepted]
    if not accepted_history:
        return available[0]

    last = accepted_history[-1].subdomain
    start = order.index(last) + 1 if last in order else 0
    for offset in range(len(order)):
        candidate = order[(start + offset) % len(order)]
        if candidate in available:
            return candidate
    return available[0]


def choose_next_subdomain(
    *,
    grade: int,
    state: dict[Subdomain, SubdomainState],
    recent_history: list[HistoryAttempt],
) -> tuple[Subdomain, list[str]]:
    validate_grade_subdomains(grade, set(state), require_complete=True)
    order = GRADE_SUBDOMAINS[grade]

    unassessed = [name for name in order if state[name].proficiency is None]
    if unassessed:
        return unassessed[0], ["UNASSESSED_SUBDOMAIN_PRIORITY"]

    proficiency = {
        name: float(state[name].proficiency)
        for name in order
        if state[name].proficiency is not None
    }
    spread = max(proficiency.values()) - min(proficiency.values())

    if spread < settings.significant_gap:
        return (
            _next_rotation_subdomain(grade, order, recent_history),
            ["BALANCED_SUBDOMAIN_ROTATION", "SUBDOMAIN_SCORES_ARE_CLOSE"],
        )

    ranked = sorted(
        proficiency,
        key=lambda name: (proficiency[name], order.index(name)),
    )
    weakest = ranked[0]
    accepted_keys = [item.subdomain for item in recent_history if item.accepted]
    max_same = max(1, settings.max_same_subdomain_in_row)

    if (
        len(accepted_keys) >= max_same
        and all(name == weakest for name in accepted_keys[-max_same:])
        and len(ranked) > 1
    ):
        return ranked[1], [
            "MAINTENANCE_ROTATION_AFTER_REPEATED_WEAKNESS_FOCUS",
            "AVOID_OVERFOCUS_ON_SINGLE_SUBDOMAIN",
        ]

    return weakest, ["LOWEST_SUBDOMAIN_SCORE", "SIGNIFICANT_SUBDOMAIN_GAP"]


def recommendation_for_state(
    *,
    grade: int,
    state: dict[Subdomain, SubdomainState],
    recent_history: list[HistoryAttempt],
) -> tuple[Subdomain, Difficulty, float | None, list[str]]:
    subdomain, reasons = choose_next_subdomain(
        grade=grade,
        state=state,
        recent_history=recent_history,
    )
    selected = state[subdomain]
    difficulty: Difficulty = selected.difficulty or "easy"
    if selected.proficiency is None:
        reasons = [*reasons, "START_UNASSESSED_SUBDOMAIN_AT_EASY"]
    return subdomain, difficulty, selected.proficiency, reasons
