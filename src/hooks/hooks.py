"""CodeDeploy pre-traffic hook.

Runs BEFORE any user traffic reaches the new Lambda version.
It invokes the new version's /health route directly. If that fails,
CodeDeploy stops the deployment and keeps 100% traffic on the old version.
"""

import json
import logging
import os

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

codedeploy = boto3.client("codedeploy")
lambda_client = boto3.client("lambda")

HEALTH_EVENT = {
    "routeKey": "GET /health",
    "rawPath": "/health",
    "requestContext": {"http": {"method": "GET", "path": "/health"}, "requestId": "pre-traffic-hook"},
}


def check_new_version(function_arn):
    resp = lambda_client.invoke(FunctionName=function_arn, Payload=json.dumps(HEALTH_EVENT).encode())
    if "FunctionError" in resp:
        return False, "function raised an error"
    payload = json.loads(resp["Payload"].read())
    if payload.get("statusCode") != 200:
        return False, f"health returned {payload.get('statusCode')}"
    if json.loads(payload.get("body", "{}")).get("status") != "ok":
        return False, "health body was not ok"
    return True, "healthy"


def pre_traffic_handler(event, context):
    target = os.environ["NEW_VERSION"]
    status = "Failed"
    try:
        ok, reason = check_new_version(target)
        status = "Succeeded" if ok else "Failed"
        logger.info("Pre-traffic check on %s: %s (%s)", target, status, reason)
    except Exception:  # any error means: do not shift traffic
        logger.exception("Pre-traffic check crashed")

    codedeploy.put_lifecycle_event_hook_execution_status(
        deploymentId=event["DeploymentId"],
        lifecycleEventHookExecutionId=event["LifecycleEventHookExecutionId"],
        status=status,
    )
    return {"status": status}
