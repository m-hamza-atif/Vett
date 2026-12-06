from jobs.evaluation.tune_verdict import LabelledIdea, measure, tune
from test_verdict import RULES, example


def test_calibration_reports_false_go_separately() -> None:
    rows = [
        LabelledIdea(request=example((3.6,) * 6), label="NO-GO", reviewed_by=["a", "b"]),
        LabelledIdea(request=example((4.5,) * 6), label="GO", reviewed_by=["a", "b"]),
        LabelledIdea(request=example((3.0,) * 6), label="PIVOT", reviewed_by=["a", "b"]),
    ]
    assert measure(rows, RULES)["human_no_go_predicted_go"] == 1
    selected, report = tune(rows, RULES)
    assert report["before"]["confusion_matrix"]["NO-GO"]["GO"] == 1
    assert report["after"]["human_no_go_predicted_go"] == 0
    assert selected.thresholds["go"] > RULES.thresholds["go"]
    assert RULES.thresholds["go"] == 70
