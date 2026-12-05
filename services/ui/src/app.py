import os
from typing import Any
from urllib.parse import quote, urlsplit

import streamlit as st

from schemas import StudentProfile
from services.ui.src.gateway import Gateway, GatewayError

DIMENSIONS = {
    "demand_pain": "Demand & pain", "competition": "Competition",
    "differentiation": "Differentiation", "feasibility": "Feasibility",
    "risk": "Risk", "learning": "Learning",
}
DEFAULT_PROFILE = {
    "user_id": "", "skills": [], "hours_per_week": 8, "weeks_available": 6,
    "team_size": 1, "compute": "laptop", "goal": "course_project", "interests": [],
}


def api(method: str, path: str, **kwargs: Any) -> Any:
    return Gateway(st.session_state.gateway_url, st.session_state.get("token", "")).request(method, path, **kwargs)


def route_id(value: str) -> str:
    return quote(value, safe="")


def split_tags(text: str) -> list[str]:
    return list(dict.fromkeys(piece.strip() for piece in text.split(",") if piece.strip()))


def auth() -> None:
    st.markdown("#### VETT")
    st.title("Give your next idea a fair test.")
    st.write("Find a starting point, check the evidence, and see what fits your time and goals.")
    login, register = st.tabs(["Sign in", "Create account"])
    for tab, path, label in ((login, "/auth/login", "Sign in"),
                             (register, "/auth/register", "Create account")):
        with tab, st.form(path):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            if st.form_submit_button(label, type="primary"):
                try:
                    reply = api("POST", path, json={"email": email.strip(), "password": password})
                    token = reply.get("access_token") if isinstance(reply, dict) else None
                    if not token and path.endswith("register"):
                        reply = api("POST", "/auth/login", json={"email": email.strip(), "password": password})
                        token = reply.get("access_token") if isinstance(reply, dict) else None
                    if not token:
                        raise GatewayError("The gateway did not return a session token.")
                    st.session_state.token = token
                    st.rerun()
                except GatewayError as exc:
                    st.error(str(exc))


def edit_profile(profile: dict[str, Any]) -> None:
    st.title("Your profile")
    with st.form("profile-edit"):
        skills = st.text_input("Skills, separated by commas", ", ".join(profile["skills"]))
        interests = st.text_input("Interests, separated by commas", ", ".join(profile["interests"]))
        a, b, c = st.columns(3)
        hours = a.number_input("Hours per week", min_value=1, max_value=168, value=profile["hours_per_week"])
        weeks = b.number_input("Weeks available", min_value=1, max_value=520, value=profile["weeks_available"])
        team = c.number_input("Team size", min_value=1, max_value=100, value=profile["team_size"])
        goals = ["course_project", "portfolio", "startup"]
        goal = st.selectbox("Goal", goals, index=goals.index(profile["goal"]),
                            format_func=lambda value: value.replace("_", " ").title())
        choices = ["laptop", "free_gpu", "paid"]
        compute = st.selectbox("Compute", choices, index=choices.index(profile["compute"]),
                               format_func=lambda value: value.replace("_", " ").title())
        if st.form_submit_button("Save profile", type="primary"):
            payload = StudentProfile.model_validate({
                **profile, "skills": split_tags(skills), "interests": split_tags(interests),
                "hours_per_week": hours, "weeks_available": weeks, "team_size": team,
                "goal": goal, "compute": compute,
            })
            try:
                updated = api("PUT", "/profile", json=payload.model_dump(exclude={"user_id"}))
                st.session_state.profile = {**DEFAULT_PROFILE, **(updated or payload.model_dump())}
                st.success("Profile saved.")
            except GatewayError as exc:
                st.error(str(exc))


def set_run(reply: dict[str, Any]) -> None:
    if not isinstance(reply, dict) or not reply.get("run_id"):
        raise GatewayError("The gateway did not return a run ID.")
    st.session_state.run_id = reply["run_id"]
    st.session_state.run_offset = 0
    st.session_state.run_events = []
    st.session_state.pop("challenge_result", None)


def start(mode: str, text: str) -> None:
    key = "idea" if mode == "validate" else "niche"
    set_run(api("POST", "/" + mode, json={key: text.strip()}))


def new_run(mode: str) -> None:
    st.title("Discover ideas" if mode == "discover" else "Validate an idea")
    with st.form(mode):
        if mode == "discover":
            text = st.text_input("Niche or problem area (optional)", placeholder="For example, accessibility for campus events")
        else:
            text = st.text_area("What are you thinking of building?", max_chars=6000,
                                placeholder="Describe the problem, who has it, and what you would build.")
        if st.form_submit_button("Start discovery" if mode == "discover" else "Start validation", type="primary"):
            if mode == "validate" and not text.strip():
                st.warning("Enter an idea first.")
            else:
                try:
                    start(mode, text)
                except GatewayError as exc:
                    st.error(str(exc))


def show_evidence(score: dict[str, Any], evidence: dict[str, Any]) -> None:
    for identifier in score.get("evidence_ids", []):
        item = evidence.get(identifier, {})
        url = str(item.get("url", ""))
        if urlsplit(url).scheme in {"http", "https"}:
            st.link_button(f"{item.get('source', 'Source')} · {identifier}", url)
            if item.get("quote"):
                st.caption(item["quote"])
        else:
            st.caption(identifier)


def verdict_card(verdict: dict[str, Any], evidence: list[dict[str, Any]], *, actions: bool = True) -> None:
    status = verdict["verdict"]
    st.subheader(status.replace("_", " "))
    if status == "INSUFFICIENT_EVIDENCE":
        st.info("The system could not verify enough independent evidence or confident scores to issue a verdict.")
    elif status == "GO":
        st.success("The idea meets the current gates and score threshold.")
    elif status == "PIVOT":
        st.warning("The idea needs changes before it meets the GO threshold.")
    else:
        st.error("The idea falls below the threshold or has a failed gate.")
    a, b, c = st.columns(3)
    a.metric("Weighted score", f"{verdict['score']:.1f} / 100")
    b.metric("Confidence", f"{verdict['confidence']:.0%}")
    c.metric("Stability", verdict["stability"].title())
    with st.expander("Decision gates", expanded=True):
        for key, gate in verdict.get("gates", {}).items():
            st.write(f"**{key.title()} · {gate['status'].upper()}**")
            st.write(gate["detail"])
    indexed = {item["evidence_id"]: item for item in evidence if "evidence_id" in item}
    scores = {item["dimension"]: item for item in verdict.get("scores", [])}
    for key, name in DIMENSIONS.items():
        score = scores.get(key)
        if score is None:
            with st.expander(name + " · No supported score"):
                st.write("This dimension has no verified score for this run.")
            continue
        with st.expander(f"{name} · {score['score']:g} / 5"):
            st.caption(f"Weight {verdict.get('weights', {}).get(key, 0):g}% · Confidence {score['confidence']:.0%}")
            st.write(score["reason"])
            show_evidence(score, indexed)
    if flips := verdict.get("sensitivity", {}).get("flipped", []):
        with st.expander("What flips the verdict?"):
            for item in flips:
                st.write(item)
    if actions:
        verdict_actions(verdict, scores)


def verdict_actions(verdict: dict[str, Any], scores: dict[str, dict[str, Any]]) -> None:
    idea_id = verdict["idea_id"]
    path = "/ideas/" + route_id(idea_id)
    key = f"{idea_id}-{verdict['version']}-{verdict['run_id']}"
    suggestion = verdict.get("what_would_make_go")
    if suggestion:
        with st.expander("What would make this GO?"):
            with st.form(f"whatif-{key}"):
                change = st.text_area("Proposed change", suggestion["change"])
                st.caption(f"Estimated score after the suggested change: {suggestion['new_score']:.1f}.")
                if st.form_submit_button("Validate a new version") and change.strip():
                    try:
                        reply = api("POST", path + "/whatif", json={"change": change.strip()})
                        if isinstance(reply, dict) and reply.get("run_id"):
                            set_run(reply)
                            st.session_state.next_page = "Validate"
                            st.rerun()
                        st.success("New version saved. View it in Idea history.")
                    except GatewayError as exc:
                        st.error(str(exc))
    if scores:
        with st.expander("Challenge a claim"), st.form(f"challenge-{key}"):
            dimension = st.selectbox("Dimension", list(scores), format_func=DIMENSIONS.__getitem__)
            claim = st.text_area("Claim to challenge", placeholder="Paste the specific claim you want checked.")
            if st.form_submit_button("Challenge") and claim.strip():
                try:
                    result = api("POST", path + "/challenge", json={
                        "run_id": verdict["run_id"], "dimension": dimension, "claim": claim.strip(),
                    })
                    if isinstance(result, dict) and result.get("verdict"):
                        st.session_state.challenge_result = result
                    st.success("Challenge reviewed. See the result below or in Idea history.")
                except GatewayError as exc:
                    st.error(str(exc))


def paused_action(run_id: str, status: str, last: dict[str, Any]) -> None:
    prefix = "/runs/" + route_id(run_id)
    if status == "needs_answer":
        with st.form(f"answer-{run_id}"):
            answer = st.text_area(last.get("question", "Add details about the user and the problem."))
            if st.form_submit_button("Send answer") and answer.strip():
                api("POST", prefix + "/answer", json={"answer": answer.strip()})
                st.rerun()
    elif status == "needs_approval":
        requested = last.get("requested_budget") or {}
        st.warning("Approve these limits to continue.")
        if requested:
            st.write(f"{requested['steps']} steps · {requested['tokens']:,} reserved tokens · "
                     f"up to ${requested['cost_usd']:.2f}")
            st.caption("These are upper limits. Local model calls have no API charge.")
        yes, no = st.columns(2)
        for col, label, approved in ((yes, "Approve budget", True), (no, "Decline", False)):
            if col.button(label, key=f"{label}-{run_id}"):
                api("POST", prefix + "/approve", json={"approve": approved})
                st.rerun()


def show_challenge(idea_id: str, evidence: list[dict[str, Any]]) -> None:
    challenge = st.session_state.get("challenge_result")
    if challenge and challenge["idea_id"] == idea_id:
        st.markdown("#### Challenge result")
        verdict_card(challenge, evidence, actions=False)


@st.fragment(run_every=3)
def run_view() -> None:
    run_id = st.session_state.get("run_id")
    if not run_id:
        return
    try:
        run = api("GET", f"/runs/{route_id(run_id)}")
        path_id = route_id(run_id)
        gateway = Gateway(st.session_state.gateway_url, st.session_state.token)
        offset = st.session_state.run_offset
        status = run["status"]
        received_status = any(event.get("event") == status for event in st.session_state.run_events)
        if status in {"queued", "running"} or not received_status:
            for seq, event in gateway.events(path_id, offset):
                st.session_state.run_offset = seq
                st.session_state.run_events.append(event)
        events = st.session_state.run_events
        st.write(f"**Run status** · {status.replace('_', ' ').title()}")
        shown = [event for event in events if event.get("event") in {"step", "abstain", "usage", "source_unavailable"}]
        with st.expander("Agent activity", expanded=status in {"queued", "running"}):
            if run.get("tokens_in") is not None:
                st.caption(f"{run['tokens_in'] + run.get('tokens_out', 0):,} tokens · "
                           f"${run.get('cost_usd', 0):.4f} estimated spend")
            for event in shown[-16:]:
                if event["event"] != "usage":
                    st.write(" · ".join(str(event[item]) for item in ("agent", "tool", "dimension") if item in event)
                             or event["event"].replace("_", " ").title())
        last: dict[str, Any] = next((event for event in reversed(events) if event.get("event") == status), {})
        paused_action(run_id, status, {**run, **last})
        if status == "failed":
            st.error(run.get("error") or last.get("detail") or "This run stopped before a verdict.")
        if status == "complete":
            for item in run.get("proposals", []):
                st.subheader(item["name"])
                st.write(item["description"])
                if gap := item.get("gap"):
                    st.write(gap["statement"])
                    st.caption(gap["evidence_id"])
            if not run.get("verdicts"):
                st.info("No idea had enough support to complete validation.")
            for verdict in run.get("verdicts", []):
                evidence = run.get("evidence_by_idea", {}).get(verdict["idea_id"], run.get("evidence", []))
                verdict_card(verdict, evidence)
                show_challenge(verdict["idea_id"], evidence)
    except GatewayError as exc:
        st.error(str(exc))


def history() -> None:
    st.title("Idea history")
    items = api("GET", "/ideas")
    if not items:
        st.info("Completed ideas will appear here.")
        return
    names = {item["idea_id"]: item.get("title") or item.get("idea") or item["idea_id"] for item in items}
    idea_id = st.selectbox("Idea", list(names), format_func=names.__getitem__)
    versions = api("GET", f"/ideas/{route_id(idea_id)}/versions")
    if versions:
        selected = st.selectbox("Version", versions,
                                format_func=lambda row: f"Version {row.get('verdict_result', row)['version']}")
        verdict_card(selected.get("verdict_result", selected), selected.get("evidence", []))
        show_challenge(idea_id, selected.get("evidence", []))
    selection = st.multiselect("Compare two ideas", list(names), max_selections=2, format_func=names.__getitem__)
    if st.button("Compare", disabled=len(selection) != 2):
        reply = api("GET", "/ideas/compare", params={"ids": ",".join(selection)})
        compared = reply["ideas"] if isinstance(reply, dict) else reply
        if len(compared) != 2:
            raise GatewayError("The gateway did not return two ideas to compare.")
        indexed = [{score["dimension"]: score["score"] for score in row.get("verdict_result", row)["scores"]}
                   for row in compared]
        st.table([{"Dimension": name, f"A · {names[selection[0]]}": indexed[0].get(key),
                   f"B · {names[selection[1]]}": indexed[1].get(key)} for key, name in DIMENSIONS.items()])


def main() -> None:
    st.set_page_config(page_title="Vett · Student project lab", page_icon="◇", layout="centered")
    st.session_state.gateway_url = os.getenv("GATEWAY_URL", "")
    if not st.session_state.gateway_url:
        st.error("GATEWAY_URL is missing.")
        return
    if not st.session_state.get("token"):
        auth()
        return
    if next_page := st.session_state.pop("next_page", None):
        st.session_state.navigation = next_page
    with st.sidebar:
        st.markdown("### Vett")
        page = st.radio("Navigate", ("Discover", "Validate", "Idea history", "Profile"),
                        key="navigation", label_visibility="collapsed")
        if st.button("Sign out"):
            st.session_state.clear()
            st.rerun()
    try:
        if page == "Profile":
            if "profile" not in st.session_state:
                profile = api("GET", "/profile")
                st.session_state.profile = {**DEFAULT_PROFILE, **(profile or {})}
            edit_profile(st.session_state.profile)
        elif page == "Idea history":
            history()
        else:
            new_run(page.lower())
            run_view()
    except GatewayError as exc:
        st.error(str(exc))


main()
