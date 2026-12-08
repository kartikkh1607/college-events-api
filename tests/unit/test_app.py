import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src", "events"))
os.environ.setdefault("TABLE_NAME", "test-table")
os.environ.setdefault("ADMIN_SECRET_ARN", "arn:test")

import app  # noqa: E402


class FakeTable:
    def __init__(self):
        self.items = {}

    def scan(self, Limit=50):
        return {"Items": list(self.items.values())[:Limit]}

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


def test_get_missing_event_returns_404(fake_table):
    assert app.read_handler(ev("GET /events/{id}", path_id="nope"), None)["statusCode"] == 404


def test_bad_json_returns_400(fake_table):
    event = ev("POST /events", token="secret-token")
    event["body"] = "{not json"
    assert app.write_handler(event, None)["statusCode"] == 400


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

