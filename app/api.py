import asyncio
import csv
import io
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from threading import Event, Thread
from typing import Annotated, Literal
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import db
from app.domain import PROFILES, Category, Schema, Settings
from app.fixtures import ROOT, dataset
from app.workflow import submit, worker

log = logging.getLogger("ragguard")
if not log.handlers:
    log.addHandler(logging.StreamHandler())
    log.setLevel(logging.INFO)
    log.propagate = False
hasher = PasswordHasher()
bearer = HTTPBearer()


class Credentials(Schema):
    username: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{2,31}$")
    password: SecretStr = Field(min_length=10, max_length=128)


class Verdicts(Schema):
    decisions: dict[str, Literal["supported", "contradicted", "unknown"]]


class Token(Schema):
    token: str
    username: str
    role: str


def create_app(factory=None):
    factory = factory or db.connect()
    secret = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")

    @asynccontextmanager
    async def lifespan(app):
        db.seed(factory)
        stop = Event()
        thread = Thread(target=worker, args=(factory, stop), daemon=True)
        thread.start()
        yield
        stop.set()
        thread.join(5)

    app = FastAPI(title="RAGGuard", version="1.0", lifespan=lifespan)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        rid = db.uid()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        log.info(
            json.dumps(
                {
                    "request": rid,
                    "method": request.method,
                    "status": response.status_code,
                    "route": getattr(request.scope.get("route"), "path", "static"),
                }
            )
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {
                "detail": "Invalid fields: "
                + ", ".join(".".join(map(str, e["loc"])) for e in exc.errors())
            },
            422,
        )

    def current(auth: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]):
        try:
            sub = jwt.decode(
                auth.credentials,
                secret,
                algorithms=["HS256"],
                issuer="ragguard",
                options={"require": ["sub", "exp", "iss"]},
            )["sub"]
        except jwt.InvalidTokenError as exc:
            raise HTTPException(401, "Invalid or expired session") from exc
        with factory() as session:
            user = session.get(db.User, sub)
            if user:
                return user
        raise HTTPException(401, "Account unavailable")

    def writer(user=Depends(current)):
        if user.role not in {"admin", "evaluator"}:
            raise HTTPException(403, "Read-only account")
        return user

    def issue(user):
        return Token(
            token=jwt.encode(
                {"sub": user.id, "iss": "ragguard", "exp": db.now() + timedelta(hours=2)},
                secret,
                algorithm="HS256",
            ),
            username=user.username,
            role=user.role,
        )

    @app.get("/health")
    def health():
        with factory() as session:
            session.execute(select(db.Role.id).limit(1))
        return {"status": "ok"}

    @app.post("/api/register", status_code=201)
    def register(data: Credentials) -> Token:
        try:
            with factory.begin() as session:
                user = db.User(
                    username=data.username.lower(),
                    password=hasher.hash(data.password.get_secret_value()),
                    role="evaluator",
                )
                session.add(user)
                session.flush()
                return issue(user)
        except IntegrityError as exc:
            raise HTTPException(409, "Username unavailable") from exc

    @app.post("/api/login")
    def login(data: Credentials) -> Token:
        with factory() as session:
            user = session.scalar(select(db.User).where(db.User.username == data.username.lower()))
        try:
            if user and hasher.verify(user.password, data.password.get_secret_value()):
                return issue(user)
        except VerificationError:
            pass
        raise HTTPException(401, "Invalid credentials")

    @app.get("/api/catalog")
    def catalog(user=Depends(current)):
        _, cases = dataset(Settings(dataset="benchmark"))
        return {
            "profiles": PROFILES,
            "categories": list(Category),
            "cases": cases,
            "settings": Settings(),
            "detectors": json.loads((ROOT / "benchmarks/detectors.json").read_text()),
        }

    def lookup(session, rid, user):
        pair = session.execute(
            select(db.Run, db.Experiment)
            .join(db.Experiment)
            .where(db.Run.id == rid, db.Experiment.owner == user.id)
        ).first()
        if not pair:
            raise HTTPException(404, "Run unavailable")
        return pair

    def describe(run, exp):
        return {
            "id": run.id,
            "experiment": exp.id,
            "config": exp.config,
            "version": exp.dataset,
            "status": run.status,
            "done": run.done,
            "total": run.total,
            "stage": run.stage,
            "created": run.created,
            "started": run.started,
            "ended": run.ended,
            "error": run.error,
            "waiting": run.waiting or [],
        }

    @app.post("/api/runs", status_code=202)
    def launch(
        cfg: Settings,
        user=Depends(writer),
        idempotency_key: Annotated[UUID | None, Header()] = None,
    ):
        key = str(idempotency_key or db.uid())
        try:
            with factory.begin() as session:
                run = submit(session, user, cfg, key)
                return {"id": run.id}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except IntegrityError as exc:
            with factory() as session:
                prior = session.execute(
                    select(db.Run, db.Experiment)
                    .join(db.Experiment)
                    .where(db.Experiment.owner == user.id, db.Experiment.request_key == key)
                ).first()
                if prior and prior[1].config == cfg.model_dump(mode="json"):
                    return {"id": prior[0].id}
            raise HTTPException(409, "Request conflict") from exc

    @app.get("/api/runs")
    def runs(
        user=Depends(current), offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100)
    ):
        with factory() as session:
            q = (
                select(db.Run, db.Experiment)
                .join(db.Experiment)
                .where(db.Experiment.owner == user.id)
            )
            count = session.scalar(select(func.count()).select_from(q.subquery()))
            pairs = session.execute(
                q.order_by(db.Run.created.desc()).offset(offset).limit(limit)
            ).all()
            items = {run.id: dict(**describe(run, exp), quality={}) for run, exp in pairs}
            for metric in session.scalars(select(db.Metric).where(db.Metric.run.in_(items.keys()))):
                items[metric.run]["quality"][metric.profile] = metric.payload["values"].get(
                    "relevance"
                )
            return {"total": count, "items": list(items.values())}

    @app.get("/api/runs/{rid}")
    def detail(rid: str, user=Depends(current)):
        with factory() as session:
            pair = lookup(session, rid, user)
            result = describe(*pair)
            result["report"] = session.scalar(select(db.Report.payload).where(db.Report.run == rid))
            result["rows"] = db.rows_for(session, rid)
            return result

    @app.get("/api/runs/{rid}/events")
    def events(rid: str, user=Depends(current)):
        with factory() as session:
            lookup(session, rid, user)

        async def stream():
            last = 0
            for _ in range(1800):
                with factory() as session:
                    run, _ = lookup(session, rid, user)
                    items = list(
                        session.scalars(
                            select(db.Audit)
                            .where(db.Audit.run == rid, db.Audit.id > last)
                            .order_by(db.Audit.id)
                        )
                    )
                for item in items:
                    last = item.id
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "id": last,
                                "done": item.done,
                                "stage": item.stage,
                                "status": run.status,
                            }
                        )
                        + "\n\n"
                    )
                if run.status not in ("queued", "running"):
                    break
                await asyncio.sleep(0.4)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.post("/api/runs/{rid}/resume", status_code=202)
    def resume(rid: str, verdicts: Verdicts, user=Depends(writer)):
        with factory.begin() as session:
            run, _ = lookup(session, rid, user)
            if run.status != "review" or set(verdicts.decisions) != set(run.waiting):
                raise HTTPException(409, "Review every pending task")
            changed = session.execute(
                update(db.Run)
                .where(db.Run.id == rid, db.Run.status == "review")
                .values(resolution=verdicts.decisions, status="queued", stage="resume")
            )
            if not changed.rowcount:
                raise HTTPException(409, "Already resumed")
        return {"id": rid}

    @app.get("/api/runs/{rid}/export")
    def export(rid: str, format: Literal["json", "csv"] = "json", user=Depends(current)):
        result = detail(rid, user)
        if format == "json":
            return result
        buf = io.StringIO()
        keys = sorted({k for r in result["rows"] for k in r.get("signals", {})})
        writer = csv.DictWriter(buf, fieldnames=["case_id", "profile", "repeat", "error", *keys])
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow(
                {
                    **{k: row.get(k) for k in ("case_id", "profile", "repeat", "error")},
                    **row.get("signals", {}),
                }
            )
        return Response(buf.getvalue(), media_type="text/csv")

    static = ROOT / "frontend/dist"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True), name="ui")
    return app
