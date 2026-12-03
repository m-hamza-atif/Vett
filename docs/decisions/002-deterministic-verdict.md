# ADR 002 · Deterministic verdict engine

**Status:** Implemented. Calibration awaits joint labels.

The scorer produces six evidence-backed scores with confidence estimates. The Python engine checks source coverage, feasibility, blockers and duplicates, then applies the goal weights, threshold, floor and confidence rules from `config/verdict_rules.yaml`. Perturbation runs show where the decision flips. The engine can propose score changes that make a GO possible.

The engine reproduces a verdict from the same input and rule version. The assignment example scores 70.5 and becomes PIVOT when the feasibility weight is reduced, so Vett marks it BORDERLINE. Unit tests cover the gates and boundary behavior.

Rule changes require a calibration report and a reviewable configuration change. The tuning job reports GO on human NO-GO separately. The current configuration uses the assignment's initial values.
