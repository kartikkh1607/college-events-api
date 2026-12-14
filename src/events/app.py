"""College Events API - Lambda handlers.

Two functions share this file but get different IAM roles (least privilege):
  * read_handler  -> GET /health, GET /events, GET /events/{id}   (read-only on DynamoDB)
  * write_handler -> POST /events, PUT /events/{id}, DELETE /events/{id}
                     (write/delete only + reads one secret)
"""

import base64
import hmac
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

APP_VERSION = "1.3.0-buggy"

# Flip to True ONLY for the rollback demo (see docs/demo-runbook.md).
# It breaks GET /events but leaves /health working, so the pre-traffic
# hook passes and the CloudWatch alarm is what catches the bad release.
SIMULATE_FAILURE = True

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_table = None
_secrets_client = None
_token_cache = {"value": None, "expires": 0.0}
TOKEN_TTL_SECONDS = 300
LIST_LIMIT = 50  # GET /events returns the 50 earliest events

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------- helpers
def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Not serialisable: {type(value)}")


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "X-App-Version": APP_VERSION},
        "body": json.dumps(body, default=_json_default),
    }


def no_content():
    """204 response: no body, but the same version header as every other response."""
    return {"statusCode": 204, "headers": {"X-App-Version": APP_VERSION}, "body": ""}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _log(event, status, started):
    logger.info(json.dumps({
        "route": event.get("routeKey"),
        "status": status,
        "duration_ms": round((time.time() - started) * 1000, 1),
        "version": APP_VERSION,
        "request_id": event.get("requestContext", {}).get("requestId"),
    }))


def _admin_token():
    """Read the admin token from Secrets Manager (cached for 5 minutes)."""
    global _secrets_client
    now = time.time()
    if _token_cache["value"] and now < _token_cache["expires"]:
        return _token_cache["value"]
    if _secrets_client is None:
        _secrets_client = boto3.client("secretsmanager")
    secret = _secrets_client.get_secret_value(SecretId=os.environ["ADMIN_SECRET_ARN"])
    _token_cache.update(value=secret["SecretString"], expires=now + TOKEN_TTL_SECONDS)
    return _token_cache["value"]


def _scan_all():
    """Read every item, following DynamoDB's pagination (LastEvaluatedKey).

    scan(Limit=50) would return 50 arbitrary items (scan order is by hash key,
    not by date), so sorting only those would not give the earliest events.
    """
    items, kwargs = [], {}
    while True:
        page = table().scan(**kwargs)
        items.extend(page.get("Items", []))
        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            return items
        kwargs["ExclusiveStartKey"] = last_key


def _body(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    return json.loads(raw) if raw else {}


def validate_event(payload):
    """Return (clean_item, errors). Pure function, so it is easy to unit test."""
    errors = []
    if not isinstance(payload, dict):
        return None, ["Body must be a JSON object"]

    title = payload.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100:
        errors.append("title is required (1-100 characters)")

    date = payload.get("date")
    if not isinstance(date, str) or not DATE_RE.match(date):
        errors.append("date is required in YYYY-MM-DD format")
    else:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            errors.append("date is not a real calendar date")

    venue = payload.get("venue", "TBA")
    if not isinstance(venue, str) or len(venue) > 100:
        errors.append("venue must be text (max 100 characters)")

    capacity = payload.get("capacity", 100)
    if isinstance(capacity, bool) or not isinstance(capacity, int) or not 1 <= capacity <= 10000:
        errors.append("capacity must be a whole number between 1 and 10000")

    if errors:
        return None, errors
    return {
        "title": title.strip(),
        "date": date,
        "venue": venue.strip() or "TBA",
        "capacity": capacity,
    }, []


# --------------------------------------------------------------- handlers
def read_handler(event, context):
    started = time.time()
    route = event.get("routeKey", "")

    if route == "GET /health":
        result = response(200, {"status": "ok", "version": APP_VERSION})

    elif route == "GET /events":
        if SIMULATE_FAILURE:
            raise RuntimeError("Simulated bug in this release (rollback demo)")
        items = sorted(_scan_all(), key=lambda i: i.get("date", ""))[:LIST_LIMIT]
        result = response(200, {"count": len(items), "events": items})

    elif route == "GET /events/{id}":
        event_id = (event.get("pathParameters") or {}).get("id", "")
        item = table().get_item(Key={"id": event_id}).get("Item")
        result = response(200, item) if item else response(404, {"message": "Event not found"})

    else:
        result = response(404, {"message": "Route not found"})

    _log(event, result["statusCode"], started)
    return result


WRITE_ROUTES = ("POST /events", "PUT /events/{id}", "DELETE /events/{id}")
NOT_FOUND = {"message": "Event not found"}


def write_handler(event, context):
    started = time.time()
    result = _write(event)
    _log(event, result["statusCode"], started)
    return result


def _write(event):
    """Route a write request. Every return value goes through write_handler's single exit."""
    route = event.get("routeKey", "")
    if route not in WRITE_ROUTES:
        return response(404, {"message": "Route not found"})

    supplied = (event.get("headers") or {}).get("x-admin-token", "")
    if not supplied or not hmac.compare_digest(supplied, _admin_token()):
        return response(401, {"message": "Missing or invalid x-admin-token header"})

    event_id = (event.get("pathParameters") or {}).get("id", "")
    if route != "POST /events" and not event_id:
        return response(404, NOT_FOUND)

    if route == "DELETE /events/{id}":
        return _delete_event(event_id)

    try:
        payload = _body(event)
    except (ValueError, UnicodeDecodeError):
        return response(400, {"message": "Body must be valid JSON"})

    item, errors = validate_event(payload)
    if errors:
        return response(400, {"message": "Validation failed", "errors": errors})

    if route == "POST /events":
        return _create_event(item)
    return _update_event(event_id, item)


def _create_event(item):
    item["id"] = str(uuid.uuid4())
    item["created_at"] = _now()
    try:
        table().put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
    except ClientError as err:
        logger.error("put_item failed: %s", err.response["Error"]["Code"])
        raise
    return response(201, item)


def _update_event(event_id, item):
    """PUT is a full replace of the editable fields. id and created_at are kept.

    The condition makes sure PUT never creates an event: a missing id is a 404.
    Attribute names go through placeholders because "date" is a DynamoDB reserved word.
    """
    fields = {**item, "updated_at": _now()}
    try:
        result = table().update_item(
            Key={"id": event_id},
            UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in fields),
            ConditionExpression="attribute_exists(id)",
            ExpressionAttributeNames={f"#{k}": k for k in fields},
            ExpressionAttributeValues={f":{k}": v for k, v in fields.items()},
            ReturnValues="ALL_NEW",
        )
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return response(404, NOT_FOUND)
        logger.error("update_item failed: %s", err.response["Error"]["Code"])
        raise
    return response(200, result["Attributes"])


def _delete_event(event_id):
    try:
        table().delete_item(Key={"id": event_id}, ConditionExpression="attribute_exists(id)")
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return response(404, NOT_FOUND)
        logger.error("delete_item failed: %s", err.response["Error"]["Code"])
        raise
    return no_content()
