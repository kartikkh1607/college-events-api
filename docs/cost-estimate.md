# Cost estimate

Region: ap-south-1 (Mumbai). Assumed usage for the project period (about one month):
around 20 pipeline runs and fewer than 50,000 API requests, with **two application stacks**
(dev and prod) and one pipeline stack.

**AWS Pricing Calculator estimate (Mumbai): $4.80/month, $0 upfront.** The export is in
[evidence/pricing-calculator.pdf](evidence/pricing-calculator.pdf): KMS 3 keys $3.03, CloudWatch $0.87,
Secrets Manager $0.85, API Gateway HTTP API $0.05, and Lambda, DynamoDB and SNS $0.00.
CodePipeline, CodeBuild, S3 and X-Ray are not in the export, because at this usage they stay within
the Free Tier.

| Service | Pricing model | Expected usage | Expected cost |
|---|---|---|---|
| API Gateway HTTP API | per million requests | < 50,000 requests | ≈ $0.05 or less |
| Lambda | per request + GB-second | < 100,000 invocations, 128 MB | Free Tier |
| DynamoDB on-demand | per read/write request + storage | a few thousand requests, < 1 MB | ≈ $0.01 |
| Secrets Manager | per secret per month | 2 secrets (dev + prod) | ≈ $0.80 / month |
| CloudWatch alarms | per alarm per month | 8 standard alarms (4 per stack) | ≈ $0.80 / month |
| CloudWatch dashboard | first 3 dashboards free | 2 dashboards | Free |
| CloudWatch Logs | per GB ingested/stored | < 0.1 GB, 7-day (dev) / 30-day (prod) retention | ≈ $0.05 |
| X-Ray | per trace | < 100,000 traces | Free Tier |
| CodePipeline V2 | per action-minute | ~20 runs × ~8 min | Free Tier / ≈ $0.30 |
| CodeBuild | per build minute (small) | ~20 builds × 3 min | Free Tier / ≈ $0.30 |
| S3 artifacts | storage + requests | < 50 MB, expire after 14 days | ≈ $0.01 |
| KMS | ≈ $1 per customer-managed key per month (prorated hourly) + $0.03 per 10,000 requests | 3 keys (dev, prod, pipeline); requests mostly within the 20,000/month free tier | ≈ $3 / month |
| Manual approval action | part of CodePipeline V2 action-minutes | 1 per run | included above |
| **Total** | | | **roughly $5–6 for a one-month project** |

The KMS keys are the largest fixed cost. After `cleanup.sh all` they are scheduled for deletion
with a 7-day waiting period. AWS does not charge for a key that is pending deletion.

A NAT gateway (needed if the Lambdas were placed in a VPC) would cost about $35/month on its own
in ap-south-1. See "Why no VPC" in the README.

## Cost controls in place
- Everything is pay-per-request. There are no EC2 instances, load balancers or NAT gateways that charge by the hour.
- Lambda uses arm64 (cheaper per GB-second than x86) at 128 MB.
- Log retention is 7 days in dev and 30 days in prod (set in the template's `Mappings`), and pipeline artifacts expire after 14 days.
- API Gateway throttling (dev 10 rps, prod 50 rps) caps how many requests reach Lambda, which limits runaway cost.
- Dev and prod come from one template, so the second environment adds only small fixed costs (KMS key, secret, alarms).
- All resources carry `Project`, `UseCase` and `Environment` tags for cost tracking.
- An AWS Budget alert is set before deployment.
- `scripts/cleanup.sh all` deletes every resource after the final demo and prints evidence.
