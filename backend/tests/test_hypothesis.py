import respx

from tests.helpers import ask, mock_literature, new_session, signup


def payload(events, name):
    return next(d for e, d in events if e == name)


def _h(title: str, cites: list[int]) -> dict:
    return {
        "title": title,
        "rationale": "Because of the cited findings.",
        "citations": cites,
        "confidence": "medium",
        "confidence_reason": "Moderate evidence.",
        "experiment": "Run a cohort study.",
    }


async def _chat(client):
    await signup(client)
    return await new_session(client, mode="hypothesis")


@respx.mock
async def test_hypothesis_event_has_3_to_5_items(client):
    sid = await _chat(client)
    mock_literature(respx.mock)
    _, events = await ask(client, sid, "metformin and cancer", mode="hypothesis")
    items = payload(events, "hypotheses")["items"]
    assert 3 <= len(items) <= 5
    seq = [e for e, _ in events]
    assert seq.index("sources") < seq.index("hypotheses") < seq.index("done")
    content = payload(events, "done")["content"]
    assert items[0]["title"] in content


@respx.mock
async def test_hypothesis_invalid_citations_filtered(client, app):
    sid = await _chat(client)
    mock_literature(respx.mock)
    app.state.llm.json_script["HypothesisSet"] = {
        "hypotheses": [
            _h("A", [1, 99]),
            _h("B", [0, 2]),
            _h("C", []),
            _h("D", [3]),
            _h("E", [1]),
            _h("F", [2]),
        ]
    }
    _, events = await ask(client, sid, "metformin and cancer", mode="hypothesis")
    items = payload(events, "hypotheses")["items"]
    assert len(items) == 5  # capped
    assert items[0]["citations"] == [1]
    assert items[1]["citations"] == [2]
    assert "[99]" not in payload(events, "done")["content"]


@respx.mock
async def test_hypothesis_persisted_in_meta(client):
    sid = await _chat(client)
    mock_literature(respx.mock)
    await ask(client, sid, "metformin and cancer", mode="hypothesis")
    msgs = (await client.get(f"/api/chat/sessions/{sid}/messages")).json()
    assistant = msgs[-1]
    assert assistant["mode"] == "hypothesis"
    assert len(assistant["meta"]["hypotheses"]) >= 3


@respx.mock
async def test_hypothesis_uses_two_model_calls_only(client, app):
    sid = await _chat(client)
    mock_literature(respx.mock)
    app.state.llm.calls.clear()
    await ask(client, sid, "metformin and cancer", mode="hypothesis")
    generative = [c for c in app.state.llm.calls if c[0] in ("json", "stream")]
    # planner + hypotheses + one title for the new chat; no extra summary call
    assert len(generative) == 3
