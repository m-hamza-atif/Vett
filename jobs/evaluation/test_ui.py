from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from services.scorer_verdict.src.engine import decide
from services.ui.src.gateway import Gateway, parse_events

from test_verdict import RULES, example

APP = Path(__file__).resolve().parents[2] / "services/ui/src/app.py"


def button(at, label):
    return next(item for item in at.button if item.label == label)


@pytest.fixture
def gateway(monkeypatch):
    calls = []
    state = {"status": "needs_answer"}
    fixture = example()
    verdict = decide(fixture, RULES).model_dump(mode="json")

    def request(self, method, path, **kwargs):
        calls.append((method, path, kwargs.get("json") or kwargs.get("params")))
        if path == "/auth/login":
            return {"access_token": "test-token"}
        if path == "/profile":
            return {**fixture.profile.model_dump(), **(kwargs.get("json") or {})}
        if path in {"/validate", "/discover"}:
            return {"run_id": "test-run"}
        if path == "/runs/test-run/answer":
            state["status"] = "needs_approval"
            return {"run_id": "test-run"}
        if path == "/runs/test-run/approve":
            state["status"] = "complete"
            return {"run_id": "test-run"}
        if path == "/runs/test-run":
            return {"status": state["status"], "tokens_in": 4, "tokens_out": 2,
                    "verdicts": [verdict], "evidence": [item.model_dump(mode="json") for item in fixture.evidence]}
        if path.endswith("/challenge"):
            return {**verdict, "idea_id": "idea", "version": 2}
        if path.endswith("/whatif"):
            return {"run_id": "test-run"}
        if path == "/ideas":
            return [{"idea_id": "idea", "title": "First"}, {"idea_id": "idea-2", "title": "Second"}]
        if path.endswith("/versions"):
            return [{"verdict_result": verdict, "evidence": []}]
        if path == "/ideas/compare":
            return {"ideas": [{"verdict_result": verdict}, {"verdict_result": verdict}]}
        raise AssertionError(path)

    def events(self, run_id, after):
        yield after + 1, {"event": "step", "agent": "Skeptic", "tool": "score"}
        yield after + 2, {"event": state["status"], "question": "Who is it for?",
                          "requested_budget": {"steps": 20, "tokens": 10000, "cost_usd": 0.03}}

    monkeypatch.setenv("GATEWAY_URL", "http://gateway.test")
    monkeypatch.setattr(Gateway, "request", request)
    monkeypatch.setattr(Gateway, "events", events)
    return calls, state


def test_sign_in_and_save_profile(gateway):
    calls, _ = gateway
    app = AppTest.from_file(APP, default_timeout=15).run()
    assert not app.exception
    app.text_input[0].set_value("user@example.com")
    app.text_input[1].set_value("an-example-password")
    button(app, "Sign in").click().run()
    app.sidebar.radio[0].set_value("Profile").run()
    next(item for item in app.text_input if item.label.startswith("Skills")).set_value("Python, SQL")
    button(app, "Save profile").click().run()
    assert any(method == "PUT" and path == "/profile" and data["skills"] == ["Python", "SQL"]
               for method, path, data in calls)
    assert not app.exception


def test_validate_answers_approves_and_renders_verdict(gateway):
    calls, _ = gateway
    app = AppTest.from_file(APP, default_timeout=15)
    app.session_state["token"] = "test-token"
    app.run()
    app.sidebar.radio[0].set_value("Validate").run()
    app.text_area[0].set_value("A calendar for clubs")
    button(app, "Start validation").click().run()
    assert any(path == "/validate" for _, path, _ in calls), [item.value for item in app.exception]
    next(item for item in app.text_area if item.label == "Who is it for?").set_value("Campus club organisers")
    button(app, "Send answer").click().run()
    button(app, "Approve budget").click().run()
    assert any(item.value == "GO" for item in app.subheader)
    assert any(item.label == "Weighted score" for item in app.metric)
    assert any(path == "/runs/test-run/answer" for _, path, _ in calls)
    assert any(data == {"approve": True} for _, path, data in calls if path.endswith("/approve"))
    assert not app.exception


def test_history_compares_six_dimensions(gateway):
    app = AppTest.from_file(APP, default_timeout=15)
    app.session_state["token"] = "test-token"
    app.run()
    app.sidebar.radio[0].set_value("Idea history").run()
    app.multiselect[0].set_value(["idea", "idea-2"]).run()
    button(app, "Compare").click().run()
    assert not app.exception
    assert len(app.table[0].value) == 6


def test_history_can_start_a_new_version(gateway):
    calls, _ = gateway
    app = AppTest.from_file(APP, default_timeout=15)
    app.session_state["token"] = "test-token"
    app.run()
    app.sidebar.radio[0].set_value("Idea history").run()
    button(app, "Validate a new version").click().run()
    assert any(path == "/ideas/idea/whatif" and data["change"] for _, path, data in calls)
    assert app.sidebar.radio[0].value == "Validate"
    assert not app.exception


def test_event_parser_resumes_after_the_last_id():
    lines = iter(['id: 2', 'event: step', 'data: {"agent":"Skeptic"}', '',
                  ': heartbeat', '', 'id: 3', 'event: usage', 'data: {"tokens_out":2}', ''])
    assert list(parse_events(lines, 2)) == [(3, {"event": "usage", "tokens_out": 2})]
