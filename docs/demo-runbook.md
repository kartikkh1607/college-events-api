# Live demo runbook (about 18 minutes)

Keep three windows open: a terminal, the CodePipeline page, and the CloudWatch dashboard of the
**dev** stack. Record the screen as a backup in case the internet fails during the evaluation.

## Before the evaluator arrives
- The pipeline stack and **both** application stacks (`college-events-api-dev`, `college-events-api-prod`)
  are deployed, and the last pipeline run is green all the way to Deploy-Prod.
- Both SNS email subscriptions (dev and prod) are confirmed. Click the link in each "AWS Notification -
  Subscription Confirmation" email, or the rollback email in step 5 never arrives.
- `./scripts/smoke.sh dev` and `./scripts/smoke.sh prod` work. They now cover the full CRUD cycle:
  create, list, get, **update (PUT)**, **delete (204)** and get-after-delete (404).
- Note the prod version: `curl <prod ApiUrl>/health` (`1.1.0`, the CRUD release; `1.2.0` after step 4).
  At the end of step 5 you show it is unchanged.
- You have a branch ready called `demo/buggy-release` (step 5).
- **Is the pipeline able to build?** Check
  `aws service-quotas get-service-quota --service-code codebuild --quota-code L-9D07B6EF --query Quota.Value`.
  If it is still `0.0`, CodeBuild cannot start (README section 7, *Known limitations*), so use
  **Plan B** in steps 4 and 5: `./scripts/deploy-stage.sh dev|prod` runs the same gate and the same
  deploy as the pipeline, as the pipeline's deploy role, and the CodeDeploy canary and rollback
  behave exactly the same. Say this openly. It is documented, and it is a real-world situation.
  Plan B needs `aws`, `sam`, `cfn-lint`, `bandit`, `checkov` and `python` on PATH: set up a
  virtualenv the evening before
  (`pip install -r requirements-dev.txt aws-sam-cli "checkov==3.2.459"`).

## 1. Show the architecture (2 min)
Open `docs/architecture.png`. Walk left to right: developer → pipeline (build + scans → dev →
approval → prod) → runtime → monitoring. Point at the KMS key that encrypts data, secret, topic and logs.
Say why there is no VPC (README "Why no VPC"): the managed services are already multi-AZ, there are
no private resources to reach, and a NAT gateway would cost about $35/month for nothing.

## 2. Show that everything is code (2 min)
Open `template.yaml` and point to: the `Mappings` section (dev vs prod settings), the `AppKey`
KMS key and its key policy, `AutoPublishAlias: live`, the `DeploymentPreference` (canary + alarms +
hook), the two IAM policies, and the alarms using the `ExecutedVersion` dimension.
Open `pipeline/pipeline.yaml` and show the five stages: Source, Build, Deploy-Dev, Approval, Deploy-Prod.

## 3. Show the security gate (1 min)
Open the latest CodeBuild log: `bandit` reports no issues and `checkov` reports 0 failed checks.
(Plan B: run the gate in the terminal, `cfn-lint template.yaml pipeline/pipeline.yaml && bandit -r src
&& checkov -f template.yaml -f pipeline/pipeline.yaml --framework cloudformation && python -m pytest -q`.)
Open `template.yaml` and explain one per-resource skip (`Metadata: checkov: skip:` on a function), for example why there is no DLQ (synchronous API).

## 4. A good release, dev then prod (6 min)
Dev and prod already run the CRUD release `1.1.0` (create, read, **update and delete**). The good
release is a version bump on top of it.
1. Change `APP_VERSION` in `src/events/app.py` to `1.2.0` on a feature branch, open a PR, merge.
2. In a second terminal: `./scripts/traffic.sh dev 600`
3. Show the pipeline: Source → Build (open the test report) → Deploy-Dev.
   (Plan B: `git checkout main && git pull && ./scripts/deploy-stage.sh dev` and talk through the gate output.)
4. Open CodeDeploy > Deployments: show "10% traffic shifted" for the dev deployment group, then after 5 minutes "100%".
   Take the `canary-10-percent.png` / `canary-100-percent.png` screenshots (docs/evidence/README.md).
5. `./scripts/smoke.sh dev`: `/health` shows `1.2.0`, and the PUT/DELETE steps work.
6. Run the API test collection against dev, which is what the approver checks before approving:
   ```bash
   # API_URL and ADMIN_TOKEN as in README section 5, "API tests (Postman / newman)"
   npx newman run postman/college-events-api.postman_collection.json \
     -e postman/dev.postman_environment.json \
     --env-var baseUrl="$API_URL" --env-var adminToken="$ADMIN_TOKEN" \
     --reporters cli,junit --reporter-junit-export docs/evidence/newman-dev.xml
   ```
   Show the summary: 16 requests, 34 assertions, 0 failed, including the 401/400/404 cases.
7. The pipeline now waits at **Approval**. Click *Review* → *Approve*.
   (Plan B: you are the approver. Say so, then run `./scripts/deploy-stage.sh prod`.)
8. Deploy-Prod runs the same canary on `college-events-api-prod`.
   (If time is short, show a previous run's history instead of waiting another 5 minutes.)
9. `./scripts/collect-evidence.sh` saves the CodeDeploy deployments as JSON in `docs/evidence/`.

## 5. A bad release: rolled back in dev, never reaches prod (5 min)
1. Prepare it before the demo:
   ```bash
   git checkout -b demo/buggy-release
   # in src/events/app.py set: APP_VERSION = "1.3.0-buggy" and SIMULATE_FAILURE = True
   git commit -am "feat: release 1.3.0 (contains a deliberate bug for the rollback demo)"
   ```
2. Keep `./scripts/traffic.sh dev` running. Merge the branch into `main` and push.
   (Plan B: run `./scripts/deploy-stage.sh dev` on the `demo/buggy-release` branch. The gate passes
   and the deploy starts; when the canary fails, the script exits with an error.)
3. Build passes (the bug is in behaviour, not in code style or security). Deploy-Dev starts.
4. The pre-traffic hook **passes** (it only checks `/health`, which still works).
5. 10% of `GET /events` requests in dev now fail. The traffic script shows errors.
6. Within about one minute the dev `ReadNewVersionErrorsAlarm` goes to ALARM. CodeDeploy shows
   **"Deployment failed — rolled back"**, CloudFormation rolls the dev stack back, and you receive the SNS email.
7. The **Deploy-Dev stage turns red and the pipeline stops**. Approval and Deploy-Prod never run.
8. `curl <dev ApiUrl>/health` is back to `1.2.0`, errors in the traffic script stop, and
   `./scripts/smoke.sh prod` still shows `1.2.0`: **prod users never saw the bug.**
   Run `./scripts/collect-evidence.sh` and keep the failed deployment JSON and the alarm history
   (docs/evidence/README.md, "Rollback").
9. Fix it properly: `git revert <buggy commit>` and push, which shows the pipeline going green again.

Explain the three safety nets: the hook catches a version that is completely broken before any user
sees it; the alarm catches bugs that only appear under real traffic and limits the impact to 10% of
dev traffic; and the dev stage plus manual approval keeps prod away from anything that failed in dev.

Be precise about the claim: "never reaches prod" holds only because `traffic.sh dev` is running
during the 5-minute canary. The hook only checks `/health`, and the alarms use
`TreatMissingData: notBreaching`, so a canary with no traffic sees no errors and passes. Without
dev traffic this buggy release would reach the Approval stage, and only the human check would stop it.

## 6. Monitoring, security and cost (2 min)
- Dashboard (`college-events-api-dev-dashboard`): point at the spike in errors and the alarm widget.
- Logs: open the read function's log group, show a structured JSON log line and that the log group
  is encrypted with the stack's KMS key (`KMS key ID` column).
- KMS: open the key `alias/college-events-api-dev`: rotation enabled, key policy statements.
- IAM: show the read function role has only DynamoDB read actions and `kms:Decrypt` via DynamoDB.
- Secrets: show the secret in Secrets Manager (encryption key = the stack's key) and that the repo has
  no keys (`git grep -i "AKIA"` returns nothing).
- Cost: show the Budget alert and `docs/cost-estimate.md`.

## After the evaluation
Run `./scripts/cleanup.sh all` and take a screenshot of its output as clean-up evidence.
The KMS keys and the secrets show as "pending deletion" for 7 days; that is expected.
