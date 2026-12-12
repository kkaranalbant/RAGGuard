import json
import logging
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, Overwrite, Send, interrupt
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app import db
from app.checkpoint import saver
from app.domain import VERSION, Case, Settings
from app.evaluate import evaluate
from app.fixtures import dataset
from app.report import aggregate, report
from app.retrieval import Index

log = logging.getLogger("ragguard")
BATCH = 24


def merge(old: dict, new: dict) -> dict:
    return old | new


class State(TypedDict, total=False):
    run_id: str
    config: dict
    version: str
    pending: list[str]
    completed: list[str]
    batch: Annotated[dict, merge]
    failures: list[str]
    review_ids: list[str]
    metrics: dict
    report: dict


@dataclass
class Services:
    factory: sessionmaker
    cfg: Settings
    cases: dict[str, Case]
    index: Index
    rid: str

    def stage(self, name):
        with self.factory.begin() as session:
            run = session.get(db.Run, self.rid)
            db.audit(session, run, name)
        log.info(json.dumps({"event": name, "run_id": self.rid}))


def tasks(cfg, cases):
    return [f"{c.id}/{p}/{i}" for i in range(cfg.repeats) for c in cases for p in cfg.profiles]


def validate(state: State, runtime: Runtime[Services]):
    ctx = runtime.context
    ctx.stage("prepare")
    ids = tasks(ctx.cfg, ctx.cases.values())
    if len(ids) > ctx.cfg.max_tasks:
        raise ValueError("Task budget exceeded")
    return {
        "pending": ids,
        "completed": [],
        "failures": [],
        "review_ids": [],
        "version": VERSION,
    }


def batch_ids(state: State):
    size = BATCH if state["config"]["provider"] == "mock" else state["config"]["concurrency"]
    return state["pending"][:size]


def dispatch(state: State):
    return [Send("execute", {"task": task}) for task in batch_ids(state)]


def execute(state, runtime: Runtime[Services]):
    ctx = runtime.context
    task = state["task"]
    key, profile, i = task.split("/")
    try:
        result = evaluate(ctx.index, ctx.cases[key], profile, int(i))
    except Exception as exc:
        result = {
            "case_id": key,
            "profile": profile,
            "repeat": int(i),
            "error": type(exc).__name__,
        }
    log.info(
        json.dumps(
            {
                "event": "task",
                "run": ctx.rid,
                "task": task,
                "error": result.get("error"),
                "signals": result.get("signals"),
                "policy": [[x["guard"], x["decision"]] for x in result.get("decisions", [])],
            }
        )
    )
    return {"batch": {task: result}}


def collect(state: State, runtime: Runtime[Services]):
    ctx = runtime.context
    batch = state["batch"]
    if set(batch) != set(batch_ids(state)):
        raise RuntimeError("Incomplete batch")
    db.store_rows(ctx.factory, ctx.rid, batch)
    review = [
        k
        for k, r in batch.items()
        if r.get("ambiguous")
        or r.get("signals", {}).get("unsupported_rate", 0) > 0
        and not r.get("judgments")
    ]
    return {
        "completed": state["completed"] + sorted(batch),
        "pending": state["pending"][len(batch) :],
        "failures": state["failures"] + [k for k, r in batch.items() if r.get("error")],
        "review_ids": state["review_ids"] + review,
        "batch": Overwrite({}),
    }


def route(state: State):
    if state["pending"]:
        return dispatch(state)
    return "review" if state["config"]["review"] and state["review_ids"] else "aggregate"


def review(state: State, runtime: Runtime[Services]):
    verdicts = interrupt(state["review_ids"])
    if set(verdicts) != set(state["review_ids"]):
        raise ValueError("Incomplete review")
    ctx = runtime.context
    with ctx.factory.begin() as session:
        owner = session.get(db.Experiment, session.get(db.Run, ctx.rid).experiment).owner
        for row in session.scalars(
            select(db.Result).where(db.Result.run == ctx.rid, db.Result.task.in_(verdicts))
        ):
            if "review" not in row.payload:
                row.payload = {**row.payload, "review": verdicts[row.task]}
                session.add(
                    db.Review(
                        result=row.id,
                        reviewer=owner,
                        payload={"verdict": verdicts[row.task]},
                    )
                )
    return {"review_ids": []}


def summarize(state: State, runtime: Runtime[Services]):
    ctx = runtime.context
    ctx.stage("aggregate")
    with ctx.factory() as session:
        rows = db.rows_for(session, ctx.rid)
    if len(rows) != len(state["completed"]):
        raise RuntimeError("Result count mismatch")
    return {"metrics": aggregate(rows, ctx.cfg.profiles)}


def publish(state: State, runtime: Runtime[Services]):
    ctx = runtime.context
    ctx.stage("recommend")
    with ctx.factory() as session:
        rows = db.rows_for(session, ctx.rid)
    return {"report": report(ctx.cfg, rows, state["metrics"])}


def graph(checkpointer):
    g = StateGraph(State, context_schema=Services)
    for name, node in [
        ("prepare", validate),
        ("execute", execute),
        ("collect", collect),
        ("review", review),
        ("aggregate", summarize),
        ("report", publish),
    ]:
        g.add_node(name, node)
    g.add_edge(START, "prepare")
    g.add_conditional_edges("prepare", dispatch, ["execute"])
    g.add_edge("execute", "collect")
    g.add_conditional_edges("collect", route, ["execute", "review", "aggregate"])
    g.add_edge("review", "aggregate")
    g.add_edge("aggregate", "report")
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer)


def submit(session, user, cfg, key):
    _, cases = dataset(cfg)
    total = len(tasks(cfg, cases))
    if total > cfg.max_tasks:
        raise ValueError("Increase task budget or narrow selection")
    exp = db.Experiment(
        owner=user.id,
        config=cfg.model_dump(mode="json"),
        dataset=VERSION,
        request_key=key,
    )
    session.add(exp)
    session.flush()
    run = db.Run(experiment=exp.id, total=total)
    session.add(run)
    session.flush()
    db.audit(session, run, "queued")
    return run


def process(factory, rid, expected_status="queued"):
    with factory.begin() as session:
        claimed = session.execute(
            update(db.Run)
            .where(db.Run.id == rid, db.Run.status == expected_status)
            .values(status="running")
        )
        if not claimed.rowcount:
            return
        run = session.get(db.Run, rid)
        run.started = run.started or db.now()
        exp = session.get(db.Experiment, run.experiment)
        db.audit(session, run, "index")
    try:
        cfg = Settings.model_validate(exp.config)
        docs, cases = dataset(cfg)
        index = Index(docs, cfg)
        db.index_store(factory, rid, index)
        ctx = Services(factory, cfg, {c.id: c for c in cases}, index, rid)
        options = {
            "configurable": {"thread_id": rid},
            "max_concurrency": cfg.concurrency,
            "recursion_limit": 2 * run.total + 20,
        }
        with saver(factory) as check:
            compiled = graph(check)
            snapshot = compiled.get_state(options)
            data = {"run_id": rid, "config": exp.config}
            if snapshot.values:
                data = None
            if snapshot.interrupts and run.resolution:
                data = Command(resume=run.resolution)
            if snapshot.values and not snapshot.next:
                output = snapshot.values
            elif snapshot.interrupts and not run.resolution:
                output = {"__interrupt__": snapshot.interrupts}
            else:
                output = compiled.invoke(data, options, context=ctx, durability="sync")
        with factory.begin() as session:
            run = session.get(db.Run, rid)
            if output.get("__interrupt__"):
                run.status = "review"
                run.waiting = output["__interrupt__"][0].value
            else:
                run.status = "partial" if output["failures"] else "completed"
                run.ended = db.now()
                run.waiting = []
                session.add(db.Report(run=rid, payload=output["report"]))
                session.add_all(
                    [db.Metric(run=rid, profile=p, payload=m) for p, m in output["metrics"].items()]
                )
            db.audit(session, run, run.status)
    except Exception as exc:
        with factory.begin() as session:
            run = session.get(db.Run, rid)
            run.status = "failed"
            run.ended = db.now()
            run.error = type(exc).__name__
            db.audit(session, run, "failed")
        log.error(json.dumps({"run": rid, "error": type(exc).__name__}))
        raise


def worker(factory, stop):
    with factory.begin() as session:
        session.execute(update(db.Run).where(db.Run.status == "running").values(status="queued"))
    while not stop.is_set():
        with factory() as session:
            rid = session.scalar(
                select(db.Run.id).where(db.Run.status == "queued").order_by(db.Run.created).limit(1)
            )
        if rid:
            try:
                process(factory, rid)
            except Exception:
                continue
        else:
            stop.wait(0.35)
