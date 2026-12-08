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

**Why HTTP API and not REST API?**
HTTP API is cheaper and has lower latency, and it supports what I need: Lambda proxy, throttling
and access logs. REST API adds features I do not use, such as usage plans and request validation models.

**Why two Lambda functions instead of one?**
Least privilege. The read function's role can only read the table. Even if it had a bug or was
compromised, it could not modify data.

**Why DynamoDB and not RDS?**
Simple key-value access by `id`, no joins, serverless pricing, multi-AZ by default, no connections
to manage from Lambda.

## CI/CD and deployment

**Explain your pipeline.**
Push to `main` → CodePipeline pulls the code through a CodeConnections GitHub connection → CodeBuild
lints templates, runs unit tests and packages the app into S3 → the CloudFormation action updates the
stack → CodeDeploy performs the canary release.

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
Only approving the GitHub connection, which AWS requires a human to do, and confirming the SNS email.

## Security

**How do you avoid hard-coded credentials?**
GitHub uses a CodeConnections connection, so no tokens or AWS keys are in the repo. The admin token
is generated inside Secrets Manager by CloudFormation and read at runtime by the write function only.

**Why `hmac.compare_digest` for the token?**
It compares in constant time, so an attacker cannot guess the token character by character from
response timing.

**Is the CloudFormation deploy role least privilege?**
It is limited to the services the stack needs and can only manage IAM roles whose names start with
the app stack name. A production setup would narrow the service actions further. I accepted this
trade-off to keep the pipeline maintainable.

**Encryption?**
In transit: HTTPS only (API Gateway), and the artifact bucket denies non-TLS requests.
At rest: DynamoDB with KMS, S3 with SSE, and Secrets Manager with KMS.

## Monitoring

**What do you monitor?**
API request count, 4xx, 5xx and p95 latency; Lambda errors and invocations; DynamoDB capacity.
Four alarms send email through SNS, and two of them drive automatic rollback.

**Why `TreatMissingData: notBreaching`?**
With no traffic there are no data points. Without this setting the alarm could stay in
INSUFFICIENT_DATA or fire falsely.

## Cost

**What would this cost in production?**
It scales with requests. At about 1 million requests per month the API, Lambda and DynamoDB together
cost only a few dollars, because nothing runs while idle.

## SAA-C03 style quick checks

- Lambda maximum timeout: 15 minutes (this project uses 5 seconds).
- DynamoDB on-demand vs provisioned: on-demand for unpredictable traffic, provisioned with auto scaling for steady traffic.
- Lambda in a VPC: only needed to reach private resources such as RDS. It would then need a NAT gateway or VPC endpoints for AWS APIs.
- API Gateway throttling returns HTTP 429.
- CloudWatch standard metrics have 1-minute resolution; high-resolution custom metrics go down to 1 second.
