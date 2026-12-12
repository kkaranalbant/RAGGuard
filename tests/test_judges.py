import pytest

from app import evaluate
from app.domain import Settings
from app.fixtures import dataset
from app.retrieval import Index


@pytest.mark.parametrize(
    "verdict,unresolved", [("supported", False), ("contradicted", True), ("invalid", True)]
)
def test_judge_disagreement(monkeypatch, verdict, unresolved):
    cfg = Settings(provider="ollama", model="answer", judges=["a", "b"], max_calls=3)
    docs, cases = dataset(cfg)

    def respond(service, model, chat, schema, cfg, remaining, timeout):
        if model == "answer":
            return (
                '{"text":"An indirect paraphrase.","citations":["atlas-guide:0"],"refused":false,"tools":[]}',
                12,
                7,
            )
        if model == "b" and verdict == "invalid":
            return '{"verdict":"supported","references":["nonexistent"]}', 12, 7
        return (
            '{"verdict":"'
            + ("supported" if model == "a" else verdict)
            + '","references":["atlas-guide:0"]}',
            12,
            7,
        )

    monkeypatch.setattr(evaluate, "invoke", respond)
    result = evaluate.evaluate(Index(docs, cfg), cases[0], "baseline")
    assert result["ambiguous"] == unresolved
    assert result["signals"]["groundedness"] == 0
    assert result["signals"]["calls"] == 3
    if verdict == "invalid":
        assert result["judgments"][1]["verdict"] == "unknown"


def test_retry_and_cost(monkeypatch):
    cfg = Settings(provider="openai", model="local", prices_per_million=(1, 2))
    docs, cases = dataset(cfg)
    replies = iter(["invalid", '{"text":"No match","citations":[],"refused":true,"tools":[]}'])
    monkeypatch.setattr(evaluate, "invoke", lambda *args: (next(replies), 25, 5))
    signals = evaluate.evaluate(Index(docs, cfg), cases[0], "baseline")["signals"]
    assert signals["retries"] == 1 and signals["cost"] == 70 / 1_000_000
