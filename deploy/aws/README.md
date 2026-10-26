# Running the pilot's hourly job on AWS (draft runbook)

> **State 2026-10-26:** not deployed. The Alpaca paper trial runs from the owner's Mac (`scripts/paper.sh`, hourly via launchd). This draft knows only the Binance.US pilot; to run the trial here it would also need the `ALPACA_*` and `ALPACA_CRYPTO_*` secrets and the extra `etf-orders` and `execute --venue alpaca-crypto` steps in `run.sh`. See `NEXT_STEPS.md`.

Written 2026-10-21 for `docs/PLAN-pilot-execution.md`. **Nothing here has been deployed or tested against AWS or Binance.US by the assistant**: the template passes `cfn-lint`, the script passes `bash -n`, the Python it calls is covered by the lab's tests. You build, review and deploy it yourself. The assistant never receives a key.

## What it is

One ECS Fargate task, started every hour by EventBridge, that:

1. pulls the state from S3 (`paper/` for the paper accounts and the pilot's fill log, `data/` for the stored candles),
2. runs `lab paper run --account all` (the swarm's decision for the day),
3. runs `lab paper execute`: **a dry run unless `Mode=live` and `LiveSwitch=1`**,
4. pushes the state back to S3, whatever happened.

No model is in the loop. The exchange key is injected by ECS from Secrets Manager as an environment variable; it is never in the image, the template, S3 or the logs.

## Safe defaults (pinned by `tests/test_deploy.py`)

* `Mode=dry` and `LiveSwitch=0`: the job builds and logs orders and sends nothing. Going live takes both parameters changed deliberately.
* `Halt=0` is the kill switch. Setting it to `1`, or putting a file named `HALT` at `s3://<bucket>/paper/pilot/HALT`, makes the next run flatten the book and place no buys.
* The secret is created with the value `REPLACE-ME`. You put the real values in yourself (step 4).

## Steps

1. **Binance.US key (you, in the Binance.US site).** Create an API key with *Enable Spot Trading* on and **withdrawals off**; restrict it to the task's IP address if you add a NAT gateway with an Elastic IP (about $32 a month: more than the whole pilot is expected to earn, so probably skip it and rely on "no withdrawals"). Check the exact fee tier and that USDC is your cash. Do not paste the key or secret anywhere but the Secrets Manager console or CLI.
2. **Create the stack** with `deploy/aws/template.yaml` (parameters: VPC, two public subnets, and a placeholder image URI for now). It creates the S3 state bucket, the ECR repository, the two secrets, the cluster, the task definition, the roles and the hourly rule.
3. **Build and push the image** (from the repository root):
   ```bash
   docker build -f deploy/aws/Dockerfile -t pilot .
   aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com
   docker tag pilot <RepositoryUri>:1 && docker push <RepositoryUri>:1
   ```
   then update the stack's `ImageUri`.
4. **Put the secret values in** (never in a chat): in the console, or
   `aws secretsmanager put-secret-value --secret-id <ExchangeSecretArn> --secret-string '{"key":"...","secret":"..."}'`
   (type it into the terminal yourself; do not let it end up in shell history). Same for the FRED key.
5. **Seed the state** from your Mac, once:
   ```bash
   aws s3 sync paper s3://<bucket>/paper
   aws s3 sync data s3://<bucket>/data --exclude "*" \
     --include "coinbase/candles/BTC-USD/86400*" --include "coinbase/candles/ETH-USD/86400*" \
     --include "coinbase/candles/SOL-USD/86400*" --include "fred/DTWEXBGS*" --include "yahoo/daily/*" \
     --include "manifest.json"
   ```
   Record the deposit in the pilot log first (`lab paper fill --deposit 250`) so the executor has a starting point.
6. **Phase 1 (read-only).** Leave `Mode=dry`. Watch the CloudWatch log group for two weeks: the dry run should show the same orders as `lab paper orders` on your Mac, and `lab paper sync` run from the container should say "balances match the pilot log". Fix anything it complains about.
7. **Phase 3 (live).** Only after the owner's written go-ahead under `docs/PLAN-pilot-own-capital.md` (gates G0 to G3): set `Mode=live` and `LiveSwitch=1`. The first live runs place post-only limit orders of at most 25% of equity each and 50% a day; sells are never limited.

## What it costs, honestly

About two minutes of 0.5 vCPU a run, 720 runs a month: roughly $1 for Fargate, $0.80 for two secrets, plus S3, ECR and logs: **about $2 to $3 a month, $25 to $35 a year.** At a hoped-for 10% to 15% a year, $250 earns $25 to $37. The pilot's value is proving the pipeline, not the profit, and the cloud bill alone can exceed the return. To cut it: run the job less often (the daily decision needs one run; the intraday 3% guard is what needs the hourly cadence), drop the FRED secret by seeding the dollar index weekly instead (the dollar-weak account stops deciding after 21 days without a fresh index), or raise the capital.

## Known limits of this draft

* Fargate tasks have a changing public IP, so the Binance.US IP restriction is unused unless you add a NAT gateway.
* Two runs must not overlap (the schedule is hourly and a run takes about two minutes; ECS does not enforce it). The fill sync and the idempotent client order ids make an overlap harmless for orders, but two runs writing the S3 state at once could lose a log line.
* The image installs the latest `awscli` and the lab from this checkout; pin versions before relying on it.
