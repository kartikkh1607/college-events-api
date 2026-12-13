# Live demo runbook (about 18 minutes)

> **Run every command in Git Bash, not PowerShell.** The scripts are bash (`./scripts/*.sh`) and
> the steps use `sed`, `curl` and bash syntax that PowerShell does not understand.

Keep four windows open: a terminal, the GitHub **Actions** tab, the CodePipeline page, and the
CloudWatch dashboard of the **dev** stack. Record the screen as a backup in case the internet fails during the evaluation.

## Before the evaluator arrives
- The pipeline stack and **both** application stacks (`college-events-api-dev`, `college-events-api-prod`)
  are deployed and both run **1.2.1** (`curl <dev ApiUrl>/health`, `curl <prod ApiUrl>/health`).
  The last pipeline run (`c04846c0`, release 1.2.1) is green through Deploy-Prod, and **nothing is
  waiting at Approval**. A run waiting at Approval blocks every newer release, so reject or approve it first.
- Releases in this demo: **1.2.2** = the good release (step 4); **1.3.0-buggy** = the rollback demo (step 5).
- Both SNS email subscriptions (dev and prod) are confirmed, or the rollback email in step 5 never arrives.
- `./scripts/smoke.sh dev` and `./scripts/smoke.sh prod` work. They cover the full CRUD cycle:
  create, list, get, **update (PUT)**, **delete (204)** and get-after-delete (404).
- The local branch `demo/buggy-release` exists: one commit on top of 1.2.1 that sets
  `APP_VERSION = "1.3.0-buggy"` and `SIMULATE_FAILURE = True`. It is **local only**: it is merged into
  `main` only during step 5, and reverted right after.
- **How releases flow now:** push to `main` → GitHub Actions (gate + `sam package`) → `artifact.zip`
  in the S3 source bucket → EventBridge → CodePipeline (Deploy-Dev → Approval → Deploy-Prod).
  CodeBuild is not used: the account's CodeBuild quota is 0 (README section 6, *Pipeline status*).
  Say this openly; it is documented with evidence, and it is a real-world situation.
- **Plan B** if GitHub Actions or the pipeline is unavailable: `./scripts/deploy-stage.sh dev|prod`
  runs the same gate and the same deploy, as the pipeline's deploy role; the CodeDeploy canary and
  rollback behave exactly the same. The tools are in the repo's `.venv`
  (`source .venv/Scripts/activate` in Git Bash).

## 1. Show the architecture (2 min)
Open `docs/architecture.png`. Walk left to right: developer → GitHub Actions (build + scans,
OIDC into AWS) → S3 → EventBridge → CodePipeline (dev → approval → prod) → runtime → monitoring. Point at the KMS key that encrypts data, secret, topic and logs.
Say why there is no VPC (README "Why no VPC"): the managed services are already multi-AZ, there are
no private resources to reach, and a NAT gateway would cost about $35/month for nothing.

## 2. Show that everything is code (2 min)
Open `template.yaml` and point to: the `Mappings` section (dev vs prod settings), the `AppKey`
KMS key and its key policy, `AutoPublishAlias: live`, the `DeploymentPreference` (canary + alarms +
hook), the two IAM policies, and the alarms using the `ExecutedVersion` dimension.
Open `pipeline/pipeline.yaml` and show: the four stages (Source from S3, Deploy-Dev, Approval,
Deploy-Prod), the `GitHubOidcProvider` and the `GitHubActionsReleaseRole` trust policy (`aud` and the
immutable `sub` with owner and repository IDs), the versioned `SourceBucket` and the
`ReleaseUploadedRule` EventBridge rule. Open `.github/workflows/release.yml`: the same gate as `buildspec.yml`.

## 3. Show the security gate (1 min)
Open the latest GitHub Actions run: `cfn-lint` clean, `bandit` no issues, `checkov` 0 failed, unit tests
passed (the `unit-test-report` artifact), and the *Show the OIDC token claims* step (no key, just a
short-lived token). Pull requests run the same gate without any AWS access.
(Plan B: run the gate in the terminal, `cfn-lint template.yaml pipeline/pipeline.yaml && bandit -r src
&& checkov -f template.yaml -f pipeline/pipeline.yaml --framework cloudformation && python -m pytest -q`.)
Open `template.yaml` and explain one per-resource skip (`Metadata: checkov: skip:` on a function), for example why there is no DLQ (synchronous API).

## 4. A good release 1.2.2, dev then prod (6 min)
Release path: **push → GitHub Actions → S3 → EventBridge → CodePipeline** (no manual deploy).
1. On a feature branch, change `APP_VERSION` in `src/events/app.py` from `1.2.1` to **`1.2.2`**,
   commit (`feat(api): release 1.2.2`), push, open a PR (show the gate running on the PR, with no AWS
   access), and merge it. The merge to `main` is the push that starts the release.
2. In a second terminal: `./scripts/traffic.sh dev 600`
3. Show the flow: the **Actions** run on `main` (gate → package → *Publish artifact.zip*), then
   CodePipeline starting by itself (trigger *CloudWatchEvent*, i.e. EventBridge): Source → Deploy-Dev.
   (Plan B: `git checkout main && git pull && ./scripts/deploy-stage.sh dev` and talk through the gate output.)
4. Open CodeDeploy > Deployments: show "10% traffic shifted" for the dev deployment group, then after 5 minutes "100%".
   Take the `canary-10-percent.png` / `canary-100-percent.png` screenshots (docs/evidence/README.md).
5. `./scripts/smoke.sh dev`: `/health` shows `1.2.2`, and the PUT/DELETE steps work.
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
8. Deploy-Prod runs the same canary on `college-events-api-prod`; afterwards prod `/health` shows `1.2.2`.
   (If time is short, show a previous run's history instead of waiting another 5 minutes.)
9. `./scripts/collect-evidence.sh` saves the CodeDeploy deployments as JSON in `docs/evidence/`.

## 5. A bad release: rolled back in dev, never reaches prod (5 min)
`demo/buggy-release` is merged **only** for this live rollback, and reverted right after (step 9).
1. Refresh the branch on top of 1.2.2. It was prepared on top of 1.2.1, so merging it unchanged
   would conflict on the `APP_VERSION` line. This rebuilds the same one-commit change from the new `main`:
   ```bash
   git checkout main && git pull
   git checkout -B demo/buggy-release main
   sed -i -e 's/^APP_VERSION = .*/APP_VERSION = "1.3.0-buggy"/' -e 's/^SIMULATE_FAILURE = False/SIMULATE_FAILURE = True/' src/events/app.py
   git diff          # exactly two lines change
   git commit -am "feat: release 1.3.0 (contains a deliberate bug for the rollback demo)"
   ```
2. Keep `./scripts/traffic.sh dev` running. Push the branch, open a PR, and merge it into `main`.
   (Plan B: run `./scripts/deploy-stage.sh dev` on the `demo/buggy-release` branch without merging.
   The gate passes and the deploy starts; when the canary fails, the script exits with an error.)
3. The GitHub Actions gate passes (the bug is in behaviour, not in code style or security), the
   artifact is published, and EventBridge starts the pipeline. Deploy-Dev starts.
4. The pre-traffic hook **passes** (it only checks `/health`, which still works).
5. 10% of `GET /events` requests in dev now fail. The traffic script shows errors.
6. Within about one minute the dev `ReadNewVersionErrorsAlarm` goes to ALARM. CodeDeploy shows
   **"Deployment failed — rolled back"**, CloudFormation rolls the dev stack back, and you receive the SNS email.
7. The **Deploy-Dev stage turns red and the pipeline stops**. Approval and Deploy-Prod never run.
8. `curl <dev ApiUrl>/health` is back to `1.2.2`, errors in the traffic script stop,
   and `./scripts/smoke.sh prod` still shows `1.2.2`: **prod users never saw the bug.**
   Screenshot the SNS alarm email (`docs/evidence/screenshots/sns-alarm-email.png`).
   Run `./scripts/collect-evidence.sh` and keep the failed deployment JSON and the alarm history
   (docs/evidence/README.md, "Rollback").
9. Fix it properly: revert the merge on `main`. It is a merge commit, so `git revert` needs `-m 1`:
   ```bash
   git checkout main && git pull
   git checkout -b revert/buggy-release
   git revert -m 1 --no-edit <merge commit of the buggy PR>   # git log --oneline -3 shows it
   git push -u origin revert/buggy-release   # then open a PR and merge it
   ```
   Actions and the pipeline run again with the reverted code (= 1.2.2) and Deploy-Dev goes green.
   That run then **waits at Approval**. Prod already runs 1.2.2, so **reject** it ("nothing new for
   prod"); otherwise it blocks the next release.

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
- Cost: show `docs/cost-estimate.md` and the Pricing Calculator export (`docs/evidence/pricing-calculator.pdf`, $4.80/month).

## After the evaluation
Run `./scripts/cleanup.sh all` and take a screenshot of its output as clean-up evidence.
The KMS keys and the secrets show as "pending deletion" for 7 days; that is expected.
