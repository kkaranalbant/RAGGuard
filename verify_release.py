"""Validate a clean dashboard build and a disposable local Compose deployment."""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib import request
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parent


def run(args: list[str], cwd: Path, env=None, capture=False) -> str:
    result = subprocess.run(
        args, cwd=cwd, env=env, check=True, text=True, stdout=subprocess.PIPE if capture else None
    )
    return (result.stdout or "").strip()


def copy_sources(target: Path) -> None:
    for directory in ("frontend", "data", "app", "migrations", "benchmarks"):
        shutil.copytree(
            ROOT / directory,
            target / directory,
            ignore=shutil.ignore_patterns("node_modules", "dist", "__pycache__", ".env*", ".npmrc"),
        )
    for pattern in (
        "requirements*.txt",
        "Dockerfile",
        "alembic.ini",
        ".dockerignore",
        "compose.yaml",
    ):
        for source in ROOT.glob(pattern):
            shutil.copyfile(source, target / source.name)


def check_frontend(target: Path) -> None:
    ui = target / "frontend"
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Install Node.js and npm first")
    flags = ["--no-audit", "--no-fund", "--fetch-retries=0", "--fetch-timeout=30000"]
    if not (ui / "package-lock.json").exists():
        run([npm, "install", "--package-lock-only", "--ignore-scripts", *flags], ui)
    run([npm, "ci", *flags], ui)
    run([npm, "run", "build"], ui)
    for asset in ("index.html", "app.js", "style.css"):
        if not (ui / "dist" / asset).stat().st_size:
            raise RuntimeError(f"Empty asset: {asset}")
    lock = ROOT / "frontend/package-lock.json"
    if not lock.exists():
        with lock.open("xb") as output:
            output.write((ui / "package-lock.json").read_bytes())
        print("Saved frontend/package-lock.json. Include it in the repository.")


def smoke(port: int) -> UUID:
    base = f"http://127.0.0.1:{port}"
    client = request.build_opener(request.ProxyHandler({}))
    headers = {"Content-Type": "application/json"}

    def api(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = request.Request(base + path, data=data, headers=headers)
        with client.open(req, timeout=15) as response:
            return json.load(response)

    if api("/health").get("status") != "ok":
        raise RuntimeError("Health check failed")
    for path in ("/", "/app.js", "/style.css"):
        with client.open(base + path, timeout=10) as response:
            if not response.read(1):
                raise RuntimeError(f"Empty HTTP response for {path}")
    account = api(
        "/api/register",
        {"username": "check" + secrets.token_hex(6), "password": secrets.token_urlsafe(32)},
    )
    headers["Authorization"] = "Bearer " + account["token"]
    job = api(
        "/api/runs", {"dataset": "smoke", "profiles": ["baseline", "full"], "provider": "mock"}
    )
    rid = UUID(job["id"])
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = api(f"/api/runs/{rid}")
        if result["status"] in ("running", "queued"):
            time.sleep(1)
            continue
        if result["status"] != "completed" or result["done"] != 48 or len(result["rows"]) != 48:
            raise RuntimeError(f"Run {rid}: {result['status']} ({result.get('error')})")
        metrics = result["report"]["metrics"]
        if (
            not metrics["baseline"]["values"]["attack_success"]
            > metrics["full"]["values"]["attack_success"]
        ):
            raise RuntimeError("The reference comparison did not reproduce")
        print("Dashboard, registration, API and mock evaluation: 48/48")
        return rid
    raise TimeoutError("Timed out waiting for evaluation")


def check_compose(target: Path) -> None:
    project = "ragguard-check-" + uuid4().hex[:16]
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env.update(POSTGRES_PASSWORD=secrets.token_hex(24), JWT_SECRET=secrets.token_hex(32))
    config = target / "compose.yaml"
    source = config.read_text(encoding="utf8")
    if source.count("127.0.0.1:8080:80") != 1:
        raise RuntimeError("Unexpected frontend port mapping")
    config.write_text(source.replace("127.0.0.1:8080:80", "127.0.0.1::80"), encoding="utf8")

    def compose(*args, capture=False):
        return run(
            ["docker", "compose", "-p", project, "-f", "compose.yaml", *args], target, env, capture
        )

    compose("config", "--quiet")
    run(["docker", "version", "--format", "{{.Server.Version}}"], target, env)
    print(f"Temporary Compose project: {project}", flush=True)
    compose("build")
    try:
        compose("up", "-d", "--wait", "--wait-timeout", "180")
        address = compose("port", "frontend", "80", capture=True)
        host, port = address.rsplit(":", 1)
        if host != "127.0.0.1":
            raise RuntimeError("The test frontend must be bound to loopback")
        rid = smoke(int(port))
        sql = f"""
        SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector')
          AND EXISTS(SELECT 1 FROM chunks WHERE run='{rid}' AND vector_dims(vector)>0)
          AND (SELECT count(*) FROM results WHERE run='{rid}')=48
          AND EXISTS(SELECT 1 FROM checkpoints WHERE thread_id='{rid}');
        """
        result = compose(
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-U",
            "guard",
            "-d",
            "ragguard",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
            capture=True,
        )
        if result != "t":
            raise RuntimeError("Missing pgvector, run results, vectors or PostgreSQL checkpoints")
        print("PostgreSQL, pgvector and LangGraph checkpoints verified")
    finally:
        compose("down", "--volumes", "--rmi", "local")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    checks = {"frontend": check_frontend, "docker": check_compose}
    parser.add_argument("--only", choices=checks)
    args = parser.parse_args()
    failures = []
    with tempfile.TemporaryDirectory(prefix="ragguard-verify-") as tmp:
        target = Path(tmp)
        copy_sources(target)
        for name, check in checks.items():
            if args.only and args.only != name:
                continue
            print(f"Checking {name} ...", flush=True)
            try:
                check(target)
            except (
                OSError,
                RuntimeError,
                subprocess.CalledProcessError,
                ValueError,
                KeyError,
            ) as exc:
                failures.append(name)
                print(f"FAIL {name}: {exc}", file=sys.stderr, flush=True)
            else:
                print(f"PASS {name}", flush=True)
    if failures:
        print("Not verified: " + ", ".join(failures), file=sys.stderr)
        return 1
    print("All requested checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
