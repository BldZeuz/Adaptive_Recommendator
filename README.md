# MATATAG Adaptive Reading Recommender API v2

Deterministic FastAPI service that recommends the next MATATAG reading
subdomain and one activity difficulty for Grade 1-3 learners.

It does not generate activities, analyze audio, or store student data.

## Aligned service flow

1. The Activity Generator creates an activity tagged with `grade`, `subdomain`,
   `competency_code`, `activity_type`, and one selected `difficulty`.
2. The Reading API measures speech-ready activities. The application backend
   scores selection, matching, ordering, and comprehension items.
3. This recommender updates only the completed activity's subdomain.
4. It returns an `activity_query` containing the grade, subdomain, and selected
   difficulty the backend should use to find an unused activity.

The backend remains responsible for choosing an exact `competency_code` and
activity from its stored curriculum-aligned inventory.

## Grade-valid subdomains

| Grade | Subdomains |
|---|---|
| 1 | Phonological Awareness; Phonics and Word Study; Vocabulary and Word Knowledge; Book and Print Knowledge; Comprehending and Analyzing Text |
| 2 | Phonological Awareness; Phonics and Word Study; Vocabulary and Word Knowledge; Comprehending and Analyzing Text |
| 3 | Phonics and Word Study; Vocabulary and Word Knowledge; Comprehending and Analyzing Text |

The service rejects states or completed activities containing subdomains that
are not available for the learner's grade.

## Measurement policy

The attempt score depends on the activity and subdomain:

| Evidence | Use |
|---|---|
| Word accuracy | Oral phonics, sight-word, and isolated-word activities |
| Backend `task_score` | Rhyming, matching, sorting, sequencing, true/false, fill-in-the-blank, and vocabulary tasks |
| Comprehension/task score | Comprehending and Analyzing Text |
| Teacher-validated score | Explicit override when a teacher reviewed the attempt |
| WCPM | Diagnostic only until locally calibrated |
| Experimental prosody | Diagnostic only; not part of mastery |

Attempts with blocking Reading API quality flags are rejected and recommended
for retry. They do not change proficiency or confidence.

## Difficulty policy

Difficulty means the demand of the next activity. It is not an official MATATAG,
CRLA, or Phil-IRI classification.

Default application policy:

- Initial score `0-59` -> Easy
- Initial score `60-84` -> Medium
- Initial score `85-100` -> Hard
- Move up after two accepted attempts at the assigned difficulty scoring `85+`
- Move down after two accepted attempts at the assigned difficulty scoring below `60`
- Otherwise remain at the current difficulty
- Difficulty changes by only one level at a time

Proficiency is updated with an exponential moving average:

```text
updated = previous × (1 - alpha) + attempt × alpha
```

The default `alpha` is `0.30`.

These values are visible through `/config` and should be calibrated using your
pilot data and teacher review before being treated as validated intervention
criteria.

## Selection logic

1. Prioritize a grade-valid subdomain that has not been assessed yet.
2. If subdomain estimates are close, use balanced rotation.
3. If the score gap is significant, prioritize the weakest subdomain.
4. After repeated focus on the same weak subdomain, temporarily rotate to the
   next weakest area to prevent over-focus.

## Endpoints

- `GET /` - service information
- `GET /health` - health and policy version
- `GET /metadata` - grade/subdomain and measurement contract
- `GET /config` - active adaptation values
- `POST /initialize` - create initial subdomain state
- `POST /recommend` - process an activity attempt and return the next query

`/config`, `/initialize`, and `/recommend` require `X-App-Key` when
`APP_API_KEY` is configured.

## Initialize

Assessment scores may be partial. Missing grade-valid subdomains are created as
unassessed and prioritized at Easy difficulty.

```json
{
  "student_id": 17,
  "grade": 2,
  "assessment_scores": {
    "Phonics and Word Study": 72,
    "Comprehending and Analyzing Text": 65
  }
}
```

The response stores state by exact MATATAG subdomain:

```json
{
  "subdomain_states": {
    "Phonological Awareness": {
      "proficiency": null,
      "difficulty": null,
      "confidence": 0,
      "attempt_count": 0
    },
    "Phonics and Word Study": {
      "proficiency": 72,
      "difficulty": "medium",
      "confidence": 0.6,
      "attempt_count": 0
    }
  },
  "next_recommendation": {
    "subdomain": "Phonological Awareness",
    "difficulty": "easy",
    "activity_query": {
      "grade": 2,
      "subdomain": "Phonological Awareness",
      "difficulty": "easy"
    }
  }
}
```

## Recommend: speech-ready activity

Pass the Reading API v4 measurement profile and measurements without converting
raw WCPM into a made-up percentage.

```json
{
  "student_id": 17,
  "grade": 2,
  "completed_activity": {
    "activity_id": "act-502",
    "bundle_id": "bundle-101",
    "subdomain": "Phonics and Word Study",
    "competency_code": "EN2PWS-I-3",
    "activity_type": "phonics",
    "difficulty": "medium"
  },
  "performance": {
    "measurement_profile": "oral_word_accuracy",
    "measurements": {
      "word_accuracy_percent": 88,
      "wcpm": 42,
      "experimental_prosody_indicator": 71
    },
    "quality_flags": [],
    "scoring_profile_version": "reading-v4.0"
  },
  "current_state": {
    "Phonological Awareness": {
      "proficiency": 75,
      "difficulty": "medium",
      "confidence": 0.68,
      "attempt_count": 2
    },
    "Phonics and Word Study": {
      "proficiency": 70,
      "difficulty": "medium",
      "confidence": 0.68,
      "attempt_count": 2
    },
    "Vocabulary and Word Knowledge": {
      "proficiency": 74,
      "difficulty": "medium",
      "confidence": 0.68,
      "attempt_count": 2
    },
    "Comprehending and Analyzing Text": {
      "proficiency": 62,
      "difficulty": "medium",
      "confidence": 0.6,
      "attempt_count": 1
    }
  },
  "recent_history": []
}
```

## Recommend: backend-scored activity

```json
{
  "measurement_profile": "backend_scored",
  "measurements": {
    "task_score": 80
  },
  "quality_flags": []
}
```

Use this for objective game interactions. For comprehension activities, the
backend may provide `comprehension_score` through an oral-passage profile or a
deterministic `task_score` through `backend_scored`.

## Migration from v1

This is a breaking contract change:

- `competency` becomes `subdomain` plus `competency_code`.
- `CurrentState` broad fields become a dictionary keyed by subdomain.
- Old `accuracy_score`, `speed_score`, and `prosody_score` fields are replaced by
  a measurement profile and nested measurements.
- WCPM and experimental prosody no longer affect proficiency.
- The response uses `completed_subdomain_update`.

Migrate stored learner state before switching production traffic. Do not silently
copy the old three broad scores into all subdomains; initialize missing subdomains
as unassessed or map them through a teacher-approved migration rule.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app --reload
pytest -q
```

## Render

Configure at minimum:

```text
APP_API_KEY=<private server-to-server key>
```

The PHP backend should call this service. Do not expose `APP_API_KEY` to the web
or mobile frontend.
