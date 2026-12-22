"""Test setup: every test run uses a throwaway DATA_DIR so your real data is never touched."""
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="flipr-test-")

import pytest                               # noqa: E402  (must come after DATA_DIR is set)
from fastapi.testclient import TestClient   # noqa: E402

import main                                 # noqa: E402


@pytest.fixture(scope="session")
def client():
    return TestClient(main.app)


@pytest.fixture(scope="session")
def meta(client):
    return client.get("/api/meta").json()


@pytest.fixture()
def laptop(meta):
    return next(c for c in meta["categories"] if c["name"] == "Laptop")


@pytest.fixture()
def ram(meta):
    return next(c for c in meta["categories"] if c["name"] == "RAM")


@pytest.fixture()
def make_item(client, laptop, ram):
    """Create an item; keyword args override the defaults. A quantity makes it RAM: a laptop is always one entry per piece."""
    def make(**kw):
        cat = laptop if kw.get("quantity", 1) == 1 else ram
        body = {"title": "Test item", "category_id": cat["id"], "cost": 100, "asking_price": 200, "quantity": 1, **kw}
        r = client.post("/api/items", json=body)
        assert r.status_code == 200, r.text
        return r.json()
    return make
