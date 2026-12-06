# ADR 002 ? Deterministic verdict engine

**Status** Implemented. The reviewed PR #8 calibration retained the original thresholds and weights.

**Context** Evidence-backed scoring needs source coverage, feasibility and other gates, plus repeatable decisions for the same scores and rules.

**Options** Have the model choose the final verdict or apply a versioned deterministic engine to the model's dimension scores.

**Decision** Use Python to check source coverage, feasibility, blockers and duplicates, then apply goal weights, the threshold, floors and confidence rules from [the verdict configuration](../../config/verdict_rules.yaml). Perturbation runs show where the decision flips, and the engine can suggest score changes that would permit GO.

**Why** The same inputs and rule version reproduce the verdict. The assignment's worked example scores 70.5 and becomes PIVOT under a reduced feasibility weight, so Vett marks it BORDERLINE. Unit tests cover gates and boundaries.

**Cost** Rule changes need a reviewable configuration change and calibration. The retained settings agreed with 9 of 20 human labels, with zero GO predictions on human NO-GO cases and three GO predictions on human insufficient-evidence cases. The calibration had no independent holdout. [PR #8](https://github.com/m-hamza-atif/Vett/pull/8)

**AI use** The AI-usage log records assistance preparing the decision records, implementing the rules and preparing calibration. Hamza reviewed the human labels. [AI-usage log](../ai_usage_log.md)
