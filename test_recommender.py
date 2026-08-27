from fastapi.testclient import TestClient
from engine import calculate_attempt_score
from main import app
from models import Performance

client = TestClient(app)

def mkstate(f=80, fl=80, c=80):
    def d(v):
        return "hard" if v >= 80 else ("medium" if v >= 60 else "easy")
    return {
        "foundational_reading": {"proficiency": f, "difficulty": d(f), "confidence": 0.6, "attempt_count": 2},
        "reading_fluency": {"proficiency": fl, "difficulty": d(fl), "confidence": 0.6, "attempt_count": 2},
        "reading_comprehension": {"proficiency": c, "difficulty": d(c), "confidence": 0.6, "attempt_count": 2},
    }

def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["llm_required"] is False

def test_initialize_equal_scores():
    r = client.post("/initialize", json={"student_id": 17, "grade": 2, "assessment_scores": {"foundational_reading": 80, "reading_fluency": 80, "reading_comprehension": 80}})
    assert r.status_code == 200
    j = r.json()
    assert j["next_recommendation"]["competency"] == "foundational_reading"
    assert j["next_recommendation"]["difficulty"] == "hard"

def test_foundational_formula():
    score, _ = calculate_attempt_score("foundational_reading", Performance(accuracy_score=80, speed_score=60, prosody_score=1))
    assert score == 76

def test_fluency_formula():
    score, _ = calculate_attempt_score("reading_fluency", Performance(accuracy_score=80, speed_score=60, prosody_score=40))
    assert score == 63

def test_comprehension_requires_question_score():
    r = client.post("/recommend", json={
        "student_id": 17, "grade": 2,
        "completed_activity": {"activity_id": 1, "competency": "reading_comprehension", "difficulty": "medium"},
        "performance": {"accuracy_score": 99, "speed_score": 99, "prosody_score": 99},
        "current_state": mkstate(70,70,70), "recent_history": []})
    assert r.status_code == 422
    assert "comprehension_score" in str(r.json()["detail"])

def test_only_completed_competency_changes():
    r = client.post("/recommend", json={
        "student_id": 17, "grade": 2,
        "completed_activity": {"activity_id": 2, "competency": "reading_fluency", "difficulty": "medium"},
        "performance": {"accuracy_score": 90, "speed_score": 80, "prosody_score": 70},
        "current_state": mkstate(78,65,54), "recent_history": []})
    assert r.status_code == 200
    j = r.json()
    assert j["updated_state"]["foundational_reading"]["proficiency"] == 78
    assert j["updated_state"]["reading_comprehension"]["proficiency"] == 54
    assert j["updated_state"]["reading_fluency"]["proficiency"] != 65

def test_weakest_competency_is_prioritized():
    r = client.post("/recommend", json={
        "student_id": 17, "grade": 2,
        "completed_activity": {"activity_id": 3, "competency": "foundational_reading", "difficulty": "hard"},
        "performance": {"accuracy_score": 90, "speed_score": 80},
        "current_state": mkstate(85,77,51),
        "recent_history": [{"competency": "reading_fluency", "difficulty": "medium", "score": 75}]})
    assert r.status_code == 200
    j = r.json()
    assert j["next_recommendation"]["competency"] == "reading_comprehension"
    assert "LOWEST_COMPETENCY_SCORE" in j["next_recommendation"]["reason_codes"]

def test_equal_scores_rotate_after_foundational():
    r = client.post("/recommend", json={
        "student_id": 17, "grade": 2,
        "completed_activity": {"activity_id": 4, "competency": "foundational_reading", "difficulty": "hard"},
        "performance": {"accuracy_score": 80, "speed_score": 80},
        "current_state": mkstate(80,80,80), "recent_history": []})
    assert r.status_code == 200
    j = r.json()
    assert j["next_recommendation"]["competency"] == "reading_fluency"
    assert "BALANCED_ROTATION" in j["next_recommendation"]["reason_codes"]

def test_move_up_requires_repeated_evidence():
    s = mkstate(58,70,70)
    s["foundational_reading"] = {"proficiency": 58, "difficulty": "easy", "confidence": 0.6, "attempt_count": 2}
    r = client.post("/recommend", json={
        "student_id": 17, "grade": 2,
        "completed_activity": {"activity_id": 5, "competency": "foundational_reading", "difficulty": "easy"},
        "performance": {"accuracy_score": 70, "speed_score": 70},
        "current_state": s,
        "recent_history": [{"competency": "foundational_reading", "difficulty": "easy", "score": 68}]})
    assert r.status_code == 200
    j = r.json()
    assert j["completed_competency_update"]["updated_difficulty"] == "medium"
    assert j["completed_competency_update"]["difficulty_decision"] == "move_up"
