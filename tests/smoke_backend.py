"""Import actual backend and exercise unauthenticated requests without a running service.

Install hpc-backend/requirements.txt first. Temporary synthetic enrollment is generated in
a private directory; no configured account or real service is read. No lifespan/startup,
database connections, SSH, Ansible, Prometheus, or model request is invoked.
"""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "hpc-backend"
SCRIPT = """
import asyncio
import httpx
from app.main import app
paths = app.openapi()["paths"]
assert "/health" in paths
assert "/api/v1/approvals/{approval_id}/approve" in paths
print(f"OpenAPI import: {len(paths)} paths")

async def check():
    transport = httpx.ASGITransport(app=app, client=("192.0.2.99", 54321))
    async with httpx.AsyncClient(transport=transport, base_url="http://192.0.2.10:8000") as client:
        # An untrusted origin is rejected before any live authentication or data operation.
        r = await client.get("/api/v1/nodes")
        assert r.status_code == 403, r.status_code
        r = await client.post("/api/v1/approvals/1/approve", json={})
        assert r.status_code == 403, r.status_code
        r = await client.post("/api/v1/ai/run-cycle")
        assert r.status_code == 403, r.status_code
    print("Three unauthorized read/decision/scan requests rejected")

asyncio.run(check())
"""

def main():
    with tempfile.TemporaryDirectory(prefix="hybridhpc-smoke-") as d:
        home = Path(d)
        env = dict(os.environ, HOME=d, DATABASE_URL="postgresql+psycopg2://lab:offline@127.0.0.1:1/lab",
                   PROMETHEUS_URL="http://127.0.0.1:1", LOKI_URL="http://127.0.0.1:1", GEMINI_API_KEY="")
        command = [sys.executable, "-c", "from app.main import app"]
        failed = subprocess.run(command, env=env, cwd=BACKEND, capture_output=True, text=True)
        assert failed.returncode != 0 and "hpc-login.json" in failed.stderr, (
            "Expected missing enrollment to prevent app import")
        print("Missing enrollment: fail closed")
        config = home / ".config"
        config.mkdir(mode=0o700)
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", secrets.token_bytes(32), salt, 600000)
        enrollment = config / "hpc-login.json"
        fd = os.open(enrollment, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(dict(id=1, username="offline-test", salt=salt.hex(), digest=digest.hex()), f)
        subprocess.run([sys.executable, "-c", SCRIPT], env=env, cwd=BACKEND, check=True)

if __name__ == "__main__":
    main()
