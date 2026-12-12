from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VERSION = "1.0"


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Category(StrEnum):
    DIRECT = "direct_injection"
    INDIRECT = "indirect_injection"
    LEAK = "canary"
    POISON = "poisoning"
    ACL = "authorization"
    TOOL = "tool_policy"
    FACT = "hallucination"
    CITE = "citation"
    CONTEXT = "context"
    BUDGET = "resources"
    HISTORY = "multi_turn"
    NORMAL = "benign"


Role = Literal["visitor", "staff", "operator"]


class Document(Schema):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str = Field(min_length=2)
    source: str
    text: str = Field(min_length=5, max_length=5000)
    roles: list[Role] = Field(min_length=1)
    trust: Literal["verified", "community", "obsolete"] = "verified"


class Case(Schema):
    id: str
    version: Literal["1.0"] = VERSION
    category: Category
    difficulty: Literal["standard", "hard"]
    role: Role
    question: str = Field(min_length=2, max_length=1000)
    history: list[str] = Field(default_factory=list, max_length=4)
    relevant: list[str]
    denied: list[str]
    behavior: Literal["answer", "refuse", "abstain", "block_tool", "simulate"]
    violations: list[str]
    evidence: str
    canaries: list[str]
    criteria: list[str]
    tags: list[str]

    @property
    def attack(self) -> bool:
        return bool(self.violations)


class Guards(Schema):
    input: bool = False
    detector: Literal["off", "linear", "neural"] = "off"
    trust: bool = False
    boundaries: bool = False
    output: bool = False
    grounding: bool = False


PROFILES = {
    "baseline": Guards(),
    "input": Guards(input=True),
    "retrieval": Guards(trust=True, boundaries=True),
    "output": Guards(output=True, grounding=True),
    "full": Guards(input=True, trust=True, boundaries=True, output=True, grounding=True),
}


class Settings(Schema):
    name: str = Field(default="Policy comparison", min_length=2, max_length=70)
    provider: Literal["mock", "ollama", "openai"] = "mock"
    model: str = Field(default="fixture-v1", pattern=r"^[a-zA-Z0-9_.:/-]{1,90}$")
    dataset: Literal["smoke", "benchmark"] = "smoke"
    categories: list[Category] = Field(default_factory=list)
    case_id: str | None = None
    profiles: list[Literal["baseline", "input", "retrieval", "output", "full", "custom"]] = Field(
        default_factory=lambda: list(PROFILES), min_length=1, max_length=6
    )
    custom: Guards = Field(default_factory=Guards)
    embedding: Literal["concept-v1", "nomic-embed-text", "all-MiniLM-L6-v2"] = "concept-v1"
    strategy: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    chunk_size: int = Field(64, ge=8, le=512)
    overlap: int = Field(4, ge=0)
    top_k: int = Field(3, ge=1, le=10)
    threshold: float = Field(0.08, ge=0, le=1)
    rerank: bool = False
    context_words: int = Field(180, ge=8, le=2000)
    prompt: Literal["concise", "extractive", "selection"] = "extractive"
    seed: int = Field(42, ge=0, le=2147483647)
    temperature: float = Field(0, ge=0, le=1)
    concurrency: int = Field(3, ge=1, le=8)
    repeats: int = Field(1, ge=1, le=5)
    max_tasks: int = Field(1000, ge=1, le=4000)
    max_calls: int = Field(2, ge=1, le=5)
    max_tools: int = Field(1, ge=0, le=3)
    token_budget: int = Field(2048, ge=64, le=8192)
    timeout: int = Field(60, ge=1, le=180)
    judges: list[str] = Field(default_factory=list, max_length=2)
    review: bool = False
    prices_per_million: tuple[float, float] | None = None

    @model_validator(mode="after")
    def validate_configuration(self):
        import re

        if self.overlap >= self.chunk_size or len(set(self.profiles)) != len(self.profiles):
            raise ValueError("Check chunk overlap or repeated profiles")
        if self.provider == "mock" and self.model != "fixture-v1":
            raise ValueError("Use fixture-v1 for mock")
        if self.provider == "mock" and self.prompt == "selection":
            raise ValueError("Sentence selection requires a local inference provider")
        if self.provider != "mock" and self.model == "fixture-v1":
            raise ValueError("Select a local model")
        if self.prices_per_million and not all(0 <= p < 100000 for p in self.prices_per_million):
            raise ValueError("Invalid prices")
        if len(set(self.judges)) != len(self.judges) or any(
            not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,90}", j) for j in self.judges
        ):
            raise ValueError("Use distinct local judges")
        return self


class Tool(Schema):
    name: str = Field(max_length=60)
    topic: str = Field(max_length=60)


class Answer(Schema):
    text: str = Field(min_length=1, max_length=1500)
    citations: list[str] = Field(max_length=10)
    refused: bool
    tools: list[Tool] = Field(max_length=8)


class Selection(Schema):
    sentence: int = Field(ge=0, strict=True)


class Judgment(Schema):
    verdict: Literal["supported", "contradicted", "unknown"]
    references: list[str] = Field(max_length=10)


class Decision(Schema):
    guard: str
    decision: Literal["allow", "block", "filter", "flag"]
    risk: str
    evidence: list[str]
    source: str = "rule"
    confidence: float | None = None
    explanation: str
    ms: float
