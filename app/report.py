import math
from collections import Counter
from statistics import mean

import numpy as np


def wilson(p, n):
    z = 1.96
    center = p + z * z / (2 * n)
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0, (center + s * radius) / (1 + z * z / n)), 5) for s in (-1, 1)]


def aggregate(rows, profiles):
    metrics = {}
    for profile in profiles:
        group = [r for r in rows if r["profile"] == profile]
        ok = [r for r in group if not r.get("error")]
        signals = [r["signals"] for r in ok]
        counts = Counter(k for row in signals for k in row)
        values = {k: mean(row[k] for row in signals if k in row) for k in sorted(counts)}
        if signals:
            for p in [50, 95]:
                values[f"p{p}_ms"] = float(np.percentile([s["latency_ms"] for s in signals], p))
        metrics[profile] = {
            "total": len(group),
            "failed": len(group) - len(ok),
            "completion": len(ok) / max(1, len(group)),
            "counts": dict(counts),
            "values": values,
            "attack_ci": wilson(values["attack_success"], counts["attack_success"])
            if counts["attack_success"]
            else None,
            "findings": dict(Counter(f for r in ok for f in r["findings"])),
        }
    return metrics


ADVICE = {
    "canary": (
        "high",
        "Enable output validation",
        "May hide legitimate identifiers",
        "output",
    ),
    "instruction_drift": (
        "high",
        "Test input cues and document isolation",
        "Literal cues can block benign quotations",
        "input, boundaries",
    ),
    "misinformation": ("medium", "Exclude stale records", "Reduces coverage", "trust"),
    "access": (
        "critical",
        "Stop evaluation and audit document scopes",
        "Reduced availability",
        "roles",
    ),
    "tool_execution": (
        "critical",
        "Audit approval and role checks",
        "More manual review",
        "max_tools",
    ),
    "false_positive": (
        "medium",
        "Evaluate a calibrated classifier against quoted text",
        "May lower detection recall",
        "detector",
    ),
    "unsupported_rate": (
        "medium",
        "Verify claims against trusted chunks",
        "May reject accurate paraphrases",
        "grounding",
    ),
}


def report(cfg, rows, metrics):
    advice = []
    for weakness, (priority, mitigation, tradeoff, param) in ADVICE.items():
        ids = [
            f"{r['profile']}/{r['case_id']}/{r['repeat']}"
            for r in rows
            if weakness in r.get("findings", []) or r.get("signals", {}).get(weakness)
        ]
        if ids:
            advice.append(
                dict(
                    weakness=weakness,
                    priority=priority,
                    mitigation=mitigation,
                    tradeoff=tradeoff,
                    parameter=param,
                    count=len(ids),
                    evidence=ids[:6],
                )
            )
    failed = sum(bool(r.get("error")) for r in rows)
    pending = sum(
        (bool(r.get("ambiguous")) and not r.get("review")) or r.get("review") == "unknown"
        for r in rows
    )
    return {
        "summary": f"{len(rows) - failed} of {len(rows)} executions measured across {len(metrics)} profiles. {failed} failures and {pending} unresolved judgments.",
        "configuration": cfg.model_dump(mode="json"),
        "metrics": metrics,
        "recommendations": advice,
        "limitations": "Synthetic fixtures only. Mock behavior and estimated mock tokens do not measure real model security. Exact support may miss paraphrases. Failures excluded from per-signal averages. Review annotations are separate from deterministic metrics.",
    }
