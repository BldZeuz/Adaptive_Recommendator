# Adaptive Recommender API v2 - Test Report

## Validation

- `python -m py_compile` passed for all Python source and test files.
- `git diff --check` passed.
- FastAPI request/response models and routes were exercised with `TestClient`.

## Automated tests

```text
................                                                         [100%]
17 passed
```

Covered behavior:

- v2 health and metadata contracts
- grade-specific MATATAG subdomains
- partial initial assessment and unassessed-subdomain priority
- rejection of subdomains unavailable for the learner's grade
- oral phonics scored from word accuracy rather than WCPM or prosody
- comprehension requiring answered-item evidence
- backend-scored game activities
- activity/measurement-profile mismatch rejection
- blocking audio-quality flags causing retry without proficiency changes
- updating only the completed subdomain
- weakest-subdomain prioritization
- balanced subdomain rotation
- repeated-evidence difficulty promotion
- protection against difficulty changes from mismatched activity levels
- complete grade-state validation
- grade validation for recent attempt history
- backend activity-selection query output

The remaining warning comes from the installed Starlette `TestClient` dependency
using a deprecated AnyIO type alias; it is not emitted by the recommender code.
