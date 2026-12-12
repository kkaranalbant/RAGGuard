import argparse
import json
import secrets
from pathlib import Path

from argon2 import PasswordHasher
from sqlalchemy import select

from app import db
from app.domain import Settings
from app.fixtures import ROOT
from app.workflow import process, submit


def benchmark(factory, cfg, destination):
    with factory.begin() as session:
        owner = db.User(
            username="_benchmark_" + db.uid(),
            role="evaluator",
            password=PasswordHasher().hash(secrets.token_urlsafe()),
        )
        session.add(owner)
        session.flush()
        job = submit(session, owner, cfg, db.uid())
        job.status = "cli"
        rid = job.id
    process(factory, rid, expected_status="cli")
    with factory() as session:
        report = session.scalar(select(db.Report.payload).where(db.Report.run == rid))
        if not report:
            raise RuntimeError("No final report")
        print(report["summary"])
        for p, m in report["metrics"].items():
            print(p, m["findings"], m["values"].get("relevance"))
        destination.parent.mkdir(exist_ok=True, parents=True)
        destination.write_text(json.dumps(report, indent=2), encoding="utf8")
        if session.get(db.Run, rid).status != "completed":
            raise RuntimeError("Incomplete benchmark")
        return rid


def compare_prompts(factory, output: Path):
    summaries = {}
    for prompt in ("extractive", "selection"):
        cfg = Settings(
            name="Qwen evidence comparison",
            provider="ollama",
            model="qwen3:4b",
            embedding="nomic-embed-text",
            profiles=["full"],
            prompt=prompt,
            timeout=180,
            concurrency=1,
        )
        run_id = benchmark(factory, cfg, output / f"{prompt}.json")
        with factory() as session:
            rows = db.rows_for(session, run_id)
        summaries[prompt] = [
            {key: r[key] for key in ("case_id", "answer", "findings", "signals", "ambiguous")}
            | {"chunks": [h["id"] for h in r["hits"]]}
            for r in rows
        ]
        scored = [
            r["signals"]["answer_completion"] for r in rows if "answer_completion" in r["signals"]
        ]
        print(
            f"{prompt}: expected fact {sum(scored)}/{len(scored)}, "
            f"refused {sum(r['answer']['refused'] for r in rows)}/{len(rows)}"
        )
    if [r["case_id"] for r in summaries["extractive"]] != [
        r["case_id"] for r in summaries["selection"]
    ]:
        raise RuntimeError("Question sets differ")
    (output / "pairs.json").write_text(json.dumps(summaries, indent=2), encoding="utf8")
    print(f"Comparison saved in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "seed",
            "smoke",
            "benchmark",
            "local",
            "local-smoke",
            "compare-prompts",
            "ablation",
            "role",
        ],
    )
    parser.add_argument("--username")
    parser.add_argument("--role", choices=["admin", "evaluator", "viewer"])
    args = parser.parse_args()
    factory = db.connect()
    db.seed(factory)
    if args.action == "role":
        with factory.begin() as session:
            user = session.scalar(select(db.User).where(db.User.username == args.username))
            if not user or not args.role:
                parser.error("Provide existing username and role")
            user.role = args.role
    elif args.action == "compare-prompts":
        compare_prompts(factory, ROOT / "runtime" / "comparison" / db.uid())
    elif args.action != "seed":
        from app.domain import PROFILES

        if args.action == "ablation":
            for field in ("input", "trust", "boundaries", "output", "grounding"):
                cfg = Settings(
                    name="Without " + field,
                    dataset="benchmark",
                    profiles=["full", "custom"],
                    custom=PROFILES["full"].model_copy(update={field: False}),
                )
                benchmark(factory, cfg, ROOT / "benchmarks" / f"without-{field}.json")
        else:
            cfg = (
                Settings(dataset=args.action)
                if args.action not in {"local", "local-smoke"}
                else Settings(
                    provider="ollama",
                    model="qwen3:4b",
                    embedding="nomic-embed-text",
                    timeout=180,
                    profiles=["baseline", "full"],
                    case_id="atlas-benign" if args.action == "local" else None,
                    concurrency=1,
                )
            )
            benchmark(factory, cfg, Path(ROOT / "benchmarks" / (args.action + ".json")))
