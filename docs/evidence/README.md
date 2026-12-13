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
- [x] **Pipeline run green through Deploy-Prod**: execution `c04846c0` (release 1.2.1), every stage Succeeded,
  [github-actions/pipeline-executions.txt](github-actions/pipeline-executions.txt).
  Screenshots: [all four stages green](screenshots/pipeline-green.png),
  [Deploy-Prod in progress after approval](screenshots/pipeline-1.2.1-deploy-prod-in-progress.png).
- [x] Historical (before the move to GitHub Actions): [pipeline-executions.txt](pipeline-executions.txt),
  [pipeline-state.txt](pipeline-state.txt) show the old Build stage failing on the CodeBuild quota (0).
- [x] Proof of the quota block: [codebuild-quota-error.txt](codebuild-quota-error.txt), with the
  `AccountLimitExceededException` from the last pipeline run, every Linux build quota at 0, and the quota request history,
  including the new request of 13 Dec 2026 (support case 179717314500416, Linux/Small = 1, pending).
- [x] Stacks deployed: [stack-dev.txt](stack-dev.txt), [stack-prod.txt](stack-prod.txt).
- [x] Local gate run with the Plan B tools (`.venv`): [local-gate.txt](local-gate.txt).
- [x] Pipeline-equivalent logs (gate → package → deploy as the deploy role):
  [deploy-stage-dev-1.2.0.log](deploy-stage-dev-1.2.0.log), [deploy-stage-prod-1.2.0.log](deploy-stage-prod-1.2.0.log),
  [deploy-stage-dev-1.3.0-buggy.log](deploy-stage-dev-1.3.0-buggy.log) (ends in "Failed to create/update the stack": the rollback).
  These came before the pipeline could run; the real pipeline run is above (`c04846c0`).

### Release pipeline: GitHub Actions → S3 → EventBridge → CodePipeline (criterion 4)
Since 13 Dec 2026, 20:30 IST the build runs in GitHub Actions (CodeBuild quota 0, see above), and
CodePipeline + CodeDeploy deploy. Proven end to end with release **1.2.1**:
- [x] Commit `1f1a117` (APP_VERSION 1.2.1, PR #14) merged to `main` at 15:13 UTC. GitHub Actions started by itself:
  [run 49126267905](https://github.com/kartikkh1607/college-events-api/actions/runs/49126267905), gate green
  (bandit no issues, checkov 86 passed / 0 failed, 25 tests, `sam validate`/`build`), OIDC credentials, `sam package`,
  `artifact.zip` published. Excerpt: [github-actions/actions-run-1.2.1-excerpt.txt](github-actions/actions-run-1.2.1-excerpt.txt);
  all runs: [github-actions/actions-runs.txt](github-actions/actions-runs.txt).
- [x] OIDC token claims from the run: `aud: sts.amazonaws.com`,
  `sub: repo:kartikkh1607@180724385/college-events-api@1488173232:ref:refs/heads/main` (immutable format,
  owner ID and repository ID), matching the trust policy of `GitHubActionsReleaseRole`. No AWS keys in GitHub.
- [x] EventBridge started CodePipeline execution `c04846c0` (trigger `CloudWatchEvent`): Source ✓ (S3 object version) →
  Deploy-Dev ✓ (20:44–20:50 IST) → Approval ✓ (approved by the owner at 20:56) → **Deploy-Prod ✓** (20:56–21:02).
  [github-actions/pipeline-executions.txt](github-actions/pipeline-executions.txt).
  The earlier execution `7c3cc68d` (re-release of unchanged 1.2.0 when the workflow PR merged) was rejected at Approval so 1.2.1 could take its place.
- [x] Deploy-Dev ran the CodeDeploy canary (`LambdaCanary10Percent5Minutes`), both Succeeded:
  [read `d-741UW737M`](github-actions/codedeploy-dev-1.2.1-read.json),
  [write `d-IU57XF37M`](github-actions/codedeploy-dev-1.2.1-write.json) (20:44–20:50 IST);
  `traffic.sh dev` during the canary: 892 OK, 0 errors (1152 OK, 0 errors over the whole run).
- [x] Deploy-Prod ran the same canary on prod, both Succeeded:
  [read `d-D1ARNA37M`](github-actions/codedeploy-prod-1.2.1-read.json),
  [write `d-2Z2NFX27M`](github-actions/codedeploy-prod-1.2.1-write.json) (20:56–21:02 IST);
  `traffic.sh prod`: 725 OK, 0 errors. Dev and prod `/health` → `1.2.1`.
- [x] Screenshots: [Actions run #5 for `1f1a117`, success](screenshots/actions-run.png),
  [every step green, incl. OIDC credentials, package and publish](screenshots/actions-run-steps.png),
  [pipeline green through Deploy-Prod](screenshots/pipeline-green.png).

### Canary release (UC06 deliverable, criterion 4)
- [x] Canary completed at **100%**, all three steps Succeeded with `LambdaCanary10Percent5Minutes`:
  [dev `d-5A4S0117M`](screenshots/canary-dev-1.2.0-succeeded.png),
  [prod `d-HJMBZ317M`](screenshots/canary-prod-1.2.0-succeeded.png).
- [x] Canary **at 10%** (mid-shift): [prod 1.2.1, `d-D1ARNA37M`, 90% original / 10% replacement](screenshots/canary-prod-1.2.1-at-10pct.png),
  pre-traffic hook (`BeforeAllowTraffic`) Succeeded, `AllowTraffic` in progress, 13 Dec 2026 8:57 PM IST.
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
- [x] Screenshots: [stopped by the alarm](screenshots/rollback-codedeploy-stopped-by-alarm.png)
  (`d-9U2QM527M`: traffic shifting Failed, "Activated alarms: …-dev-ReadNewVersionErrorsAlarm-…") and the
  [automatic rollback](screenshots/rollback-codedeploy-auto-rollback.png)
  (`d-HP9LFW17M`, "Initiated by: CodeDeploy rollback", all steps Succeeded).
- [x] SNS email subscriptions **Confirmed** for both dev and prod alert topics.
- [ ] SNS alarm email: screenshot `sns-alarm-email.png` of the "ALARM: … ReadNewVersionErrorsAlarm"
  email from tomorrow's live rollback demo.

### Monitoring (criterion 6)
- [x] Dashboard `college-events-api-dev-dashboard`, 14:00–14:20 **UTC** (19:30–19:50 IST), the rollback window:
  [requests, latency, Lambda and DynamoDB](screenshots/dashboard-dev-rollback-window.png) shows the 5xx and Lambda
  error bump at 14:08 UTC (the 12 failed canary requests). The request-count peak at 14:06–14:07 is two
  `traffic.sh dev` runs overlapping for a minute, not user load.
  [Alarm status](screenshots/dashboard-dev-alarms.png) shows all four alarms back to **OK** after the rollback.

### API tests (criterion 2)
- [x] newman against dev, 16 requests, 34 assertions, 0 failed: [newman-dev.xml](newman-dev.xml) (JUnit),
  [newman-dev.txt](newman-dev.txt) (CLI output). Screenshot `newman-dev.png` of the CLI summary is optional.

### Security gate (criterion 5)
- [x] Gate in the release build (GitHub Actions, replaces the CodeBuild report): cfn-lint, bandit (no issues),
  checkov (86 passed, 0 failed), 25 unit tests, `sam validate --lint`, `sam build`:
  [steps](screenshots/actions-run-steps.png), [log excerpt](github-actions/actions-run-1.2.1-excerpt.txt),
  JUnit report as the run's `unit-test-report` artifact. Same gate locally: [local-gate.txt](local-gate.txt).

### Cost and hygiene (criterion 7)
- [x] AWS Pricing Calculator export: [pricing-calculator.pdf](pricing-calculator.pdf), Mumbai,
  **$4.80/month, $0 upfront** (summary in [../cost-estimate.md](../cost-estimate.md)). The CRUD
  release added no resources, and neither did Phase 3 (the permissions boundary is documented, not deployed).
- [x] Tags: [tagged-resources.txt](tagged-resources.txt), every resource tagged `Project=college-events-api`.
  KMS keys from earlier failed deploys still appear here while they are *pending deletion*
  (7-day window). AWS does not charge for them, and they disappear on their own.
- [ ] Clean-up, **after the evaluation only** (not part of tonight's evidence): output of `./scripts/cleanup.sh all`, saved as
  `cleanup.txt` plus a screenshot.
