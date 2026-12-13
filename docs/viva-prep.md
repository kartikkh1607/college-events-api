# Viva preparation

Short answers you should be able to give in your own words.

## Design

**Why serverless instead of EC2 behind a load balancer?**
The workload is a small API with spiky traffic (busy during fest registrations, idle otherwise).
Lambda scales per request and costs nothing when idle. API Gateway, Lambda and DynamoDB are
multi-AZ by default, so I get high availability without managing subnets, instances or patching.

**Where are the Availability Zones in your design?**
AWS runs these managed services across multiple AZs in the region. If one AZ fails, requests are
served from the others automatically. That is why there is no VPC in the diagram.

**Why no VPC? Isn't a VPC more secure?**
A VPC isolates network traffic to private resources. This API has no private resources: Lambda
talks to DynamoDB and Secrets Manager over TLS on AWS endpoints, authorised by IAM. Putting Lambda
in a VPC would need subnets in two AZs and a NAT gateway (about $35/month each) or VPC endpoints,
and would add no protection, because nothing can connect *into* a Lambda function anyway. Security
comes from least-privilege IAM, KMS encryption and TLS. I would add a VPC if the API had to reach
RDS or an on-premises network.

**Why HTTP API and not REST API?**
HTTP API is cheaper and has lower latency, and it supports what I need: Lambda proxy, throttling
and access logs. REST API adds features I do not use, such as usage plans and request validation models.

**Why two Lambda functions instead of one?**
Least privilege. The read function's role can only read the table. Even if it had a bug or was
compromised, it could not modify data.

**Why DynamoDB and not RDS?**
Simple key-value access by `id`, no joins, serverless pricing, multi-AZ by default, no connections
to manage from Lambda.

## The CRUD routes

**Why is `PUT /events/{id}` a full replace and not a PATCH?**
PUT means "this is the new state of the resource", so the body goes through exactly the same
`validate_event()` as POST, and a field left out gets its default again (`venue` → `TBA`,
`capacity` → `100`). One validation path for create and update means fewer bugs and fewer tests.
PATCH would need different rules (every field optional, but each one still checked), and the
portal's edit form always sends the whole event anyway. PUT is also idempotent: sending the
same request twice leaves the same result. `id` and `created_at` are never changed, and
`updated_at` records the edit.

**Why a condition expression on update and delete?**
DynamoDB's `UpdateItem` is an "upsert": on a key that does not exist it quietly *creates* an item.
Without a condition, `PUT /events/typo` would create a half-empty event with no `created_at`.
`ConditionExpression="attribute_exists(id)"` makes DynamoDB check and write in one atomic step, and
reject the write with `ConditionalCheckFailedException`, which I return as `404 Event not found`.
For DELETE, DynamoDB reports success even for a missing key, so the same condition is what lets the
API return an honest `404` instead of `204`. Doing a `GetItem` first would cost an extra read, need
read permission on the write function, and leave a race between the check and the write.

**Why add `dynamodb:DeleteItem` explicitly instead of using SAM's `DynamoDBCrudPolicy`?**
SAM's `DynamoDBWritePolicy` grants `PutItem`, `UpdateItem` and `BatchWriteItem`, but not
`DeleteItem`, so DELETE would pass the unit tests (they use a fake table) and then fail with
AccessDenied in AWS. `DynamoDBCrudPolicy` would fix that, but it also grants `GetItem`, `Query`,
`Scan` and more, so the write function could read the whole table, which it never needs. One
extra statement with `dynamodb:DeleteItem` on this table's ARN keeps the least-privilege split:
the read function only reads, and the write function only writes and deletes.

## CI/CD and deployment

**Explain your pipeline.**
Push to `main` → **GitHub Actions** lints the templates, runs bandit and checkov, runs the unit
tests, and packages the app (`sam package`) → it uploads `artifact.zip` to a versioned S3 source
bucket → an **EventBridge** rule on that upload starts **CodePipeline** → **Deploy-Dev** updates
`college-events-api-dev` (CodeDeploy canary) → **Manual Approval** → **Deploy-Prod** updates
`college-events-api-prod` with the same package and the same canary.

**Why GitHub Actions for the build, and not CodeBuild?**
CodeBuild cannot start in this account: new accounts get a concurrent-build quota of 0, every build
failed with `AccountLimitExceededException`, and the increase request is still with AWS Support
(evidence in `docs/evidence/codebuild-quota-error.txt`). CodePipeline's Commands action also runs on
CodeBuild capacity, so it was blocked too. UC06 asks for CodePipeline and CodeDeploy, and both are
still used for every deployment: only the *build* moved. The gate is identical to `buildspec.yml`
(same tools, same checkov version), and the CodeBuild project stays in the template, unused, so the
Build stage can return when the quota is raised. It is also a common real-world split: the build
runs where the code lives, and deployment stays inside the AWS account.

**How does GitHub Actions get into AWS without access keys? (OIDC)**
GitHub issues each job a short-lived signed token (a JWT). The pipeline stack registers GitHub as an
**OIDC identity provider** in IAM, and the role `GitHubActionsReleaseRole` trusts that provider only
when two claims match: `aud` must be `sts.amazonaws.com`, and `sub` must be
`repo:kartikkh1607@180724385/college-events-api@1488173232:ref:refs/heads/main`. That subject
contains the owner ID and the repository ID, GitHub's immutable format for repositories created
after July 2026, so even a deleted and re-created repository with the same name cannot assume the
role, and neither can another branch or a pull request. The job calls `AssumeRoleWithWebIdentity` and
gets credentials that expire within an hour. Nothing long-lived is stored in GitHub, so nothing can leak.
The role can only upload `artifact.zip` and the packaged code under `sam/*`. It cannot deploy anything
itself: CloudFormation runs as the pipeline's separate deploy role.

**Why S3 + EventBridge between GitHub and CodePipeline?**
The S3 source action takes a versioned object as the pipeline input, so every execution records the
exact artifact version it deployed. That is the same `packaged.yaml` for dev and prod, built once.
EventBridge starts the pipeline as soon as the object is written, instead of polling. The bucket is
encrypted with the pipeline's KMS key; only the release role can write and only the pipeline can read.

**Why have dev and prod if you already have a canary?**
The canary limits the impact to 10% of users, but they are still real users. Dev takes that hit first,
on a separate stack with its own data, key and alarms. If dev rolls back, the pipeline stops and prod
never sees the change. The approval adds a human check (smoke test, dashboard) before prod.

**How do dev and prod differ?**
Same template, different `Environment` parameter. The `Mappings` section gives prod higher API
throttling (50 vs 10 rps) and longer log retention (30 vs 7 days). Each
stack has its own table, secret, KMS key, alarms and dashboard.

**Prod data is deleted with the stack. Isn't that dangerous?**
Yes, and it is deliberate for coursework: the key has `DeletionPolicy: Delete` and the table and
secret use the default (Delete), so the clean-up script removes everything and nothing keeps costing
money. A real system would use `DeletionPolicy: Retain` (and `UpdateReplacePolicy: Retain`) on the
prod table, secret and key, so a deleted or replaced stack cannot destroy data or its key.

**What happens to the buggy release in your demo?**
It is deployed to dev, the alarm fires during the dev canary, CodeDeploy rolls dev back, the
Deploy-Dev stage fails and the pipeline stops before the approval. Prod keeps running the previous
version. This depends on traffic in dev during the 5-minute canary (`./scripts/traffic.sh dev`):
the hook only checks `/health`, and with `TreatMissingData: notBreaching` a canary that receives no
requests records no errors and passes. Then the manual approval is the only remaining check.

**What security checks run in the build?**
`bandit -r src` scans the Python code (for example for hard-coded passwords, `eval`, unsafe
subprocess calls). `checkov` scans both CloudFormation templates against AWS best-practice policies
(encryption, logging, IAM wildcards). Either one failing stops the pipeline. Checks I deliberately
accept are skipped on the specific resource (`Metadata: checkov: skip:`), each with a written reason;
there is no repo-wide skip list, so the same issue on a new resource still fails the build.

**What exactly is a canary release here?**
SAM publishes a new Lambda version and points the `live` alias at both versions with weights:
90% old, 10% new for 5 minutes. If no alarm fires, the alias moves to 100% new.

**How does the rollback work?**
The deployment group lists two CloudWatch alarms. They measure `Errors` only for the new version
using the `ExecutedVersion` dimension. If an alarm enters ALARM during the canary, CodeDeploy stops,
moves the alias back to 100% old, and CloudFormation rolls back the stack update.

**Canary vs blue-green vs rolling?**
- Blue-green: two full environments, switch all traffic at once (fast rollback, double resources).
- Rolling: replace instances in batches (no extra capacity, slower rollback, mixed versions).
- Canary: a small percentage first, then everyone. It limits the blast radius and suits Lambda because
  traffic weights on an alias cost nothing extra.

**What does the pre-traffic hook do?**
Before any user traffic shifts, CodeDeploy invokes a hook function that calls the new version's
`/health`. If it fails, the deployment stops with 0% of users affected. Its name must start with
`CodeDeployHook_` because the CodeDeploy service role is only allowed to invoke such functions.

**Why did the buggy release pass the hook?**
On purpose: the bug only affects `GET /events`. It shows that a hook catches obvious breakage while
the alarm catches bugs that appear only with real traffic.

**How are artifacts versioned?**
Every deployment creates a numbered Lambda version. Packaged templates are stored in S3 under the
commit SHA, so each release maps to a commit.

## Infrastructure as Code

**SAM vs CloudFormation vs Terraform?**
SAM is a CloudFormation extension (a transform) with shortcuts for serverless resources, for
example `AutoPublishAlias` and `DeploymentPreference`, which would take dozens of lines in raw
CloudFormation. Terraform is multi-cloud and keeps its own state file. CloudFormation keeps state in the
service, so no remote-state setup is needed.

**What does `CAPABILITY_AUTO_EXPAND` mean?**
It allows CloudFormation to process macros and transforms such as `AWS::Serverless-2016-10-31`.
`CAPABILITY_IAM` acknowledges that the stack creates IAM roles.

**What was created manually?**
Nothing in AWS. The OIDC provider and roles are in the pipeline stack, and `deploy-pipeline.sh` sets
the three GitHub repository variables (role ARN, bucket names) from the stack outputs. The only
manual step is confirming the SNS email.

## Security

**How do you avoid hard-coded credentials?**
GitHub Actions authenticates with OIDC (short-lived credentials), so no tokens or AWS keys are in the
repo or in GitHub secrets. The role ARN is a repository variable, not in the code. The admin token
is generated inside Secrets Manager by CloudFormation and read at runtime by the write function only.

**Why `hmac.compare_digest` for the token?**
It compares in constant time, so an attacker cannot guess the token character by character from
response timing.

**Is the CloudFormation deploy role least privilege?**
Much closer now. There are no `service:*` grants: each service gets the specific create, update,
delete and describe actions CloudFormation calls, scoped to resources named
`college-events-api-dev-*` or `-prod-*`. IAM changes are limited to those stacks' roles, and those roles
can only be passed to Lambda and CodeDeploy. The role has no IAM access to existing KMS keys: each
app key's own key policy grants it the key actions by ARN, and an explicit deny keeps it off the
pipeline's key. A few calls (for example `logs:CreateLogDelivery` for API access logs)
do not support resource-level permissions, so they stay on `Resource: "*"` in their own,
commented statements. checkov's IAM checks (`CKV_AWS_108`–`111`) now pass without any skip.

**Could the deploy role be used to escalate privileges?**
Partly closed. `iam:AttachRolePolicy` has an `iam:PolicyARN` condition, so it can attach only the
three managed policies SAM uses: `AWSLambdaBasicExecutionRole`, `AWSXrayWriteOnlyAccess` and
`AWSCodeDeployRoleForLambda`, never `AdministratorAccess`. The known limitation is
`iam:PutRolePolicy`: SAM writes each function's permissions as an inline policy, and IAM cannot
restrict what an inline policy says. Someone who can change the template on `main` could give an app
role more access. The fix is a **permissions boundary**: allow role creation only when a fixed
boundary policy is attached (`iam:PermissionsBoundary` condition). The boundary is the upper limit
for the role, so even a broad inline policy cannot go beyond this stack's own resources. I did not add
one to keep the template simple; until then, changes to `main` should go through a reviewed pull request.

**Encryption?**
In transit: HTTPS only (API Gateway), and the artifact bucket denies non-TLS requests.
At rest: one **customer-managed KMS key per stack** encrypts DynamoDB, the Secrets Manager secret,
the SNS topic and all CloudWatch log groups. The S3 artifact bucket uses SSE-S3.

**Why a customer-managed key instead of the AWS-managed defaults?**
I control the key policy (who can use it), rotation is on, every use is logged in CloudTrail, and
deleting the key would make the data unreadable (crypto-shredding). It costs about $1 per key per
month. The key has a 7-day deletion window so a mistake can be undone.

**What is in the key policy?**
1. The account root, so IAM policies can grant use of the key. The Lambda roles get only `kms:Decrypt`
   and `kms:DescribeKey`, and only through DynamoDB or Secrets Manager (`kms:ViaService`).
2. CloudWatch Logs (`logs.ap-south-1.amazonaws.com`), with an encryption-context condition so it
   can use the key only for this stack's log groups.
3. CloudWatch (`cloudwatch.amazonaws.com`), so alarms can publish to the encrypted SNS topic, limited
   to alarms in this account by an `aws:SourceAccount` condition (confused-deputy protection).
   Without this, alarm emails would silently stop.
4. The pipeline's CloudFormation deploy role (ARN passed in as `DeployRoleArn`), with only the actions
   CloudFormation needs on this key. I first used an IAM statement conditioned on the key's
   `Project` tag, but tag changes can take up to 5 minutes to affect KMS authorization, so the first
   deploy could fail with AccessDenied. A key-policy grant applies immediately and only to this key.
   For a local `sam deploy` the parameter is empty and the statement is left out.

**Which checkov findings did you skip and why?**
- Lambda DLQ (`CKV_AWS_116`): the functions are invoked synchronously by API Gateway. The caller
  gets the error directly; a DLQ only applies to asynchronous invocations.
- Lambda in VPC (`CKV_AWS_117`): no private resources (see "Why no VPC").
- Lambda environment-variable encryption with a CMK (`CKV_AWS_173`): the variables hold only a table
  name, an environment name and a secret *ARN*, no secret values. Lambda already encrypts them at rest.
- Artifact bucket access logging and versioning (`CKV_AWS_18`, `CKV_AWS_21`): the bucket holds
  short-lived build outputs, stored under the commit SHA and deleted after 14 days. CloudTrail already
  records who changed the bucket.

**Can the pipeline's deploy role escalate privileges?**
Yes, in one way, and I document it (README section 7, *Known limitations*). The deploy role must be
able to call `iam:PutRolePolicy` on the app's roles, because SAM writes function permissions as inline
policies, and IAM cannot restrict what an inline policy contains. So a malicious template change could
give a Lambda role admin rights. The fix is a permissions boundary: a fixed managed policy that caps
what app roles can ever do. The deploy role may create or change roles only if they carry that boundary
(`iam:PermissionsBoundary` condition), may not remove or swap it, and may not edit the boundary policy
itself. I did not merge it before the evaluation because a wrong boundary only fails at deploy time,
and I could not run the pipeline end to end to prove it. Until then, the mitigation is reviewed pull
requests into `main` and a deploy role that can only touch roles with the app's name prefix.

## Monitoring

**What do you monitor?**
API request count, 4xx, 5xx and p95 latency; Lambda errors and invocations; DynamoDB capacity.
Four alarms per stack send email through an encrypted SNS topic, and two of them drive automatic
rollback. Each environment has its own dashboard.

**Why `TreatMissingData: notBreaching`?**
With no traffic there are no data points. Without this setting the alarm could stay in
INSUFFICIENT_DATA or fire falsely. The trade-off: a canary that gets no traffic also passes, because
"no data" counts as healthy. So "a buggy release never reaches prod" is only true when dev has
traffic during the canary. The demo runs `traffic.sh dev` for that reason; a real system would run
synthetic traffic (for example CloudWatch Synthetics canaries) against dev on every deployment.

## Cost

**What would this cost in production?**
It scales with requests. At about 1 million requests per month the API, Lambda and DynamoDB together
cost only a few dollars, because nothing runs while idle. The fixed costs are small: KMS about $1 per
key per month, Secrets Manager $0.40 per secret, alarms $0.10 each.

**Why no reserved concurrency? checkov asks for it.**
Reserved concurrency would cap how many copies of each function run at once. But my account's
Lambda concurrency limit is 10, and AWS always keeps 10 unreserved, so nothing can be reserved:
the deploy would fail. Instead, API Gateway throttling per environment (dev 10 rps, prod 50 rps)
caps the load before it reaches Lambda; extra requests get HTTP 429. I skipped `CKV_AWS_115`
on each function's `Metadata` with that reason. With a higher quota I would add reservations back.

## SAA-C03 style quick checks

- Lambda maximum timeout: 15 minutes (this project uses 5 seconds).
- DynamoDB on-demand vs provisioned: on-demand for unpredictable traffic, provisioned with auto scaling for steady traffic.
- Lambda in a VPC: only needed to reach private resources such as RDS. It would then need a NAT gateway or VPC endpoints for AWS APIs.
- KMS automatic rotation for customer-managed keys: yearly by default; old key material is kept so old data still decrypts.
- KMS key deletion: always scheduled, with a waiting period of 7–30 days (this project uses 7).
- Lambda DLQ / on-failure destinations: only for asynchronous invocations (S3, SNS, EventBridge), not for API Gateway calls.
- API Gateway throttling returns HTTP 429.
- CloudWatch standard metrics have 1-minute resolution; high-resolution custom metrics go down to 1 second.
