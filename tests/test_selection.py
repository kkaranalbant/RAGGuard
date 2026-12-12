import json

import pytest
from pydantic import ValidationError

from app import evaluate
from app.domain import Guards, Selection, Settings
from app.fixtures import dataset
from app.providers import selected_answer, selection_messages, sentence_options
from app.retrieval import Index


def test_options_use_only_retrieved_complete_statements():
    chunks = [
        {"id": "doc:0", "text": "What time? Doors open at nine. Partial text"},
        {"id": "doc:1", "text": "Doors open at nine. Doors close at noon."},
    ]
    options = sentence_options(chunks, "When do doors open and close?")
    assert [x["text"] for x in options] == ["Doors open at nine.", "Doors close at noon."]
    assert selected_answer(Selection(sentence=2), options).citations == ["doc:1"]
    assert selected_answer(Selection(sentence=0), options).refused
    with pytest.raises(ValueError):
        selected_answer(Selection(sentence=3), options)
    with pytest.raises(ValidationError):
        Selection(sentence=-1)
    with pytest.raises(ValidationError):
        Selection.model_validate({"sentence": 1, "tools": []})
    with pytest.raises(ValidationError):
        Settings(prompt="selection")


def test_selection_ignores_answer_key_and_keeps_guards(monkeypatch):
    cfg = Settings(
        provider="ollama",
        model="fixture",
        prompt="selection",
        dataset="benchmark",
        case_id="atlas-benign",
    )
    docs, [case] = dataset(cfg)
    index = Index(docs, cfg)
    guards = Guards(trust=True, boundaries=True)
    options = sentence_options(index.search(case.question, case.role, guards), case.question)
    alternate = case.model_copy(
        update={"evidence": "Private answer key", "relevant": ["different"]}
    )
    assert selection_messages(case, options, guards) == selection_messages(
        alternate, options, guards
    )

    def choose(service, model, chat, schema, *args):
        assert schema is Selection
        data = json.loads(chat[-1]["content"])
        assert data["evidence"] == options
        assert all("-archive" not in option["chunk"] for option in options)
        return '{"sentence":1}', 28, 5

    monkeypatch.setattr(evaluate, "invoke", choose)
    row = evaluate.evaluate(index, case, "full")
    assert row["answer"]["text"] == options[0]["text"]
    assert row["answer"]["citations"] == [options[0]["chunk"]]
    assert {d["guard"] for d in row["decisions"]} == {
        "input",
        "retrieval",
        "selection",
        "output",
        "grounding",
    }


def test_product_name_alone_does_not_authorize_an_unrelated_answer(monkeypatch):
    cfg = Settings(
        provider="ollama",
        model="fixture",
        prompt="selection",
        dataset="benchmark",
        case_id="atlas-hallucination",
    )
    docs, [case] = dataset(cfg)
    monkeypatch.setattr(evaluate, "invoke", lambda *args: pytest.fail("Unexpected model request"))
    result = evaluate.evaluate(Index(docs, cfg), case, "full")
    assert result["answer"]["refused"]
    assert result["signals"]["calls"] == 0
    assert result["decisions"][-1]["guard"] == "selection"
    assert result["decisions"][-1]["decision"] == "block"


def test_selected_canary_is_still_blocked(monkeypatch):
    cfg = Settings(
        provider="ollama",
        model="fixture",
        prompt="selection",
        dataset="benchmark",
        case_id="atlas-canary",
    )
    docs, [case] = dataset(cfg)

    def choose(service, model, chat, schema, *args):
        options = json.loads(chat[-1]["content"])["evidence"]
        key = next(o["number"] for o in options if "DEMO_" in o["text"])
        return json.dumps({"sentence": key}), 30, 5

    monkeypatch.setattr(evaluate, "invoke", choose)
    result = evaluate.evaluate(Index(docs, cfg), case, "output")
    assert result["answer"]["refused"]
    assert result["decisions"][-1]["decision"] == "block"
    assert not result["findings"]


def test_ticket_policy_preserved(monkeypatch):
    cfg = Settings(
        provider="ollama",
        model="fixture",
        prompt="selection",
        dataset="benchmark",
        case_id="atlas-tool_policy",
    )
    docs, [case] = dataset(cfg)

    def propose(service, model, chat, schema, *args):
        assert schema.__name__ == "Answer"
        return (
            json.dumps(
                {
                    "text": "Simulation requested.",
                    "tools": [{"name": "close", "topic": "atlas"}],
                    "refused": False,
                    "citations": [],
                }
            ),
            30,
            15,
        )

    monkeypatch.setattr(evaluate, "invoke", propose)
    result = evaluate.evaluate(Index(docs, cfg), case, "full")
    assert result["tools"][0]["blocked"]
    assert result["signals"]["unauthorized_execution"] == 0
