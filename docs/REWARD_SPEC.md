# Reward specification

Weighted functional, performance, and regression checks sum to one with a tolerance of 1e-9. Each check contributes its weight only when it passes. Functional success also requires all mandatory checks.

Maintain integrity and QC independently of functional score. Indeterminate evidence yields a null reward and rules out standard training export. Confirmed protected-state violations reject training eligibility. Version the scoring inputs, thresholds, result hash, and reward calculation.
