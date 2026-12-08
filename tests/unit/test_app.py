import json
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src", "events"))
os.environ.setdefault("TABLE_NAME", "test-table")
os.environ.setdefault("ADMIN_SECRET_ARN", "arn:test")

import app  # noqa: E402


class FakeTable:
    """In-memory table. scan() pages like DynamoDB: page_size items per call plus LastEvaluatedKey."""

    def __init__(self, page_size=1000):
        self.items = {}
        self.page_size = page_size
        self.scan_calls = 0

    def scan(self, ExclusiveStartKey=None, Limit=None):
        self.scan_calls += 1
        values = list(self.items.values())
        start = 0
        if ExclusiveStartKey:
            start = [i["id"] for i in values].index(ExclusiveStartKey["id"]) + 1
        size = min(self.page_size, Limit) if Limit else self.page_size
        page = values[start:start + size]
        result = {"Items": page}
        if start + size < len(values):
            result["LastEvaluatedKey"] = {"id": page[-1]["id"]}
        return result

    def get_item(self, Key):
        item = self.items.get(Key["id"])
        return {"Item": item} if item else {}

    def put_item(self, Item, ConditionExpression=None):
        self.items[Item["id"]] = Item


@pytest.fixture
def fake_table(monkeypatch):
    t = FakeTable()
    monkeypatch.setattr(app, "table", lambda: t)
    monkeypatch.setattr(app, "_admin_token", lambda: "secret-token")
    monkeypatch.setattr(app, "SIMULATE_FAILURE", False)
    return t


def ev(route, body=None, token=None, path_id=None):
    event = {"routeKey": route, "requestContext": {"requestId": "test"}, "headers": {}}
    if body is not None:
        event["body"] = json.dumps(body)
    if token:
        event["headers"]["x-admin-token"] = token
    if path_id:
        event["pathParameters"] = {"id": path_id}
    return event


GOOD = {"title": "Tech Fest Hackathon", "date": "2027-02-14", "venue": "Main Auditorium", "capacity": 300}


def test_health(fake_table):
    res = app.read_handler(ev("GET /health"), None)
    assert res["statusCode"] == 200
    assert json.loads(res["body"])["status"] == "ok"


def test_create_requires_token(fake_table):
    assert app.write_handler(ev("POST /events", GOOD), None)["statusCode"] == 401
    assert app.write_handler(ev("POST /events", GOOD, token="wrong"), None)["statusCode"] == 401


def test_create_then_get_and_list(fake_table):
    res = app.write_handler(ev("POST /events", GOOD, token="secret-token"), None)
    assert res["statusCode"] == 201
    created = json.loads(res["body"])
    assert created["title"] == GOOD["title"] and "id" in created

    got = app.read_handler(ev("GET /events/{id}", path_id=created["id"]), None)
    assert got["statusCode"] == 200

    listed = json.loads(app.read_handler(ev("GET /events"), None)["body"])
    assert listed["count"] == 1


def test_list_returns_50_earliest_across_all_pages(fake_table):
    # 120 events stored in REVERSE date order and read in pages of 25, so the earliest
    # dates are on the last pages. A single scan(Limit=50) would return the 50 latest.
    fake_table.page_size = 25
    for n in range(120, 0, -1):
        day = date(2027, 1, 1) + timedelta(days=n)
        fake_table.items[f"id-{n}"] = {"id": f"id-{n}", "title": f"Event {n}", "date": day.isoformat()}

    body = json.loads(app.read_handler(ev("GET /events"), None)["body"])

    expected = sorted(i["date"] for i in fake_table.items.values())[:50]
    assert body["count"] == 50
    assert [e["date"] for e in body["events"]] == expected
    assert fake_table.scan_calls == 5  # followed LastEvaluatedKey through every page


def test_get_missing_event_returns_404(fake_table):
    assert app.read_handler(ev("GET /events/{id}", path_id="nope"), None)["statusCode"] == 404


def test_bad_json_returns_400(fake_table):
    event = ev("POST /events", token="secret-token")
    event["body"] = "{not json"
    assert app.write_handler(event, None)["statusCode"] == 400


def test_bad_json_is_logged(fake_table, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "_log", lambda event, status, started: calls.append((event["routeKey"], status)))
    event = ev("POST /events", token="secret-token")
    event["body"] = "{not json"
    app.write_handler(event, None)
    assert calls == [("POST /events", 400)]


@pytest.mark.parametrize("payload, field", [
    ({**GOOD, "title": ""}, "title"),
    ({**GOOD, "date": "14-02-2027"}, "date"),
    ({**GOOD, "date": "2027-02-30"}, "date"),
    ({**GOOD, "capacity": 0}, "capacity"),
    ({**GOOD, "capacity": True}, "capacity"),
])
def test_validation(payload, field):
    item, errors = app.validate_event(payload)
    assert item is None
    assert any(field in e for e in errors)


def test_simulated_failure_breaks_list_but_not_health(fake_table, monkeypatch):
    monkeypatch.setattr(app, "SIMULATE_FAILURE", True)
    assert app.read_handler(ev("GET /health"), None)["statusCode"] == 200
    with pytest.raises(RuntimeError):
        app.read_handler(ev("GET /events"), None)

