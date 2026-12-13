# Evidence pack

Evidence for rubric criteria 2 (AWS services), 4 (CI/CD and deployment), 6 (monitoring) and 7
(cost and hygiene), and for the UC06 "canary deployment evidence" deliverable.

- **CLI files** are produced by `./scripts/collect-evidence.sh`, which is read-only. Run it again
  after each demo step to refresh them. It replaces the AWS account ID with `<account-id>` and never
  reads the admin token.
- **Screenshots** are taken by hand. Save them in this folder with the file names given below.

Nothing in this folder may contain the admin token, AWS keys or the account ID. Check before committing:
`git grep -nE ":[0-9]{12}:" docs/evidence` (an account ID inside an ARN) should print nothing.
(Plain 12-digit runs inside sha256 code hashes are not account IDs.)

**How these deploys were made.** The pipeline cannot build in this account (CodeBuild quota 0, see
below), so every deploy here ran `./scripts/deploy-stage.sh`: the same gate, the same artifact
bucket and the pipeline's own `CloudFormationDeployRole`. CodeDeploy ran every canary and
rollback below; neither needs CodeBuild. Times are IST (UTC+5:30) unless the file says UTC.

| Date (13 Dec 2026) | What | Result |
|---|---|---|
| 18:41 | dev created, 1.1.0 (CRUD) | CREATE_COMPLETE, smoke + newman pass |
| 19:14 | prod created, 1.1.0 | CREATE_COMPLETE, smoke passes |
| 19:19–19:24 | **dev canary 1.1.0 → 1.2.0** | 10% for 5 min, then 100%; 568 requests, 0 errors |
| 19:28–19:34 | **prod canary 1.1.0 → 1.2.0** (same commit `479d3dd`) | 10% for 5 min, then 100%; 804 requests, 0 errors |
| 19:38–19:42 | **dev 1.3.0-buggy** (`SIMULATE_FAILURE=True`, branch not merged) | alarm → automatic rollback; dev and prod stay on 1.2.0 |


## Checklist

### Pipeline (criterion 4)
- [ ] Pipeline run green through Deploy-Prod: screenshot `pipeline-green.png`.
- [x] CLI: [pipeline-executions.txt](pipeline-executions.txt), [pipeline-state.txt](pipeline-state.txt).
  **Current state:** Build fails because the account's CodeBuild quota is 0
  (README section 7, *Known limitations*). Re-run the script once the quota is raised and the pipeline is green.
- [x] Proof of the quota block: [codebuild-quota-error.txt](codebuild-quota-error.txt), with the
  `AccountLimitExceededException` from the last pipeline run, every Linux build quota at 0, and the quota request history.
- [x] Stacks deployed: [stack-dev.txt](stack-dev.txt), [stack-prod.txt](stack-prod.txt).
- [x] Pipeline-equivalent logs (gate → package → deploy as the deploy role):
  [deploy-stage-dev-1.2.0.log](deploy-stage-dev-1.2.0.log), [deploy-stage-prod-1.2.0.log](deploy-stage-prod-1.2.0.log),
  [deploy-stage-dev-1.3.0-buggy.log](deploy-stage-dev-1.3.0-buggy.log) (ends in "Failed to create/update the stack": the rollback).
  Screenshot `deploy-stage-terminal.png` of a terminal running `./scripts/deploy-stage.sh` stands in for the pipeline screenshot.

### Canary release (UC06 deliverable, criterion 4)
- [ ] CodeDeploy at **10%**, then **100%**: screenshots `canary-10-percent.png`, `canary-100-percent.png`
  (dev) and `canary-prod-10-percent.png`, `canary-prod-100-percent.png`
  (CodeDeploy > Deployments > the deployment > *Traffic shifting progress*).
- [x] CLI, 1.2.0 canary, `CodeDeployDefault.LambdaCanary10Percent5Minutes`, all Succeeded:
  dev [read](canary-dev-1.2.0-read.json) (`d-5A4S0117M`), [write](canary-dev-1.2.0-write.json) (`d-IUM3JZ07M`);
  prod [read](canary-prod-1.2.0-read.json) (`d-HJMBZ317M`), [write](canary-prod-1.2.0-write.json) (`d-JGFYB117M`).
  The `codedeploy-latest-*` files from the collector show whatever ran last (now the rollback deployments).

### Rollback (criterion 4 and 6)
- [x] Failed deployment: [rollback-dev-1.3.0-read-failed.json](rollback-dev-1.3.0-read-failed.json)
  (`d-9U2QM527M`, `Stopped`, error `ALARM_ACTIVE`, "Automatic rollback is triggered") and its rollback
  [rollback-dev-1.3.0-read-rollback-deployment.json](rollback-dev-1.3.0-read-rollback-deployment.json) (`d-HP9LFW17M`, Succeeded).
  The write function's deployment was cancelled when CloudFormation aborted the release
  ([failed](rollback-dev-1.3.0-write-failed.json) `MANUAL_STOP`, [rollback](rollback-dev-1.3.0-write-rollback-deployment.json)).
- [x] Alarm history: [rollback-dev-alarm-history.json](rollback-dev-alarm-history.json):
  `OK → ALARM` at 14:09:32 UTC, `ALARM → OK` at 14:11:32 UTC.
- [x] CloudFormation rolled the dev stack back: [rollback-dev-stack-events.txt](rollback-dev-stack-events.txt)
  (`EventsReadFunctionAliaslive UPDATE_FAILED … alarms have been activated`, then `UPDATE_ROLLBACK_COMPLETE`).
- [x] Impact limited to the canary slice: [rollback-dev-traffic-summary.txt](rollback-dev-traffic-summary.txt)
  (530 OK, 12 errors). After rollback, dev `/health` and prod `/health` both return `1.2.0`.
- [ ] Screenshot `rollback-codedeploy.png` of `d-9U2QM527M` (Stopped, rolled back).
- [x] SNS email subscriptions **Confirmed** for both dev and prod alert topics.
- [ ] SNS alarm email: screenshot `sns-alarm-email.png` of the "ALARM: … ReadNewVersionErrorsAlarm"
  email from the rollback demo (if it arrived), or from the next rollback demo.

### Monitoring (criterion 6)
- [ ] CloudWatch dashboard `college-events-api-dev-dashboard` with the error spike of the
  rollback demo (13 Dec, about 19:38–19:42 IST; set the time range to cover it): screenshot `dashboard-dev.png`.

### API tests (criterion 2)
- [x] newman against dev, 16 requests, 34 assertions, 0 failed: [newman-dev.xml](newman-dev.xml) (JUnit),
  [newman-dev.txt](newman-dev.txt) (CLI output). Screenshot `newman-dev.png` of the CLI summary is optional.

### Security gate (criterion 5)
- [ ] CodeBuild report with unit tests passed, `bandit` no issues and `checkov` 0 failed: screenshot
  `codebuild-report.png` once the pipeline runs. Until then, a screenshot of the same gate run locally
  (`cfn-lint`, `bandit -r src`, `checkov ...`, `python -m pytest -q`) as `local-gate.png`.

### Cost and hygiene (criterion 7)
- [x] AWS Pricing Calculator export: [pricing-calculator.pdf](pricing-calculator.pdf), Mumbai,
  **$4.80/month, $0 upfront** (summary in [../cost-estimate.md](../cost-estimate.md)). The CRUD
  release added no resources, and neither did Phase 3 (the permissions boundary is documented, not deployed).
- [x] Tags: [tagged-resources.txt](tagged-resources.txt), every resource tagged `Project=college-events-api`.
  KMS keys from earlier failed deploys still appear here while they are *pending deletion*
  (7-day window). AWS does not charge for them, and they disappear on their own.
- [ ] Clean-up, **after the evaluation only**: output of `./scripts/cleanup.sh all`, saved as
  `cleanup.txt` plus a screenshot.
