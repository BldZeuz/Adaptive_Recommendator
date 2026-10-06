# Adaptive Reading Recommender API v1

Deterministic FastAPI recommender for Grade 1-3 adaptive reading intervention.

## Responsibilities

The API decides:

1. which competency the learner should practice next, and
2. which difficulty should be used.

It does **not** generate activities and it does **not** store student data.
Your main backend stores assessment results, attempts, competency state, used activity IDs, and bundle history.

## Competencies

- `foundational_reading`
- `reading_fluency`
- `reading_comprehension`

## Difficulty

- `easy`
- `medium`
- `hard`

## Scoring defaults

### Foundational Reading

- Accuracy: 80%
- Speed: 20%

### Reading Fluency

- Accuracy: 40%
- Speed: 35%
- Prosody: 25%

### Reading Comprehension

- Comprehension-question score: 100%

These are configurable application defaults, not official MATATAG thresholds.

## Difficulty defaults

- 0-59: Easy
- 60-79: Medium
- 80-100: Hard

A change in difficulty requires repeated evidence by default (`LEVEL_CHANGE_EVIDENCE_COUNT=2`).

## Competency selection

If the three competency scores are close, the recommender uses balanced rotation.

Example with `80 / 80 / 80`:

```text
Foundational -> Fluency -> Comprehension -> Foundational -> ...
```

If there is a significant gap (default 10 points), the weakest competency is prioritized. To avoid over-focus, after two consecutive activities in the same weakest competency, the engine can temporarily select the next weakest area.

## Endpoints

### `GET /health`

Health check. No API key is required.

### `GET /config`

Shows the active weights and thresholds.

### `POST /initialize`

Use after the first-login assessment.

Example:

```json
{
  "student_id": 17,
  "grade": 2,
  "assessment_scores": {
    "foundational_reading": 80,
    "reading_fluency": 80,
    "reading_comprehension": 80
  }
}
```

The response returns the initial state for all competencies plus the first recommended competency and difficulty.

### `POST /recommend`

Call after a learner completes an intervention activity.

Example:

```json
{
  "student_id": 17,
  "grade": 2,
  "completed_activity": {
    "activity_id": 502,
    "bundle_id": 101,
    "competency": "reading_fluency",
    "difficulty": "medium"
  },
  "performance": {
    "accuracy_score": 88,
    "speed_score": 75,
    "prosody_score": 72,
    "comprehension_score": null
  },
  "current_state": {
    "foundational_reading": {
      "proficiency": 78,
      "difficulty": "medium",
      "confidence": 0.70,
      "attempt_count": 3
    },
    "reading_fluency": {
      "proficiency": 65,
      "difficulty": "medium",
      "confidence": 0.70,
      "attempt_count": 3
    },
    "reading_comprehension": {
      "proficiency": 54,
      "difficulty": "easy",
      "confidence": 0.60,
      "attempt_count": 1
    }
  },
  "recent_history": [
    {
      "competency": "reading_comprehension",
      "difficulty": "easy",
      "score": 55
    },
    {
      "competency": "reading_fluency",
      "difficulty": "medium",
      "score": 70
    }
  ]
}
```

The response contains:

- score for the completed activity,
- updated proficiency for only that competency,
- move-up / stay / move-down decision,
- updated competency state,
- next competency,
- next difficulty,
- reason codes.

## Important integration rule

The Reading API gives measurements. The activity metadata gives those measurements context.

- Foundational Reading activity -> update Foundational Reading only.
- Reading Fluency activity -> update Reading Fluency only.
- Reading Comprehension activity -> update Reading Comprehension only.

The main backend then uses the returned competency + difficulty to select an unused activity from the database.

## Local run

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Open:

```text
http://127.0.0.1:8000/docs
```

## Render

Set at least:

```text
APP_API_KEY=<private server-to-server key>
```

Do not expose `APP_API_KEY` to the web/mobile frontend. The main backend should call this service.
