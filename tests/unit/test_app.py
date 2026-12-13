import json
import os
import sys
from datetime import date, timedelta

import pytest
from botocore.exceptions import ClientError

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

    def _require_existing(self, key, operation):
        """Honour ConditionExpression="attribute_exists(id)" like DynamoDB does."""
        if key["id"] not in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException",
                           "Message": "The conditional request failed"}},
                operation,
            )

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames,
                    ExpressionAttributeValues, ConditionExpression=None, ReturnValues=None):
        if ConditionExpression == "attribute_exists(id)":
            self._require_existing(Key, "UpdateItem")
        assert UpdateExpression.startswith("SET ")
        item = self.items.setdefault(Key["id"], dict(Key))
        for clause in UpdateExpression[len("SET "):].split(", "):
            name, value = (part.strip() for part in clause.split("="))
            item[ExpressionAttributeNames[name]] = ExpressionAttributeValues[value]
        return {"Attributes": dict(item)} if ReturnValues == "ALL_NEW" else {}

    def delete_item(self, Key, ConditionExpression=None):
        if ConditionExpression == "attribute_exists(id)":
            self._require_existing(Key, "DeleteItem")
        self.items.pop(Key["id"], None)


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



# ------------------------------------------------------------ update/delete
UPDATED = {"title": "Tech Fest Finals", "date": "2027-03-01", "venue": "Open Air Theatre", "capacity": 500}


def create(fake_table):
    return json.loads(app.write_handler(ev("POST /events", GOOD, token="secret-token"), None)["body"])


def test_put_replaces_fields_and_keeps_created_at(fake_table):
    created = create(fake_table)
    res = app.write_handler(ev("PUT /events/{id}", UPDATED, token="secret-token", path_id=created["id"]), None)
    assert res["statusCode"] == 200
    body = json.loads(res["body"])
    assert {k: body[k] for k in UPDATED} == UPDATED
    assert body["id"] == created["id"]
    assert body["created_at"] == created["created_at"]
    assert body["updated_at"].endswith("+00:00")
    assert fake_table.items[created["id"]]["title"] == UPDATED["title"]


def test_put_applies_defaults_like_post(fake_table):
    created = create(fake_table)
    res = app.write_handler(ev("PUT /events/{id}", {"title": "Quiz", "date": "2027-04-01"},
                               token="secret-token", path_id=created["id"]), None)
    body = json.loads(res["body"])
    assert (body["venue"], body["capacity"]) == ("TBA", 100)  # full replace, not a partial patch


def test_put_missing_id_returns_404_and_creates_nothing(fake_table):
    res = app.write_handler(ev("PUT /events/{id}", UPDATED, token="secret-token", path_id="nope"), None)
    assert res["statusCode"] == 404
    assert json.loads(res["body"]) == {"message": "Event not found"}
    assert fake_table.items == {}


def test_put_requires_token(fake_table):
    created = create(fake_table)
    for token in (None, "wrong"):
        res = app.write_handler(ev("PUT /events/{id}", UPDATED, token=token, path_id=created["id"]), None)
        assert res["statusCode"] == 401
    assert fake_table.items[created["id"]]["title"] == GOOD["title"]


def test_put_invalid_body_returns_400_with_errors(fake_table):
    created = create(fake_table)
    res = app.write_handler(ev("PUT /events/{id}", {**UPDATED, "capacity": 0},
                               token="secret-token", path_id=created["id"]), None)
    assert res["statusCode"] == 400
    assert any("capacity" in e for e in json.loads(res["body"])["errors"])


def test_put_invalid_json_returns_400(fake_table):
    created = create(fake_table)
    event = ev("PUT /events/{id}", token="secret-token", path_id=created["id"])
    event["body"] = "{not json"
    assert app.write_handler(event, None)["statusCode"] == 400


def test_delete_removes_event(fake_table):
    created = create(fake_table)
    res = app.write_handler(ev("DELETE /events/{id}", token="secret-token", path_id=created["id"]), None)
    assert res["statusCode"] == 204
    assert res["body"] == ""
    assert created["id"] not in fake_table.items
    assert app.read_handler(ev("GET /events/{id}", path_id=created["id"]), None)["statusCode"] == 404


def test_delete_missing_id_returns_404(fake_table):
    res = app.write_handler(ev("DELETE /events/{id}", token="secret-token", path_id="nope"), None)
    assert res["statusCode"] == 404


def test_delete_requires_token(fake_table):
    created = create(fake_table)
    for token in (None, "wrong"):
        res = app.write_handler(ev("DELETE /events/{id}", token=token, path_id=created["id"]), None)
        assert res["statusCode"] == 401
    assert created["id"] in fake_table.items


def test_unknown_write_route_returns_404(fake_table):
    res = app.write_handler(ev("PATCH /events/{id}", UPDATED, token="secret-token", path_id="x"), None)
    assert res["statusCode"] == 404
    assert json.loads(res["body"]) == {"message": "Route not found"}


def test_other_dynamodb_errors_are_raised(fake_table, monkeypatch):
    def throttled(**kwargs):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "x"}},
                          "DeleteItem")
    monkeypatch.setattr(fake_table, "delete_item", throttled)
    with pytest.raises(ClientError):
        app.write_handler(ev("DELETE /events/{id}", token="secret-token", path_id="any"), None)


def test_every_write_response_is_logged_once(fake_table, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "_log", lambda event, status, started: calls.append((event["routeKey"], status)))
    created = create(fake_table)
    app.write_handler(ev("PUT /events/{id}", UPDATED, token="secret-token", path_id=created["id"]), None)
    app.write_handler(ev("DELETE /events/{id}", token="secret-token", path_id=created["id"]), None)
    app.write_handler(ev("DELETE /events/{id}", path_id=created["id"]), None)
    assert calls == [("POST /events", 201), ("PUT /events/{id}", 200),
                     ("DELETE /events/{id}", 204), ("DELETE /events/{id}", 401)]
