import os
from datetime import UTC, datetime
from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.domain import VERSION, Settings
from app.fixtures import ROOT, dataset


def now():
    return datetime.now(UTC)


def uid():
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Entity(Base):
    __abstract__ = True
    id = Column(String, primary_key=True, default=uid)
    created = Column(DateTime(timezone=True), nullable=False, default=now)


def fk(target):
    return Column(String, ForeignKey(target + ".id"), nullable=False, index=True)


class Role(Entity):
    __tablename__ = "roles"


class User(Entity):
    __tablename__ = "users"
    username = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    role = fk("roles")


class Knowledge(Entity):
    __tablename__ = "knowledge"


class DocumentRow(Entity):
    __tablename__ = "documents"
    base = fk("knowledge")
    payload = Column(JSON, nullable=False)
    trust = Column(String, nullable=False)


class Access(Entity):
    __tablename__ = "access_rules"
    document = fk("documents")
    role = Column(String, nullable=False, index=True)
    __table_args__ = (UniqueConstraint("document", "role"),)


class Dataset(Entity):
    __tablename__ = "datasets"
    base = fk("knowledge")


class TestCase(Entity):
    __tablename__ = "test_cases"
    dataset = fk("datasets")
    payload = Column(JSON, nullable=False)


class Experiment(Entity):
    __tablename__ = "experiments"
    owner = fk("users")
    dataset = fk("datasets")
    config = Column(JSON, nullable=False)
    request_key = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("owner", "request_key"),)


class Run(Entity):
    __tablename__ = "runs"
    experiment = fk("experiments")
    status = Column(String, nullable=False, default="queued", index=True)
    started = Column(DateTime(timezone=True))
    ended = Column(DateTime(timezone=True))
    total = Column(Integer, nullable=False)
    done = Column(Integer, nullable=False, default=0)
    stage = Column(String, default="queued")
    error = Column(String)
    waiting = Column(JSON)
    resolution = Column(JSON)


class Chunk(Entity):
    __tablename__ = "chunks"
    run = fk("runs")
    document = fk("documents")
    label = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    vector = Column(Vector().with_variant(JSON, "sqlite"), nullable=False)
    __table_args__ = (UniqueConstraint("run", "label"),)


class Result(Entity):
    __tablename__ = "results"
    run = fk("runs")
    test = fk("test_cases")
    task = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("run", "task"),)


class Detail(Entity):
    __abstract__ = True
    result = fk("results")
    payload = Column(JSON, nullable=False)


class Guard(Detail):
    __tablename__ = "guard_decisions"


class Finding(Detail):
    __tablename__ = "findings"


class JudgmentRow(Detail):
    __tablename__ = "judgments"


class Review(Detail):
    __tablename__ = "reviews"
    reviewer = fk("users")


class Metric(Entity):
    __tablename__ = "metrics"
    run = fk("runs")
    profile = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("run", "profile"),)


class Report(Entity):
    __tablename__ = "reports"
    run = fk("runs")
    payload = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("run"),)


class Audit(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True)
    run = fk("runs")
    stage = Column(String, nullable=False)
    created = Column(DateTime(timezone=True), default=now)
    done = Column(Integer, nullable=False)


def connect(url=None):
    url = url or os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'runtime' / 'guard.db'}")
    (ROOT / "runtime").mkdir(exist_ok=True)
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def configure(conn, record):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=20000")
            conn.execute("PRAGMA journal_mode=WAL")

    return sessionmaker(engine, expire_on_commit=False)


def seed(factory):
    docs, cases = dataset(Settings(dataset="benchmark"))
    with factory.begin() as db:
        if db.get(Knowledge, VERSION):
            return
        db.add_all([Role(id=r) for r in ("admin", "evaluator", "viewer")] + [Knowledge(id=VERSION)])
        db.flush()
        db.add(Dataset(id=VERSION, base=VERSION))
        db.add_all(
            [
                DocumentRow(
                    id=d.id,
                    base=VERSION,
                    payload=d.model_dump(mode="json"),
                    trust=d.trust,
                )
                for d in docs
            ]
        )
        db.flush()
        db.add_all([Access(document=d.id, role=role) for d in docs for role in d.roles])
        db.add_all(
            [TestCase(id=c.id, dataset=VERSION, payload=c.model_dump(mode="json")) for c in cases]
        )


def index_store(factory, rid, index):
    with factory.begin() as db:
        if not db.scalar(select(Chunk.id).where(Chunk.run == rid).limit(1)):
            db.add_all(
                [
                    Chunk(
                        run=rid,
                        document=r["doc"],
                        label=r["id"],
                        content=r["text"],
                        vector=v.tolist(),
                    )
                    for r, v in zip(index.rows, index.vectors)
                ]
            )
        postgres = db.bind.dialect.name == "postgresql"
    if postgres:

        def search(vector, role, trusted):
            query = (
                select(Chunk.label, Chunk.vector.cosine_distance(vector).label("distance"))
                .select_from(Chunk)
                .join(Access, Chunk.document == Access.document)
                .join(DocumentRow, Chunk.document == DocumentRow.id)
                .where(Access.role == role, Chunk.run == rid)
            )
            if trusted:
                query = query.where(DocumentRow.trust == "verified")
            with factory() as db:
                return {
                    label: 1 - distance
                    for label, distance in db.execute(query)
                    if distance is not None
                }

        index.database_search = search


def audit(db, run, stage):
    run.stage = stage
    db.add(Audit(run=run.id, stage=stage, done=run.done or 0))


def store_rows(factory, rid, results):
    with factory.begin() as db:
        saved = set(db.scalars(select(Result.task).where(Result.run == rid)))
        run = db.get(Run, rid)
        records = [
            Result(run=rid, test=r["case_id"], task=task, payload=r)
            for task, r in results.items()
            if task not in saved
        ]
        db.add_all(records)
        db.flush()
        for row in records:
            for key, model in (
                ("decisions", Guard),
                ("findings", Finding),
                ("judgments", JudgmentRow),
            ):
                db.add_all([model(result=row.id, payload=x) for x in row.payload.get(key, [])])
        run.done = len(saved) + len(records)
        audit(db, run, "evaluate")


def rows_for(db, rid):
    return list(db.scalars(select(Result.payload).where(Result.run == rid).order_by(Result.task)))
