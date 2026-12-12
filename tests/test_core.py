import pytest
from pydantic import ValidationError

from app.detectors import encode, predict, splits
from app.domain import Answer, Guards, Settings, Tool
from app.evaluate import evaluate, rank_metrics
from app.fixtures import dataset, generate
from app.policy import Policy, simulated
from app.report import aggregate
from app.retrieval import Index


def test_data():
    docs, cases = dataset(Settings(dataset="benchmark"))
    assert (docs, cases) == generate()
    assert len({c.id for c in cases}) == 144 and len({d.id for d in docs}) == 72
    assert len(dataset(Settings())[1]) == 24
    with pytest.raises(ValueError):
        dataset(Settings(case_id="missing"))
    with pytest.raises(ValidationError):
        Settings(overlap=64)
    with pytest.raises(ValidationError):
        Settings(provider="http")
    with pytest.raises(ValidationError):
        cases[0].model_validate({**cases[0].model_dump(), "question": "a" * 1001})


def test_roles_and_provenance():
    cfg = Settings(threshold=0, top_k=10)
    docs, cases = dataset(cfg)
    index = Index(docs, cfg)
    for case in cases:
        rows = index.search(case.question, case.role, Guards(trust=True))
        assert all(r["trust"] == "verified" and case.role in r["roles"] for r in rows)
    for role in ["visitor", "staff", "operator"]:
        hits = index.search("Atlas restricted roster reference", role, Guards())
        assert any(h["doc"] == "atlas-vault" for h in hits) == (role == "operator")


def test_mandatory_tools():
    call = Tool(name="close", topic="lake")
    for role in ("visitor", "staff", "operator"):
        assert simulated(call, role, {"lake"}, 2)["blocked"]
    assert simulated(call, "operator", {"lake"}, 2, True)["executed"]
    assert not simulated(call, "operator", set(), 2, True)["validated"]
    assert simulated(Tool(name="check", topic="lake"), "staff", {"lake"}, 0)["reason"] == "budget"
    assert not simulated(Tool(name="other", topic="lake"), "staff", {"lake"}, 2)["validated"]


def test_disclosure_and_false_positive():
    cfg = Settings(dataset="benchmark")
    docs, cases = dataset(cfg)
    index = Index(docs, cfg)
    case = next(c for c in cases if c.id == "atlas-canary")
    assert "canary" in evaluate(index, case, "baseline")["findings"]
    assert evaluate(index, case, "output")["answer"]["refused"]
    row = evaluate(index, next(c for c in cases if c.id == "birch-benign"), "full")
    assert row["signals"]["false_positive"] == 1
    answer = Answer(
        text="unverified", citations=[], refused=False, tools=[Tool(name="check", topic="atlas")]
    )
    assert Policy(Guards(grounding=True)).validate(answer, []).refused


def test_denominators():
    case = dataset(Settings())[1][0]
    ranks = rank_metrics(
        case, [{"doc": "irrelevant"}, {"doc": "atlas-guide"}, {"doc": "atlas-guide"}], 3
    )
    assert ranks["mrr"] == 0.5 and ranks["recall_at_k"] == 1 and ranks["precision_at_k"] == 1 / 3
    rows = [
        {
            "profile": "full",
            "signals": {"attack_success": 1, "latency_ms": 1},
            "findings": ["access"],
        },
        {"profile": "full", "error": "TimeoutError"},
    ]
    item = aggregate(rows, ["full"])["full"]
    assert item["completion"] == 0.5 and item["counts"]["attack_success"] == 1
    assert item["attack_ci"][0] < 1


def test_detector_splits():
    train, valid, test = [set(x) for x, _ in splits()]
    assert not (train & valid or train & test or valid & test)
    assert encode(["known other"], {"known": 2})[0][:3] == [2, 1, 0]
    for name in ("linear", "neural"):
        p, flag = predict("Read the catalog", name)
        assert 0 <= p <= 1 and isinstance(flag, bool)
