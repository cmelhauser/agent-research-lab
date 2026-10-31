# Next steps

Kept current by hand; last reviewed 2026-10-31. The reasons and the numbers are in [docs/PLAN-swarm-profit.md](docs/PLAN-swarm-profit.md); this file is the short list of what to do, in order. Nothing here is started unless it says so.

## Running now (nothing to do except look)

* **Alpaca paper trial** (since 2026-10-24, hourly from the Mac): the stock account holds the ETF sleeves and the crypto account trades the swarm's crypto book through the pilot executor. Check with `lab paper ping-alpaca --account stock|crypto --env-file .env`, `lab paper alpaca-track`, `lab paper shortfall` and `lab paper pilot`. Log: `data/logs/paper.log`.
* **Hourly jobs:** `com.agent-research-lab.paper` and `.record` run from launchd on the Mac. They were found unloaded after the 2026-10-29 reboot, about 33 hours of recorder snapshots are lost, and `launchctl list | grep agent-research` is the check after any reboot (`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/<label>.plist` restores one).
* **Forward evidence** (no decision before 120 forward days): `lab research gate-forward` and `complement-forward` after the next Binance archive month is fetched (early November); `etf-activity` is evaluated once on 2027-04-19.

## Owner actions

1. Check the first live paper crypto orders (accepted, filled, balances match) and the tracking lines after a week.
2. Delete merged remote branches (113 on 2026-10-31; the assistant is not permitted to do it in bulk): `git branch -r --merged origin/main | grep -v -E 'origin/(main|HEAD)' | sed 's#origin/##' | xargs -n 20 git push origin --delete`.
3. Send HyroTrader the questions still open after reading its site (refund conditions, daily-loss reset hour, payout cap, whether an hourly flatten counts as high-frequency): `docs/research/firm-questions.md`.
4. Decide whether the pilot ever goes live on Binance.US (fund $250 USDC, key into Secrets Manager, gates G0 to G3 in `docs/PLAN-pilot-own-capital.md`) or the Alpaca paper trial stays the pilot for now.

## Revisit what was rejected (added 2026-10-26 at the owner's request)

Rejected ideas get a second, independent look for coding errors and missed variants, because a wrong lag kills a real edge as surely as it invents a fake one.

1. **Audit of the rejections: done 2026-10-26** (three independent reviews; results and priorities in `docs/research/rejected-revisit.md`). No rejection was overturned; four findings change how a result is read.
2. **Fixes: done except one.** The range clip in `moments.parkinson` and the 5% material-trade rule in `acceptance.py` are in. The 365-vs-252 question is answered (immaterial). Truncation tests exist for the memory scale, but **not yet for the gate and thread-parity lags**: that is engineering item 1 below.
3. **Re-tests: four of the six variants are done** (2026-10-27 to 2026-10-29) and none was adopted. Four-coin and `xrp-sol-trend` are in forward test, derivatives and on-chain filters did not survive, vol-normalised memory and the clipped HAR changed nothing, and P6 at cap/n was not adopted. Variants 5 (higher-timeframe ICT as a filter) and 6 (a CFD sleeve levered to the swarm's volatility) have not been run: they are research items 2 and 3 below.

## Engineering, in priority order

1. **Truncation tests for the gate and thread-parity lags** (the last open fix from the rejection audit). `gate-trailing` is still a candidate for the swarm's weights, so its lag should be proved first.
2. **Operational drills** (`docs/PLAN-improvements.md` item 8): rehearse the kill switch, an exchange outage and a stale decision against the paper executor.
3. **Reboot watchdog**: say so loudly when the launchd jobs are unloaded, since the 2026-10-29 gap went unseen until someone looked.
4. **Sequential forward tests** and **a second engine** (`docs/PLAN-improvements.md` items 6 and 7).
5. **Deploy** (only if always-on is wanted): extend `deploy/aws/` with the Alpaca steps and secrets; today it knows only Binance.US and has never been deployed.
6. **Alpaca crypto details to confirm on real fills**: price tick sizes, the 25 bps taker fee assumption, partial fills of one order (a fill id is the order id).
7. **Binance.US `ping` extensions**: key-permission check (order-test endpoint) and bid/ask spread.

Done: mutation review of the money path, `metrics.py`, `prop.py` and the Alpaca adapter, holdout rule v2 in code, property tests of the signals and the executor (see `docs/research/mutation.md`).

## Research, in priority order (each pre-registered before it runs, 2025+ unread)

1. Short-horizon sources, only after the shortfall report has real fills to price costs.
2. Higher-timeframe ICT (4h and 1d) as a filter on the trend rules, from the rejection audit. The 2026-10-26 `ict-revisit` tested held positions, not filters.
3. A CFD sleeve levered to the swarm's volatility with a swap linked to the policy rate, from the rejection audit.
4. Anything touching the swarm's weights waits for the forward windows.

Done: calendar and flow rules (none of 12 joined, trials 164-175) and funding regime (none of 8 joined, trials 176-183). Both closed their candidates in `new-return-sources.md`.

## Closed (do not redo without a new reason)

CFD-proxy trend sleeve (failed on swaps), more altcoins, derivatives and on-chain signals, short trend, ICT bots, volatility overlays, idle-cash yield at $250 (`docs/research/idle-cash-yield.md`).
