# Live demo runbook (about 15 minutes)

Keep three windows open: a terminal, the CodePipeline page, and the CloudWatch dashboard.
Record the screen as a backup in case the internet fails during the evaluation.

## Before the evaluator arrives
- Pipeline stack and application stack are deployed and the last pipeline run is green.
- The SNS email subscription is confirmed.
- `./scripts/smoke.sh` works.
- You have a branch ready called `demo/buggy-release` (step 4).

## 1. Show the architecture (2 min)
Open `docs/architecture.png`. Walk left to right: developer → pipeline → runtime → monitoring.
Say why there is no VPC: API Gateway, Lambda and DynamoDB are multi-AZ managed services.

## 2. Show that everything is code (2 min)
Open `template.yaml` and point to: the `AutoPublishAlias: live`, the `DeploymentPreference`
(canary + alarms + hook), the two IAM policies, and the alarms using the `ExecutedVersion` dimension.

## 3. A good release (4 min)
1. Change `APP_VERSION` in `src/events/app.py` to `1.1.0` on a feature branch, open a PR, merge.
2. In a second terminal: `./scripts/traffic.sh 600`
3. Show the pipeline: Source → Build (open the test report) → Deploy.
4. Open CodeDeploy > Deployments: show "10% traffic shifted", then after 5 minutes "100%".
5. `curl <ApiUrl>/health` now shows version `1.1.0`.

## 4. A bad release and automatic rollback (5 min)
1. Prepare it before the demo:
   ```bash
   git checkout -b demo/buggy-release
   # in src/events/app.py set: APP_VERSION = "1.2.0-buggy" and SIMULATE_FAILURE = True
   git commit -am "feat: release 1.2.0 (contains a deliberate bug for the rollback demo)"
   ```
2. Keep `./scripts/traffic.sh` running. Merge the branch into `main` and push.
3. The pre-traffic hook **passes** (it only checks `/health`, which still works).
4. 10% of `GET /events` requests now fail. The traffic script shows errors.
5. Within about one minute `ReadNewVersionErrorsAlarm` goes to ALARM. CodeDeploy shows
   **"Deployment failed — rolled back"**, CloudFormation rolls the stack back, and you receive the SNS email.
6. `curl <ApiUrl>/health` still shows `1.1.0`. Errors in the traffic script stop.
7. Fix it properly: `git revert <buggy commit>` and push, which shows the pipeline going green again.

Explain the two safety nets: the hook catches a version that is completely broken before any user
sees it, and the alarm catches bugs that only appear under real traffic, limiting the impact to 10%.

## 5. Monitoring, security and cost (2 min)
- Dashboard: point at the spike in errors and the alarm widget.
- Logs: open the read function's log group and show a structured JSON log line.
- IAM: show the read function role has only DynamoDB read actions.
- Secrets: show the secret in Secrets Manager and that the repo has no keys (`git grep -i "AKIA"` returns nothing).
- Cost: show the Budget alert and `docs/cost-estimate.md`.

## After the evaluation
Run `./scripts/cleanup.sh` and take a screenshot of its output as clean-up evidence.
