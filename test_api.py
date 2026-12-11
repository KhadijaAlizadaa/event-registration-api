import os
import tempfile
from concurrent.futures import ThreadPoolExecutor

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def make_event(capacity=2):
    r = client.post("/events", json={"name": "Konfrans", "date": "2026-12-31T18:00:00", "capacity": capacity})
    assert r.status_code == 201
    return r.json()["id"]


def test_create_and_get():
    eid = make_event(5)
    r = client.get(f"/events/{eid}")
    assert r.status_code == 200
    body = r.json()
    assert body["registered_count"] == 0 and body["remaining_spots"] == 5


def test_validation():
    assert client.post("/events", json={"name": "X", "date": "bad", "capacity": 5}).status_code == 422
    assert client.post("/events", json={"name": "X", "date": "2026-12-31", "capacity": 0}).status_code == 422
    assert client.post("/events", json={"name": "X"}).status_code == 422


def test_register_ok_and_counts():
    eid = make_event(2)
    r = client.post(f"/events/{eid}/registrations", json={"name": "Ali", "email": "ali@example.com"})
    assert r.status_code == 201
    body = client.get(f"/events/{eid}").json()
    assert body["registered_count"] == 1 and body["remaining_spots"] == 1


def test_duplicate_email():
    eid = make_event(5)
    p = {"name": "Ali", "email": "ali@example.com"}
    assert client.post(f"/events/{eid}/registrations", json=p).status_code == 201
    r = client.post(f"/events/{eid}/registrations", json={"name": "Ali", "email": "ALI@example.com"})
    assert r.status_code == 409


def test_full_event():
    eid = make_event(1)
    assert client.post(f"/events/{eid}/registrations", json={"name": "A", "email": "a@x.com"}).status_code == 201
    assert client.post(f"/events/{eid}/registrations", json={"name": "B", "email": "b@x.com"}).status_code == 409


def test_not_found():
    assert client.get("/events/99999").status_code == 404
    assert client.post("/events/99999/registrations", json={"name": "A", "email": "a@x.com"}).status_code == 404


def test_bad_email():
    eid = make_event(1)
    assert client.post(f"/events/{eid}/registrations", json={"name": "A", "email": "yanlis"}).status_code == 422


def test_concurrent_last_spot():
    eid = make_event(3)

    def reg(i):
        return client.post(f"/events/{eid}/registrations", json={"name": f"U{i}", "email": f"u{i}@x.com"}).status_code

    with ThreadPoolExecutor(max_workers=20) as ex:
        codes = list(ex.map(reg, range(20)))
    assert codes.count(201) == 3
    assert codes.count(409) == 17
    assert client.get(f"/events/{eid}").json()["registered_count"] == 3
