# Evidence pack

Evidence for rubric criteria 2 (AWS services), 4 (CI/CD and deployment), 6 (monitoring) and 7
(cost and hygiene), and for the UC06 "canary deployment evidence" deliverable.

- **CLI files** are produced by `./scripts/collect-evidence.sh`, which is read-only. Run it again
  after each demo step to refresh them. It replaces the AWS account ID with `<account-id>` and never
  reads the admin token.
- **Screenshots** are taken by hand. Save them in this folder with the file names given below.

Nothing in this folder may contain the admin token, AWS keys or the account ID. Check before committing:
`git grep -nE "[0-9]{12}" docs/evidence` should print nothing.

## Checklist

### Pipeline (criterion 4)
- [ ] Pipeline run green through Deploy-Prod: screenshot `pipeline-green.png`.
- [x] CLI: [pipeline-executions.txt](pipeline-executions.txt), [pipeline-state.txt](pipeline-state.txt).
  **Current state:** Build fails because the account's CodeBuild quota is 0
  (README section 7, *Known limitations*). Re-run the script once the quota is raised and the pipeline is green.
- [x] Stacks deployed: [stack-dev.txt](stack-dev.txt) (CREATE_COMPLETE). `stack-prod.txt` appears once prod is deployed.

### Canary release (UC06 deliverable, criterion 4)
- [ ] CodeDeploy at **10%**, then **100%**: screenshots `canary-10-percent.png` and
  `canary-100-percent.png` (CodeDeploy > Deployments > the deployment > *Traffic shifting progress*).
- [ ] CLI: `codedeploy-latest-<stage>-<read|write>.json`, the latest deployment per function.
  These appear only after the first *update* of a stack: creating a stack publishes version 1 with no
  CodeDeploy deployment, so the first canary is the demo's "good release" (runbook step 4).

### Rollback (criterion 4 and 6)
- [ ] Failed deployment: `codedeploy-latest-dev-read.json` after runbook step 5 shows
  `"status": "Stopped"` or `"Failed"` with `rollbackInfo`. Copy it to `rollback-deployment-dev-read.json`
  so the next good release does not overwrite it.
- [x] Alarm history: [alarm-history-dev-read.json](alarm-history-dev-read.json),
  [alarm-history-dev-write.json](alarm-history-dev-write.json). Empty until an alarm changes state;
  after the rollback demo it shows `OK → ALARM → OK`.
- [ ] SNS alarm email: screenshot `sns-alarm-email.png`. **The dev email subscription is still
  "PendingConfirmation"**, so click *Confirm subscription* in the email from AWS Notifications first,
  or no alarm email will arrive. Same for prod once it is deployed.

### Monitoring (criterion 6)
- [ ] CloudWatch dashboard `college-events-api-dev-dashboard` during `./scripts/traffic.sh dev`:
  screenshot `dashboard-dev.png`.

### API tests (criterion 2)
- [x] newman against dev, 16 requests, 34 assertions, 0 failed: [newman-dev.xml](newman-dev.xml) (JUnit),
  [newman-dev.txt](newman-dev.txt) (CLI output). Screenshot `newman-dev.png` of the CLI summary is optional.

### Security gate (criterion 5)
- [ ] CodeBuild report with unit tests passed, `bandit` no issues and `checkov` 0 failed: screenshot
  `codebuild-report.png` once the pipeline runs. Until then, a screenshot of the same gate run locally
  (`cfn-lint`, `bandit -r src`, `checkov ...`, `python -m pytest -q`) as `local-gate.png`.

### Cost and hygiene (criterion 7)
- [ ] AWS Pricing Calculator export for the setup in [../cost-estimate.md](../cost-estimate.md):
  `pricing-calculator.pdf` (by hand). The estimate is unchanged by the CRUD release and Phase 3 added no
  resources (the permissions boundary is documented, not deployed).
- [x] Tags: [tagged-resources.txt](tagged-resources.txt), every resource tagged `Project=college-events-api`.
  KMS keys from earlier failed deploys still appear here while they are *pending deletion*
  (7-day window). AWS does not charge for them, and they disappear on their own.
- [ ] Clean-up, **after the evaluation only**: output of `./scripts/cleanup.sh all`, saved as
  `cleanup.txt` plus a screenshot.
