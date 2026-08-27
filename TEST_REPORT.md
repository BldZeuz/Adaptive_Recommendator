# Adaptive Recommender API v1 - Test Report

## Syntax validation

All Python source files passed `python -m py_compile`.

## Automated tests

```text
.........                                                                [100%]
9 passed in 0.32s
```

Covered cases:

- health endpoint
- first-login initialization with equal 80/80/80 scores
- Foundational Reading weighted score
- Reading Fluency weighted score
- Reading Comprehension requires comprehension-question score
- only the completed competency is updated
- weakest competency is prioritized
- equal competency scores use balanced rotation
- difficulty move-up requires repeated supporting evidence
