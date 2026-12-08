# Cost estimate

Region: ap-south-1 (Mumbai). Assumed usage for the project period (about one month):
around 20 pipeline runs and fewer than 50,000 API requests.

Prices change. Before submitting, confirm these figures in the
[AWS Pricing Calculator](https://calculator.aws/) and attach the calculator export or screenshot.

| Service | Pricing model | Expected usage | Expected cost |
|---|---|---|---|
| API Gateway HTTP API | per million requests | < 50,000 requests | ≈ $0.05 or less |
| Lambda | per request + GB-second | < 100,000 invocations, 128 MB | Free Tier |
| DynamoDB on-demand | per read/write request + storage | a few thousand requests, < 1 MB | ≈ $0.01 |
| Secrets Manager | per secret per month | 1 secret | ≈ $0.40 / month |
| CloudWatch alarms | per alarm per month | 4 standard alarms | ≈ $0.40 / month |
| CloudWatch dashboard | first 3 dashboards free | 1 dashboard | Free |
| CloudWatch Logs | per GB ingested/stored | < 0.1 GB, 7-day retention | ≈ $0.05 |
| X-Ray | per trace | < 100,000 traces | Free Tier |
| CodePipeline V2 | per action-minute | ~20 runs × ~8 min | Free Tier / ≈ $0.30 |
| CodeBuild | per build minute (small) | ~20 builds × 3 min | Free Tier / ≈ $0.30 |
| S3 artifacts | storage + requests | < 50 MB, expire after 14 days | ≈ $0.01 |
| KMS | AWS-managed keys | default keys | Free |
| **Total** | | | **roughly $1–2 for the whole project** |

## Cost controls in place
- Everything is pay-per-request. There are no EC2 instances, load balancers or NAT gateways that charge by the hour.
- Lambda uses arm64 (cheaper per GB-second than x86) at 128 MB.
- Log retention is 7 days, and pipeline artifacts expire after 14 days.
- All resources carry `Project`, `UseCase` and `Environment` tags for cost tracking.
- An AWS Budget alert is set before deployment.
- `scripts/cleanup.sh` deletes every resource after the final demo and prints evidence.
