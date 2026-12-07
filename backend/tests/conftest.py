import os, tempfile, uuid
_dir = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_dir}/test.db")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret"
import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def _register(client, org="Org"):
    r = client.post("/api/auth/register", json={"org_name": org, "email": f"{uuid.uuid4().hex[:8]}@t.io", "password": "password123"})
    assert r.status_code == 200, r.text
    d = r.json()
    return {"Authorization": f"Bearer {d['token']}"}, d["user"]


@pytest.fixture()
def admin(client):
    return _register(client)[0]


@pytest.fixture()
def demo_headers(client):
    r = client.post("/api/demo/session")
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def post(client, h, text, **kw):
    body = {"text": text, "author": "Tester", "author_role": "analyst", **kw}
    r = client.post("/api/memories", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()
