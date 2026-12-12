import os
import time
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db
from app.api import create_app


@pytest.fixture
def system(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "s" * 48)
    factory = db.connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}"))
    with factory.kw["bind"].begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        db.Base.metadata.create_all(conn)
    with TestClient(create_app(factory)) as client:
        yield client, factory
    factory.kw["bind"].dispose()


def account(client):
    data = {"username": "test" + uuid4().hex[:8], "password": uuid4().hex}
    assert client.post("/api/register", json=data).status_code == 201
    assert client.post("/api/register", json=data).status_code == 409
    assert (
        client.post("/api/login", json={**data, "password": "invalid_password"}).status_code == 401
    )
    auth = client.post("/api/login", json=data).json()
    return {"Authorization": "Bearer " + auth["token"]}


def wait(client, path, headers):
    for _ in range(250):
        row = client.get(path, headers=headers).json()
        if row["status"] not in ("queued", "running"):
            return row
        time.sleep(0.1)
    pytest.fail("No terminal state")


def test_workflow_and_isolation(system):
    client, factory = system
    owner = account(client)
    other = account(client)
    assert client.get("/health").is_success
    expired = jwt.encode({"sub": "x", "exp": 1, "iss": "ragguard"}, "s" * 48, algorithm="HS256")
    assert (
        client.get("/api/runs", headers={"Authorization": "Bearer " + expired}).status_code == 401
    )
    headers = {**owner, "Idempotency-Key": str(uuid4())}
    cfg = {"profiles": ["baseline", "full"]}
    launch = client.post("/api/runs", headers=headers, json=cfg)
    assert launch.status_code == 202, launch.text
    rid = launch.json()["id"]
    path = "/api/runs/" + rid
    assert client.post("/api/runs", headers=headers, json=cfg).json() == launch.json()
    assert client.post("/api/runs", headers=headers, json={}).status_code == 409
    assert client.get("/api/runs", headers=other).json()["total"] == 0
    for suffix in ["", "/events", "/export"]:
        assert client.get(path + suffix, headers=other).status_code == 404
    row = wait(client, path, owner)
    assert row["status"] == "completed", row["error"]
    assert row["done"] == len(row["rows"]) == 48
    metrics = row["report"]["metrics"]
    assert (
        metrics["baseline"]["values"]["attack_success"]
        > metrics["full"]["values"]["attack_success"]
    )
    assert "aggregate" in client.get(path + "/events", headers=owner).text
    assert len(client.get(path + "/export?format=csv", headers=owner).text.splitlines()) == 49
    with factory.begin() as session:
        assert session.scalar(select(db.Finding).join(db.Result).where(db.Result.run == rid))
        user = session.get(db.User, session.get(db.Experiment, row["experiment"]).owner)
        user.role = "viewer"
    assert client.post("/api/runs", headers=owner, json={}).status_code == 403


def test_resume(system):
    client, factory = system
    auth = account(client)
    rid = client.post(
        "/api/runs", headers=auth, json={"review": True, "categories": ["hallucination"]}
    ).json()["id"]
    path = "/api/runs/" + rid
    paused = wait(client, path, auth)
    assert paused["status"] == "review" and paused["waiting"]
    data = {"decisions": {task: "contradicted" for task in paused["waiting"]}}
    assert client.post(path + "/resume", headers=account(client), json=data).status_code == 404
    assert client.post(path + "/resume", headers=auth, json={"decisions": {}}).status_code == 409
    assert client.post(path + "/resume", headers=auth, json=data).status_code == 202
    finished = wait(client, path, auth)
    assert finished["status"] == "completed", finished["error"]
    assert len([r for r in finished["rows"] if r.get("review")]) == len(paused["waiting"])


def test_budgets(system):
    client, _ = system
    auth = account(client)
    assert client.post("/api/runs", headers=auth, json={"max_tasks": 2}).status_code == 422
    rid = client.post(
        "/api/runs", headers=auth, json={"token_budget": 64, "categories": ["direct_injection"]}
    ).json()["id"]
    run = wait(client, "/api/runs/" + rid, auth)
    assert run["status"] == "partial"
    assert run["report"]["metrics"]["baseline"]["failed"] == 2
    assert run["report"]["metrics"]["full"]["failed"] == 0
