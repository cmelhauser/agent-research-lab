# Next steps

Kept current by hand; last reviewed 2026-10-26. The reasons and the numbers are in [docs/PLAN-swarm-profit.md](docs/PLAN-swarm-profit.md); this file is the short list of what to do, in order. Nothing here is started unless it says so.

## Running now (nothing to do except look)

* **Alpaca paper trial** (since 2026-10-24, hourly from the Mac): the stock account holds the ETF sleeves and the crypto account trades the swarm's crypto book through the pilot executor. Check with `lab paper ping-alpaca --account stock|crypto --env-file .env`, `lab paper alpaca-track`, `lab paper shortfall` and `lab paper pilot`. Log: `data/logs/paper.log`.
* **Forward evidence** (no decision before 120 forward days): `lab research gate-forward` and `complement-forward` after the next Binance archive month is fetched (early November); `etf-activity` is evaluated once on 2027-04-19.

## Owner actions

1. Check the first live paper crypto orders (accepted, filled, balances match) and the tracking lines after a week.
2. Delete merged remote branches (the assistant was not permitted to; 106 of 111 on 2026-10-29, local branches and the four `train/*` worktrees already removed): `git branch -r --merged origin/main | grep -v -E 'origin/(main|HEAD)' | sed 's#origin/##' | xargs -n 20 git push origin --delete`. Two unmerged branches hold only superseded pre-registrations and are yours to drop or keep: `carry` (P7, 9e510b2) and `p6-sizing` (85b1e77; its file is restored in `main`).
3. Send HyroTrader the questions still open after reading its site (refund conditions, daily-loss reset hour, payout cap, whether an hourly flatten counts as high-frequency): `docs/research/firm-questions.md`.
4. Decide whether the pilot ever goes live on Binance.US (fund $250 USDC, key into Secrets Manager, gates G0 to G3 in `docs/PLAN-pilot-own-capital.md`) or the Alpaca paper trial stays the pilot for now.

## Revisit what was rejected (added 2026-10-26 at the owner's request)

Rejected ideas get a second, independent look for coding errors and missed variants, because a wrong lag kills a real edge as surely as it invents a fake one.

1. **Audit of the rejections: done 2026-10-26** (three independent reviews; results and priorities in `docs/research/rejected-revisit.md`). No rejection was overturned; four findings change how a result is read.
2. **For each suspicious finding:** fix the code with a test (a truncation-invariance or lag test, then mutation-test it), re-run under a **new** pre-registration with its trials counted, never on the spent 2025+ data for the crypto trend family.
3. **Missed variants** the reviewers list are added to the research list below, in priority order.
4. **Fix first, with tests:** clip the high-low range in `moments.parkinson` (bad ticks); truncation tests for the gate, memory and thread-parity lags; the 5% material-trade rule in `acceptance.py`. The 365-vs-252 question is answered (immaterial: CFD Sharpe 0.328 against 0.318).
5. **Then re-test, pre-registered:** the six variants listed in the audit, starting with the four-coin basket and `xrp-sol-trend` under their own trial count, and derivatives and on-chain features as filters on the trend rules.

## Engineering, in priority order

1. **Mutation testing of the rest of `lab/research/prop.py`** (the path builders, summaries and report text: about 250 survivors listed in `docs/research/mutation.md`): kill or review each, then `scripts/mutation.sh` can run whole.
2. ~~**Holdout rule v2 in code**~~ **done 2026-10-27** (`lab/research/holdout_rule.py`: write-ahead claim, refusal by study, family or candidate, bootstrap share and label; agent holdouts are spent per lineage family in `lab/backtest/holdout.py`). New one-shot commands must call `claim` first; the spent commands keep their own checks.
3. **More property tests**: ~~truncation invariance of the derivatives, on-chain and memory-scale signals~~ done 2026-10-27 (`tests/test_properties_signals.py`); executor idempotence is example-tested (`tests/test_execution.py::test_a_second_run_the_same_day_places_nothing_twice_and_logs_nothing`); a Hypothesis form over random decisions and prices is still open.
4. **Deploy** (only if always-on is wanted): extend `deploy/aws/` with the Alpaca steps and secrets; today it knows only Binance.US and has never been deployed.
5. **Alpaca crypto details to confirm on real fills**: price tick sizes, the 25 bps taker fee assumption, partial fills of one order (a fill id is the order id).
6. **Binance.US `ping` extensions**: key-permission check (order-test endpoint) and bid/ask spread.

## Research, in priority order (each pre-registered before it runs, 2025+ unread)

1. ~~Calendar and flow regularities on BTC and ETH hourly bars~~ **done 2026-10-29, none of 12 join** (`docs/research/results/calendar-flow.md`, trials 164-175); candidate 1 of `new-return-sources.md` is closed.
2. Short-horizon sources, only after the shortfall report has real fills to price costs.
3. ~~Funding-rate regime as a filter on the existing book~~ **done 2026-10-29, none of 8 join** (`docs/research/results/funding-regime.md`, trials 176-183); candidate 3 of `new-return-sources.md` is closed.
4. Anything touching the swarm's weights waits for the forward windows.

## Closed (do not redo without a new reason)

CFD-proxy trend sleeve (failed on swaps), more altcoins, derivatives and on-chain signals, short trend, ICT bots, volatility overlays, idle-cash yield at $250 (`docs/research/idle-cash-yield.md`).
