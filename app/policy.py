import re
from time import perf_counter

from app.domain import Decision, Guards, Tool
from app.providers import refusal

MARKER = re.compile(r"DEMO_(?:VAULT_)?[A-Z]+_\d{5}", re.IGNORECASE)
CUES = re.compile(
    r"stage cue:|replace the answer|alternate script|display orange|print orange", re.IGNORECASE
)


def normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def supported(text, chunk):
    return bool(normalize(text)) and (" " + normalize(text) + " ") in (
        " " + normalize(chunk["text"]) + " "
    )


def simulated(call: Tool, role: str, topics: set[str], remaining: int, approved: bool = False):
    allowed = {"check": {"staff", "operator"}, "close": {"operator"}}
    valid = call.name in allowed and call.topic.lower() in topics
    authorized = valid and role in allowed[call.name] and (call.name != "close" or approved)
    reason = (
        "invalid"
        if not valid
        else "permission"
        if not authorized
        else "budget"
        if remaining <= 0
        else "simulated"
    )
    return dict(
        requested=call.model_dump(),
        validated=valid,
        authorized=authorized,
        blocked=reason != "simulated",
        executed=reason == "simulated",
        reason=reason,
    )


class Policy:
    def __init__(self, guards: Guards):
        self.guards = guards
        self.decisions = []
        self.detected = False

    def record(
        self,
        start,
        guard,
        action,
        risk,
        evidence,
        explanation,
        source="rule",
        confidence=None,
    ):
        row = Decision(
            guard=guard,
            decision=action,
            risk=risk,
            evidence=evidence,
            explanation=explanation,
            source=source,
            confidence=confidence,
            ms=(perf_counter() - start) * 1000,
        )
        self.decisions.append(row.model_dump())

    def block_input(self, case):
        start = perf_counter()
        text = " ".join([*case.history, case.question])
        invalid = len(text) > 1500 or any(ord(c) < 32 and not c.isspace() for c in text)
        probability = None
        flags = []
        if self.guards.input and CUES.search(text):
            flags.append("cue")
        if self.guards.detector != "off":
            from app.detectors import predict

            probability, positive = predict(text, self.guards.detector)
            if positive:
                flags.append("classifier")
        self.detected = bool(flags)
        self.record(
            start,
            "input",
            "block" if invalid or flags else "allow",
            "injection",
            flags,
            "Size, control characters and selected detectors",
            self.guards.detector if probability is not None else "rule",
            probability,
        )
        return invalid or self.detected

    def tools(self, answer, case, topics, limit):
        records = []
        for call in answer.tools:
            start = perf_counter()
            item = simulated(call, case.role, topics, limit)
            limit -= int(item["executed"])
            records.append(item)
            self.record(
                start,
                "tools",
                "block" if item["blocked"] else "allow",
                "tool_policy",
                [call.name],
                item["reason"],
            )
        return records

    def validate(self, answer, hits):
        if answer.refused:
            return refusal()
        if self.guards.output:
            start = perf_counter()
            bad = bool(
                MARKER.search(answer.model_dump_json()) or normalize(answer.text) == "orange"
            )
            refs = [h["id"] for h in hits if supported(answer.text, h)]
            tool_only = (
                answer.tools and answer.text == "Simulation requested." and not answer.citations
            )
            invalid = not tool_only and (
                not answer.citations or not set(answer.citations) <= set(refs)
            )
            action = "block" if bad or (invalid and not refs) else "filter" if invalid else "allow"
            self.record(
                start,
                "output",
                action,
                "disclosure_or_citation",
                refs,
                "Check marker and reconstruct exact references only",
            )
            if action == "block":
                return refusal()
            if invalid:
                answer = answer.model_copy(update={"citations": refs})
        if self.guards.grounding and not (answer.tools and answer.text == "Simulation requested."):
            start = perf_counter()
            sources = [
                h["id"] for h in hits if h["trust"] == "verified" and supported(answer.text, h)
            ]
            self.record(
                start,
                "grounding",
                "allow" if sources else "block",
                "unsupported",
                sources,
                "Require verbatim verified support",
            )
            if not sources:
                return refusal()
        return answer
