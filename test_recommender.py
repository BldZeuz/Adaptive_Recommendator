from __future__ import annotations

from fastapi.testclient import TestClient

from engine import calculate_attempt_score
from main import app
from models import AttemptMeasurements, Performance


client = TestClient(app)

PA = "Phonological Awareness"
PWS = "Phonics and Word Study"
VWK = "Vocabulary and Word Knowledge"
BPK = "Book and Print Knowledge"
CAT = "Comprehending and Analyzing Text"


def state_for_grade_2(
    pa: float | None = 75,
    pws: float | None = 75,
    vwk: float | None = 75,
    cat: float | None = 75,
) -> dict:
    def item(score: float | None) -> dict:
        if score is None:
            return {
                "proficiency": None,
                "difficulty": None,
                "confidence": 0,
                "attempt_count": 0,
            }
        difficulty = "easy" if score <= 59 else ("medium" if score <= 84 else "hard")
        return {
            "proficiency": score,
            "difficulty": difficulty,
            "confidence": 0.6,
            "attempt_count": 2,
        }

    return {
        PA: item(pa),
        PWS: item(pws),
        VWK: item(vwk),
        CAT: item(cat),
    }


def oral_performance(
    accuracy: float = 90,
    *,
    flags: list[str] | None = None,
) -> dict:
    return {
        "measurement_profile": "oral_word_accuracy",
        "measurements": {
            "word_accuracy_percent": accuracy,
            "wcpm": 42,
            "experimental_prosody_indicator": 71,
        },
        "quality_flags": flags or [],
        "scoring_profile_version": "reading-v4.0",
    }


def backend_performance(score: float) -> dict:
    return {
        "measurement_profile": "backend_scored",
        "measurements": {"task_score": score},
        "quality_flags": [],
    }


def recommend_payload(
    *,
    subdomain: str = PWS,
    activity_type: str = "phonics",
    difficulty: str = "medium",
    performance: dict | None = None,
    state: dict | None = None,
    history: list[dict] | None = None,
) -> dict:
    return {
        "student_id": 17,
        "grade": 2,
        "completed_activity": {
            "activity_id": "act-1",
            "bundle_id": "bundle-1",
            "subdomain": subdomain,
            "competency_code": "EN2PWS-I-3",
            "activity_type": activity_type,
            "difficulty": difficulty,
        },
        "performance": performance or oral_performance(),
        "current_state": state or state_for_grade_2(),
        "recent_history": history or [],
    }


def test_health_reports_v2_rule_engine() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["version"] == "2.0.0"
    assert response.json()["llm_required"] is False


def test_metadata_lists_grade_specific_subdomains() -> None:
    response = client.get("/metadata")
    assert response.status_code == 200
    payload = response.json()
    assert BPK in payload["subdomains_by_grade"]["1"]
    assert BPK not in payload["subdomains_by_grade"]["2"]
    assert PA not in payload["subdomains_by_grade"]["3"]


def test_initialize_partial_scores_prioritizes_unassessed_subdomain() -> None:
    response = client.post(
        "/initialize",
        json={
            "student_id": 17,
            "grade": 2,
            "assessment_scores": {PWS: 72, CAT: 65},
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload["subdomain_states"]) == {PA, PWS, VWK, CAT}
    assert payload["subdomain_states"][PA]["proficiency"] is None
    assert payload["next_recommendation"]["subdomain"] == PA
    assert payload["next_recommendation"]["difficulty"] == "easy"
    assert "UNASSESSED_SUBDOMAIN_PRIORITY" in payload["next_recommendation"][
        "reason_codes"
    ]


def test_initialize_rejects_subdomain_not_available_for_grade() -> None:
    response = client.post(
        "/initialize",
        json={
            "student_id": 17,
            "grade": 3,
            "assessment_scores": {PA: 80},
        },
    )
    assert response.status_code == 422
    assert "not available for Grade 3" in str(response.json()["detail"])


def test_phonics_score_uses_accuracy_not_wcpm_or_prosody() -> None:
    evaluation = calculate_attempt_score(
        subdomain=PWS,
        activity_type="phonics",
        performance=Performance(
            measurement_profile="oral_word_accuracy",
            measurements=AttemptMeasurements(
                word_accuracy_percent=82,
                wcpm=5,
                experimental_prosody_indicator=10,
            ),
        ),
    )
    assert evaluation.accepted is True
    assert evaluation.score == 82
    assert "WCPM_RECORDED_AS_DIAGNOSTIC_ONLY" in evaluation.reason_codes
    assert "PROSODY_RECORDED_AS_EXPERIMENTAL_ONLY" in evaluation.reason_codes


def test_comprehension_requires_answer_score() -> None:
    payload = recommend_payload(
        subdomain=CAT,
        activity_type="reading_comprehension",
        performance={
            "measurement_profile": "oral_passage_fluency",
            "measurements": {
                "word_accuracy_percent": 99,
                "wcpm": 70,
                "experimental_prosody_indicator": 90,
            },
            "quality_flags": [],
        },
    )
    payload["completed_activity"]["competency_code"] = "EN2CAT-I-1"
    response = client.post("/recommend", json=payload)
    assert response.status_code == 422
    assert "comprehension_score" in str(response.json()["detail"])


def test_measurement_profile_must_match_activity_type() -> None:
    payload = recommend_payload(
        activity_type="phonics",
        performance=backend_performance(90),
    )
    response = client.post("/recommend", json=payload)
    assert response.status_code == 422
    assert "does not match activity_type" in str(response.json()["detail"])


def test_backend_scored_activity_updates_its_subdomain() -> None:
    payload = recommend_payload(
        subdomain=VWK,
        activity_type="word_matching",
        performance=backend_performance(88),
    )
    payload["completed_activity"]["competency_code"] = "EN2VWK-I-1"
    response = client.post("/recommend", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["completed_subdomain_update"]["attempt_score"] == 88
    assert body["updated_state"][VWK]["proficiency"] != 75
    assert body["updated_state"][PWS]["proficiency"] == 75


def test_low_quality_audio_does_not_update_proficiency() -> None:
    payload = recommend_payload(
        performance=oral_performance(95, flags=["low_asr_confidence"]),
    )
    response = client.post("/recommend", json=payload)
    assert response.status_code == 200
    body = response.json()
    update = body["completed_subdomain_update"]
    assert update["attempt_accepted"] is False
    assert update["attempt_score"] is None
    assert update["updated_proficiency"] == 75
    assert update["difficulty_decision"] == "retry"
    assert body["next_recommendation"]["subdomain"] == PWS
    assert "RETRY_REJECTED_ATTEMPT" in body["next_recommendation"]["reason_codes"]


def test_only_completed_subdomain_changes() -> None:
    state = state_for_grade_2(pa=80, pws=65, vwk=70, cat=55)
    response = client.post(
        "/recommend",
        json=recommend_payload(state=state, performance=oral_performance(90)),
    )
    assert response.status_code == 200
    updated = response.json()["updated_state"]
    assert updated[PWS]["proficiency"] != 65
    assert updated[PA]["proficiency"] == 80
    assert updated[VWK]["proficiency"] == 70
    assert updated[CAT]["proficiency"] == 55


def test_weakest_subdomain_is_prioritized() -> None:
    state = state_for_grade_2(pa=86, pws=80, vwk=72, cat=48)
    response = client.post(
        "/recommend",
        json=recommend_payload(state=state, performance=oral_performance(90)),
    )
    assert response.status_code == 200
    recommendation = response.json()["next_recommendation"]
    assert recommendation["subdomain"] == CAT
    assert "LOWEST_SUBDOMAIN_SCORE" in recommendation["reason_codes"]


def test_balanced_scores_rotate_to_next_subdomain() -> None:
    state = state_for_grade_2(pa=80, pws=80, vwk=80, cat=80)
    response = client.post(
        "/recommend",
        json=recommend_payload(state=state, performance=oral_performance(80)),
    )
    assert response.status_code == 200
    recommendation = response.json()["next_recommendation"]
    assert recommendation["subdomain"] == VWK
    assert "BALANCED_SUBDOMAIN_ROTATION" in recommendation["reason_codes"]


def test_move_up_requires_repeated_evidence_at_same_difficulty() -> None:
    state = state_for_grade_2(pws=75)
    history = [
        {
            "subdomain": PWS,
            "difficulty": "medium",
            "score": 88,
            "competency_code": "EN2PWS-I-3",
            "accepted": True,
        }
    ]
    response = client.post(
        "/recommend",
        json=recommend_payload(
            state=state,
            difficulty="medium",
            performance=oral_performance(90),
            history=history,
        ),
    )
    assert response.status_code == 200
    update = response.json()["completed_subdomain_update"]
    assert update["updated_difficulty"] == "hard"
    assert update["difficulty_decision"] == "move_up"


def test_different_completed_difficulty_does_not_change_assigned_level() -> None:
    state = state_for_grade_2(pws=75)
    response = client.post(
        "/recommend",
        json=recommend_payload(
            state=state,
            difficulty="easy",
            performance=oral_performance(95),
        ),
    )
    assert response.status_code == 200
    update = response.json()["completed_subdomain_update"]
    assert update["updated_difficulty"] == "medium"
    assert update["difficulty_decision"] == "stay"
    assert "COMPLETED_DIFFICULTY_DIFFERS_FROM_ASSIGNED_DIFFICULTY" in update[
        "reason_codes"
    ]


def test_missing_grade_state_subdomain_is_rejected() -> None:
    state = state_for_grade_2()
    state.pop(PA)
    response = client.post(
        "/recommend",
        json=recommend_payload(state=state),
    )
    assert response.status_code == 422
    assert "current_state is missing" in str(response.json()["detail"])


def test_history_subdomain_must_match_grade() -> None:
    payload = recommend_payload(
        history=[
            {
                "subdomain": BPK,
                "difficulty": "easy",
                "score": 70,
                "accepted": True,
            }
        ]
    )
    response = client.post("/recommend", json=payload)
    assert response.status_code == 422
    assert "not available for Grade 2" in str(response.json()["detail"])


def test_recommendation_returns_activity_selection_query() -> None:
    response = client.post(
        "/recommend",
        json=recommend_payload(),
    )
    assert response.status_code == 200
    recommendation = response.json()["next_recommendation"]
    assert recommendation["activity_query"] == {
        "grade": 2,
        "subdomain": recommendation["subdomain"],
        "difficulty": recommendation["difficulty"],
    }
