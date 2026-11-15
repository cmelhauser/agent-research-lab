"""`lab paper ...`: run and report the simulated trading account."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.engine import Costs
from lab.data.cli import make_client, now, store_for
from lab.errors import DataError, LabError
from lab.execution import alpaca, alpaca_crypto, etf_sleeve, executor
from lab.execution.alpaca import Alpaca
from lab.execution.alpaca_crypto import AlpacaCrypto
from lab.execution.binance_us import BinanceUS, Credentials
from lab.execution.broker import Broker, DryRunBroker
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.paper import challenge, dollar, etf, pilot, report, runner, shadow, shortfall, sol, swarm, watchdog
from lab.research.strc import STRC_DATASET, watch_text

EXIT_WAITING = EXIT_NOT_PASSED  # the run could not decide (a data error); benign waits exit 0


def run_incumbent(root: Path, args: argparse.Namespace) -> int:
    """Make the incumbent's decision if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = runner.run_once(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    fill = result.fill
    trade = f"{fill.side} {fill.qty:.6f} BTC at {fill.price:,.2f}" if fill else "no trade"
    print(
        f"paper: decided target exposure {result.target:.3f} at {result.price:,.2f}; "
        f"{trade}; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_shadow(root: Path, args: argparse.Namespace) -> int:
    """Make the shadow account's decision for both assets if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = shadow.run_shadow(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper shadow: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper shadow: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    targets = ", ".join(f"{p} {t:.3f}" for p, t in result.targets.items())
    print(
        f"paper shadow: decided target exposures {targets}; "
        f"{len(result.fills)} trades; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_dollar(root: Path, args: argparse.Namespace) -> int:
    """Make the dollar-weak account's decision for both coins if it hasn't been made yet."""
    store = store_for(root, args)
    key = os.environ.get("FRED_API_KEY", "")
    try:
        settings = dollar.Settings((args.fee_bps, args.slippage_bps), key)
        result = dollar.run_dollar(root, store, make_client(), now(), settings)
    except DataError as e:
        print(f"paper dollar: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper dollar: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    targets = ", ".join(f"{p} {t:.3f}" for p, t in result.targets.items())
    print(
        f"paper dollar: decided target exposures {targets}; "
        f"{len(result.fills)} trades; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_etf(root: Path, args: argparse.Namespace) -> int:
    """Make the diversifier ETF account's decision if there is a new trading day to act on."""
    store = store_for(root, args)
    try:
        result = etf.run_etf(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper etf: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper etf: {result.status}")
        return EXIT_OK  # a benign wait: already decided, no new trading day, or stale prices
    held = ", ".join(f"{t} {w:.0%}" for t, w in sorted(result.targets.items()))
    print(f"paper etf: decided holdings {held}; equity {result.equity:,.2f}")
    return EXIT_OK


def run_sol(root: Path, args: argparse.Namespace) -> int:
    """Make the SOL observation account's decision if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = sol.run_sol(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper sol: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper sol: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    exposure, price = f"{result.target:.3f}", f"{result.price:,.2f}"
    print(f"paper sol: decided target exposure {exposure} at {price}; equity {result.equity:,.2f}")
    return EXIT_OK


def run_swarm(root: Path, args: argparse.Namespace) -> int:
    """Combine the members' latest decisions into the swarm's book, then run the intraday guard."""
    status, row = swarm.run_swarm(root)
    if row is None:
        print(f"paper swarm: {status}")
    else:
        book = ", ".join(f"{k} {v:.3f}" for k, v in sorted(row["book"].items()))
        print(f"paper swarm: scale {row['scale']:.2f}, book {book}; equity {row['equity']:,.2f}")
    try:
        print(f"paper swarm: {swarm.guard_check(root, store_for(root, args), make_client(), now())}")
    except DataError as e:
        print(f"paper swarm guard: {e}")
        return EXIT_WAITING
    return EXIT_OK


def cmd_run(root: Path, args: argparse.Namespace) -> int:
    """Make today's decision if it hasn't been made yet (safe to run every hour)."""
    codes = []
    if args.account in {"incumbent", "all"}:
        codes.append(run_incumbent(root, args))
    if args.account in {"shadow", "all"}:
        codes.append(run_shadow(root, args))
    if args.account in {"dollar", "all"}:
        codes.append(run_dollar(root, args))
    if args.account in {"etf", "all"}:
        codes.append(run_etf(root, args))
    if args.account in {"sol", "all"}:
        codes.append(run_sol(root, args))
    if args.account in {"swarm", "all"}:
        codes.append(run_swarm(root, args))  # last, so it sees the members' newest rows
    return max(codes)


def cmd_report(root: Path, args: argparse.Namespace) -> int:
    """Print how the paper account(s) are doing and whether they track the backtest."""
    store, costs = store_for(root, args), Costs(args.fee_bps, args.slippage_bps)
    if args.account in {"incumbent", "all"}:
        print(report.drift_report(root, store, costs))
    if args.account in {"shadow", "all"}:
        print(shadow.shadow_report(root, store, costs))
    if args.account in {"dollar", "all"}:
        print(dollar.dollar_report(root, store, costs))
    if args.account in {"etf", "all"}:
        print(etf.etf_report(root, store, costs))
    if args.account in {"sol", "all"}:
        print(sol.sol_report(root, store, costs))
    if args.account in {"swarm", "all"}:
        print(swarm.swarm_report(root))
    return EXIT_OK


class PilotView(NamedTuple):
    """Everything the pilot commands read: the events, closes, live status, swarm decisions and the moment."""

    events: list[dict]
    closes: pd.DataFrame
    status: pilot.Status
    decisions: list[dict]
    moment: datetime


def pilot_view(root: Path, args: argparse.Namespace) -> PilotView:
    """Load the pilot's fills, the stored daily closes and live prices."""
    events = pilot.events_of(root)
    if not events:
        raise LabError("the pilot has no events yet: record the deposit with `lab paper fill --deposit USD`")
    store, client, moment = store_for(root, args), make_client(), now()
    closes = pilot.daily_closes({p: store.read(d) for p, d in pilot.PRODUCTS.items()})
    prices = {p: runner.live_price(client, p) for p in pilot.PRODUCTS}
    status = pilot.status_of(events, closes, prices, pd.Timestamp(moment).tz_convert("UTC").normalize())
    decisions = pilot.with_sleeves(root, runner.read_log(runner.folder(root, swarm.RULE), "decisions.jsonl"))
    return PilotView(events, closes, status, decisions, moment)


def cmd_orders(root: Path, args: argparse.Namespace) -> int:
    """Print today's pilot order sheet: what to buy or sell by hand, each order run through the guard."""
    view = pilot_view(root, args)
    book, decision = pilot.book_for(root, not args.unscaled)
    orders = pilot.order_sheet(view.status, book, pilot.load_guard(root / args.guard))
    today = f"{pd.Timestamp(view.moment).tz_convert('UTC'):%Y-%m-%d}"
    print(pilot.orders_text(view.status, orders, decision, today))
    return EXIT_OK


def cmd_fill(root: Path, args: argparse.Namespace) -> int:
    """Record a deposit, a withdrawal or one real fill in the pilot log (append-only)."""
    moment = args.time or pd.Timestamp(now()).tz_convert("UTC").isoformat()
    if args.reset:
        event = {"kind": "reset", "time": moment}
    elif args.deposit or args.withdraw:
        kind, usd = ("deposit", args.deposit) if args.deposit else ("withdrawal", args.withdraw)
        event = {"kind": kind, "time": moment, "usd": usd}
    elif None in (args.product, args.side, args.qty, args.price):
        raise LabError("fill: give --product, --side, --qty and --price (or --deposit / --withdraw)")
    else:
        event = {
            "kind": "fill",
            "time": moment,
            "product": args.product,
            "side": args.side,
            "qty": args.qty,
            "price": args.price,
            "fee": args.fee,
            "ref": args.ref,
        }
    print("recorded:", pilot.record(root, event))
    return EXIT_OK


def cmd_pilot(root: Path, args: argparse.Namespace) -> int:
    """Print the pilot account: equity, profit, drawdown, tracking against the model and realised cost."""
    view = pilot_view(root, args)
    print(
        pilot.pilot_text(
            view.status, view.events, pilot.tracking_gap(view.events, view.closes, view.decisions)
        )
    )
    return EXIT_OK


def cmd_shortfall(root: Path, args: argparse.Namespace) -> int:
    """Print the pilot's shortfall against the paper model, from its own logs (no network)."""
    events = pilot.events_of(root)
    if not events:
        raise LabError("the pilot has no events yet: record the deposit with `lab paper fill --deposit USD`")
    store = store_for(root, args)
    closes = pilot.daily_closes({p: store.read(d) for p, d in pilot.PRODUCTS.items()})
    decisions = pilot.with_sleeves(root, runner.read_log(runner.folder(root, swarm.RULE), "decisions.jsonl"))
    gap = pilot.tracking_gap(events, closes, decisions)
    found = shortfall.shortfall(events, executor.executions(root), gap)
    print(shortfall.shortfall_text(found))
    return EXIT_NOT_PASSED if found.over_limit else EXIT_OK


def cmd_alerts(root: Path, args: argparse.Namespace) -> int:
    """Check the plan's stop rules. Exit 1 when a stop rule is tripped (go flat); review alerts only print."""
    view = pilot_view(root, args)
    book, _ = pilot.book_for(root)
    orders = pilot.order_sheet(view.status, book, pilot.load_guard(root / args.guard))
    extras = (
        pilot.data_is_stale(view.closes, view.decisions, view.moment),
        pilot.idle_too_long(view.events, orders, view.moment),
    )
    found = pilot.alerts_of(view.status, pilot.tracking_gap(view.events, view.closes, view.decisions), extras)
    for alert in found:
        print(f"{alert.level.upper()} {alert.rule}: {alert.message}")
    if not found:
        print("pilot alerts: all clear")
    return EXIT_NOT_PASSED if any(a.level == "stop" for a in found) else EXIT_OK


def run_launchctl(args: list[str]) -> tuple[int, str]:
    """Run `launchctl` and return its exit code and combined output (a missing binary is code 127)."""
    try:
        done = subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        return 127, str(error)
    return done.returncode, done.stdout + done.stderr


def notify(message: str) -> None:
    """Show a macOS notification (best effort; silent where `osascript` does not exist)."""
    script = f'display notification {json.dumps(message)} with title "agent-research-lab"'
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["osascript", "-e", script], capture_output=True, check=False, timeout=10)


def cmd_watchdog(root: Path, args: argparse.Namespace) -> int:
    """Check that the hourly jobs are loaded and writing; with --heal, reload the unloaded ones.

    Exit 1 while a problem remains. A notification is shown when there is one, and every run with a problem
    is appended to data/logs/watchdog.log.
    """
    _, listing = run_launchctl(["list"])
    found = watchdog.inspect(listing, watchdog.log_ages(root, watchdog.now_seconds()))
    agents = Path(args.agents_dir).expanduser()
    healed, fixed = (
        watchdog.heal(found, agents, f"gui/{os.getuid()}", run_launchctl) if args.heal else ([], set())
    )
    text = watchdog.watchdog_text(found, healed)
    print(text)
    if found:
        log = root / "data" / "logs" / "watchdog.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            stamp = datetime.fromtimestamp(watchdog.now_seconds(), tz=UTC).isoformat(timespec="seconds")
            handle.write(f"{stamp}\n{text}\n")
        notify(text.splitlines()[0])
    return EXIT_NOT_PASSED if any(item.job not in fixed or not item.fixable for item in found) else EXIT_OK


KEY_ENV, SECRET_ENV, LIVE_ENV = "BINANCE_US_API_KEY", "BINANCE_US_API_SECRET", "LAB_LIVE_TRADING"
ACCOUNT_ENV = alpaca.ACCOUNT_ENV


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of a dotenv-style file (comments, blank lines, `export ` and quotes tolerated).

    Used only by `lab paper ping`, which the owner runs on their own machine to try a read-only key. The
    executor and the deployment take their keys from the environment only. Values are never printed.
    """
    if not path.is_file():
        raise LabError(f"{path} not found")
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip().removeprefix("export ").strip()
        if text and not text.startswith("#") and "=" in text:
            name, _, value = text.partition("=")
            values[name.strip()] = value.strip().strip("\"'")
    return values


def build_broker(trading: bool, env: dict[str, str] | None = None) -> Broker:
    """The Binance.US adapter from the deployment's environment (the secret store); read-only unless told."""
    source = os.environ if env is None else env
    key, secret = source.get(KEY_ENV), source.get(SECRET_ENV)
    if not key or not secret:
        raise LabError(
            f"set {KEY_ENV} and {SECRET_ENV} from your secret store; the lab never reads keys from files"
        )
    return BinanceUS(Credentials(key, secret), trading=trading)


def resolve_env(
    root: Path, args: argparse.Namespace, key_env: str, secret_env: str, account_env: str = ACCOUNT_ENV
) -> dict[str, str] | None:
    """The key and secret from `--env-file` (under the names asked for), or None to use the environment."""
    if not args.env_file:
        return None
    values = read_env_file(root / args.env_file)
    key_name, secret_name = args.key_name or key_env, args.secret_name or secret_env
    if not values.get(key_name) or not values.get(secret_name):
        raise LabError(
            f"{args.env_file} has no {key_name} and {secret_name} with values. Variable names it does "
            f"have (names only, never values): {', '.join(sorted(values)) or 'none'}. Name yours with "
            "--key-name and --secret-name."
        )
    found = {key_env: values[key_name], secret_env: values[secret_name]}
    return found | ({account_env: values[account_env]} if values.get(account_env) else {})


def cmd_ping(root: Path, args: argparse.Namespace) -> int:
    """Try the read-only connection: clock, account fields and public prices. Prints no secret or signature.

    Keys come from the environment, or from `--env-file` (the owner's own dotenv file).
    """
    env = resolve_env(root, args, KEY_ENV, SECRET_ENV)
    exchange = build_broker(trading=False, env=env)
    skew = exchange.clock_skew_ms()
    print(f"exchange clock minus ours: {skew:+d} ms (signed requests are refused beyond 5000 ms)")
    account = exchange.account_summary()
    print(
        f"account can trade: {account['can_trade']}; "
        f"permissions: {', '.join(account['permissions']) or 'none'}"
    )
    held = ", ".join(f"{asset} {amount:,.8g}" for asset, amount in account["balances"].items()) or "none"
    print(f"non-zero balances: {held}")
    prices = exchange.prices()
    print("public prices: " + ", ".join(f"{p} {v:,.2f}" for p, v in prices.items()))
    print("read connection OK: no order was placed and none can be (the adapter is read-only)")
    return EXIT_OK


def require_account(account: dict, expected: str | None) -> None:
    """Refuse a key that belongs to a different paper account than the one the owner named."""
    if expected and account["number"] != expected:
        raise LabError(
            f"the key belongs to account ending {account['number'][-4:] or 'unknown'}, not the one you "
            f"expect (ending {expected[-4:]}): use the key of the expected paper account"
        )


def alpaca_names(args: argparse.Namespace) -> tuple[str, str, str]:
    """The environment variable names of the key, the secret and the account number for `--account`."""
    if getattr(args, "account", "stock") == "crypto":
        return alpaca.CRYPTO_KEY_ENV, alpaca.CRYPTO_SECRET_ENV, alpaca.CRYPTO_ACCOUNT_ENV
    return alpaca.KEY_ENV, alpaca.SECRET_ENV, alpaca.ACCOUNT_ENV


def alpaca_connection(root: Path, args: argparse.Namespace, trading: bool) -> Alpaca:
    """An Alpaca paper adapter from the environment or `--env-file`, checked against the expected account.

    The expected account number is `--expect-account` or the account's `..._ACCOUNT_NUMBER` variable (kept out
    of the repo); sending orders needs one.
    """
    key_env, secret_env, account_env = alpaca_names(args)
    source = resolve_env(root, args, key_env, secret_env, account_env) or os.environ
    key, secret = source.get(key_env), source.get(secret_env)
    if not key or not secret:
        raise LabError(f"set {key_env} and {secret_env}, or pass --env-file on your own machine")
    paper = Alpaca(Credentials(key, secret), trading=trading)
    expected = args.expect_account or source.get(account_env)
    if trading and not expected:
        raise LabError(
            f"sending paper orders needs --expect-account or {account_env}: name the account to trade"
        )
    require_account(paper.account_summary(), expected)
    return paper


def build_venue(root: Path, args: argparse.Namespace, trading: bool) -> Broker:
    """The executor's exchange: Binance.US, or the Alpaca crypto paper account standing in for it."""
    if getattr(args, "venue", "binance") == "alpaca-crypto":
        args.account = "crypto"
        return AlpacaCrypto(alpaca_connection(root, args, trading))
    return build_broker(trading)


def cmd_ping_alpaca(root: Path, args: argparse.Namespace) -> int:
    """Try the read-only Alpaca paper connection: account, clock, positions and quotes (stocks or crypto)."""
    paper = alpaca_connection(root, args, False)
    account = paper.account_summary()
    print(
        f"paper account {account['status']}: equity {account['equity']:,.2f}, cash {account['cash']:,.2f}, "
        f"buying power {account['buying_power']:,.2f}; trading blocked: {account['blocked']}"
    )
    market = paper.clock()
    opens, closes = market["next_open"], market["next_close"]
    print(f"market open: {market['is_open']}; next open {opens}, next close {closes}")
    held = paper.positions()
    print("positions: " + (", ".join(f"{s} {p['qty']:,.6g}" for s, p in sorted(held.items())) or "none"))
    if args.account == "crypto":
        quotes = paper.crypto_quotes(tuple(alpaca_crypto.SYMBOLS.values()))
    else:
        quotes = paper.quotes(alpaca.SLEEVE_TICKERS)
    for symbol, (bid, ask) in quotes.items():
        spread = f"{1e4 * (ask - bid) / ((ask + bid) / 2):.1f} bps" if bid > 0 and ask > 0 else "no quote"
        print(f"  {symbol}: bid {bid:,.2f}, ask {ask:,.2f}, spread {spread}")
    print("read connection OK: no order was placed and none can be (the adapter is read-only)")
    return EXIT_OK


def print_orders(title: str, records: list[dict]) -> None:
    """One line per order record, with Alpaca's answer when it was sent."""
    print(title)
    for r in records:
        note = f" -> {r['message']}" if r.get("message") else ""
        print(f"  {r['side']:4} {r['symbol']:8} ${r['notional']:,.2f}  ({r['client_id']}){note}")
    print("" if records else "  no orders: the account is inside the band")


def cmd_etf_orders(root: Path, args: argparse.Namespace) -> int:
    """The ETF sleeves' paper order sheet on Alpaca; with `--send`, small paper orders (paper host only)."""
    if args.account == "crypto":
        raise LabError("etf-orders trades stocks and ETFs: use the stock account (the default)")
    paper = alpaca_connection(root, args, args.send)
    records = etf_sleeve.rebalance(root, paper, pd_today(now()), args.send)
    print_orders(
        f"ETF sleeves on the Alpaca paper account ({'SENDING' if args.send else 'sheet only'}):", records
    )
    return EXIT_OK


def cmd_alpaca_track(root: Path, _args: argparse.Namespace) -> int:
    """The Alpaca stock account's return beside the simulated ETF account's; exit 1 when they drift apart."""
    found = etf_sleeve.track(root)
    print(etf_sleeve.tracking_text(found))
    return EXIT_NOT_PASSED if found is not None and found.off else EXIT_OK


def pd_today(moment) -> str:
    """The UTC date of a moment."""
    return f"{pd.Timestamp(moment).tz_convert('UTC'):%Y-%m-%d}"


def cmd_sync(root: Path, args: argparse.Namespace) -> int:
    """Phase 1 (read-only): record the exchange's new fills in the pilot log and check the balances."""
    broker = build_venue(root, args, False)
    print(f"synced {executor.sync_fills(root, broker)} new fill(s)")  # raises when there is no deposit yet
    events = pilot.events_of(root)
    prices, held = broker.prices(), broker.balances()
    gap = executor.mismatch(events, held, prices)
    print(f"exchange: cash {held.cash:,.2f}, coins {held.qty}")
    print(f"MISMATCH: {gap}" if gap else "balances match the pilot log")
    return EXIT_NOT_PASSED if gap else EXIT_OK


def cmd_execute(root: Path, args: argparse.Namespace) -> int:
    """Run the executor: a dry run unless `--live` and the live-trading environment switch are both set."""
    live = args.live
    if live and os.environ.get(LIVE_ENV) != "1":
        raise LabError(f"--live also needs {LIVE_ENV}=1 in the environment (a second, deliberate switch)")
    exchange = build_venue(root, args, live)
    store = store_for(root, args)
    decisions = pilot.with_sleeves(root, runner.read_log(runner.folder(root, swarm.RULE), "decisions.jsonl"))
    if not decisions:
        raise LabError("no swarm decision yet: run `lab paper run --account all` first")
    closes = pilot.daily_closes({p: store.read(d) for p, d in pilot.PRODUCTS.items()})
    run = executor.Run(
        root,
        exchange if live else DryRunBroker(exchange),
        closes,
        decisions[-1],
        pilot.load_guard(root / args.guard),
        now(),
        halt=executor.halt_requested(root, args.halt),
        history=tuple(decisions),
    )
    outcome = executor.run_once(run)
    print(f"executor ({'LIVE' if live else 'dry run'}): {outcome.status}")
    for note in outcome.notes:
        print(" -", note)
    for record in outcome.records:
        print(
            " -",
            record["client_id"],
            record["status"],
            f"{record['notional']:,.2f}",
            record.get("message", ""),
        )
    return EXIT_OK if outcome.status == "ok" else EXIT_NOT_PASSED


def cmd_challenge(root: Path, args: argparse.Namespace) -> int:
    """Print the mock-evaluation view: each account's logged equity through the decision sub-family."""
    chosen = list(challenge.ACCOUNTS) if args.account == "all" else [args.account]
    print(challenge.challenge_report(root, chosen))
    return EXIT_OK


def cmd_watch(root: Path, args: argparse.Namespace) -> int:
    """Print a watch-only note on STRC from stored prices (fetch them with `lab data yahoo-daily`)."""
    try:
        frame = store_for(root, args).read(STRC_DATASET)
    except DataError:
        print("STRC watch: no stored prices yet (run `lab data yahoo-daily STRC`).")
        return EXIT_OK
    print(watch_text(frame, pd.Timestamp(now())))
    return EXIT_OK


def add_alpaca_arguments(parser: argparse.ArgumentParser) -> None:
    """The options every Alpaca command takes: where the key is, and which paper account it must belong to."""
    parser.add_argument(
        "--account",
        choices=("stock", "crypto"),
        default="stock",
        help="which Alpaca paper account: stock (ALPACA_API_KEY...) or crypto (ALPACA_CRYPTO_API_KEY...)",
    )
    parser.add_argument("--env-file", help="a dotenv file holding the Alpaca key and secret")
    parser.add_argument("--key-name", help="the variable holding the key (default by account)")
    parser.add_argument("--secret-name", help="the variable holding the secret (default by account)")
    parser.add_argument("--expect-account", help="refuse a key that belongs to any other paper account")


def register_alpaca(cmds) -> None:
    """The Alpaca paper commands: connection check, the ETF sheet and its tracking."""
    ping_alpaca = cmds.add_parser("ping-alpaca", help="try the read-only Alpaca paper connection")
    ping_alpaca.set_defaults(func=cmd_ping_alpaca)
    add_alpaca_arguments(ping_alpaca)
    orders = cmds.add_parser("etf-orders", help="the ETF sleeves' order sheet on the Alpaca stock account")
    orders.set_defaults(func=cmd_etf_orders)
    add_alpaca_arguments(orders)
    orders.add_argument("--send", action="store_true", help="place the paper orders (market must be open)")
    track = cmds.add_parser("alpaca-track", help="the Alpaca stock account against the simulated ETF account")
    track.set_defaults(func=cmd_alpaca_track)


def add_venue_arguments(parser: argparse.ArgumentParser) -> None:
    """Which exchange the executor and sync talk to, and where an Alpaca key is read from."""
    parser.add_argument(
        "--venue",
        choices=("binance", "alpaca-crypto"),
        default="binance",
        help="binance (the pilot) or alpaca-crypto (the Alpaca paper crypto account standing in for it)",
    )
    parser.add_argument("--env-file", help="a dotenv file with the Alpaca crypto key (alpaca-crypto only)")
    parser.add_argument("--key-name", help="the variable holding the key (default by venue)")
    parser.add_argument("--secret-name", help="the variable holding the secret (default by venue)")
    parser.add_argument("--expect-account", help="alpaca-crypto: refuse a key from any other paper account")


def register(sub: argparse._SubParsersAction) -> None:
    """Add `lab paper ...` to the main parser."""
    paper = sub.add_parser(
        "paper",
        help="paper trading: four simulated accounts (incumbent, shadow, dollar-weak, ETFs) and their swarm",
    )
    paper.add_argument("--data-dir", help="store location (default: $LAB_DATA_DIR or <root>/data)")
    cmds = paper.add_subparsers(dest="action", required=True)
    for name, func, help_text in (
        ("run", cmd_run, "make today's decision if it has not been made yet"),
        ("report", cmd_report, "equity, position, trades and tracking against the backtest"),
        ("watch", cmd_watch, "a watch-only note on STRC (no position held)"),
        (
            "challenge",
            cmd_challenge,
            "mock evaluations: the accounts' logged equity under the prop rule shapes",
        ),
    ):
        p = cmds.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument(
            "--account",
            choices=("incumbent", "shadow", "dollar", "etf", "sol", "swarm", "all"),
            default="incumbent",
            help="which account(s)",
        )
        p.add_argument("--fee-bps", type=float, default=5.0)
        p.add_argument("--slippage-bps", type=float, default=5.0)

    for name, func, help_text in (
        ("orders", cmd_orders, "the pilot's order sheet: what to place by hand today (no orders are sent)"),
        ("pilot", cmd_pilot, "the own-capital pilot account: equity, drawdown, tracking and realised cost"),
        (
            "shortfall",
            cmd_shortfall,
            "the pilot's cost, missed orders and tracking gap against the paper model",
        ),
        ("alerts", cmd_alerts, "the pilot's stop rules; exit 1 when one says go flat"),
    ):
        p = cmds.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument(
            "--guard",
            default=str(pilot.GUARD),
            help="the order guard's tools/guard.py (relative to the repo)",
        )
        if name == "orders":
            p.add_argument("--unscaled", action="store_true", help="leave out the swarm's floor-aware scale")
    dog = cmds.add_parser("watchdog", help="check the hourly launchd jobs are loaded and writing their logs")
    dog.set_defaults(func=cmd_watchdog)
    dog.add_argument("--heal", action="store_true", help="bootstrap an unloaded job again")
    dog.add_argument("--agents-dir", default="~/Library/LaunchAgents", help="where the job plists live")
    fill = cmds.add_parser("fill", help="record a deposit, a withdrawal or a real fill in the pilot log")
    fill.set_defaults(func=cmd_fill)
    fill.add_argument("--deposit", type=float, help="USD added to the pilot account")
    fill.add_argument("--withdraw", type=float, help="USD taken out of the pilot account")
    fill.add_argument("--product", choices=sorted(pilot.PRODUCTS))
    fill.add_argument("--side", choices=("buy", "sell"))
    fill.add_argument("--qty", type=float, help="coin quantity filled")
    fill.add_argument("--price", type=float, help="fill price in USD")
    fill.add_argument("--fee", type=float, default=0.0, help="fee in USD")
    fill.add_argument("--ref", type=float, help="the price shown on the order sheet (for realised cost)")
    fill.add_argument("--time", help="ISO time of the fill (default: now)")
    fill.add_argument(
        "--reset", action="store_true", help="restart the drawdown peak after a stop (the owner's decision)"
    )
    ping = cmds.add_parser("ping", help="try the read-only exchange connection (prints no secret)")
    ping.set_defaults(func=cmd_ping)
    ping.add_argument("--env-file", help="a dotenv file holding the key and the secret")
    ping.add_argument("--key-name", help=f"the variable holding the key in that file (default {KEY_ENV})")
    ping.add_argument(
        "--secret-name", help=f"the variable holding the secret in that file (default {SECRET_ENV})"
    )
    register_alpaca(cmds)
    sync = cmds.add_parser("sync", help="phase 1, read-only: record the exchange's fills and check balances")
    sync.set_defaults(func=cmd_sync)
    add_venue_arguments(sync)
    execute = cmds.add_parser(
        "execute", help="the executor: a dry run unless --live (and LAB_LIVE_TRADING=1)"
    )
    execute.set_defaults(func=cmd_execute)
    add_venue_arguments(execute)
    execute.add_argument(
        "--live", action="store_true", help="place real orders (also needs LAB_LIVE_TRADING=1)"
    )
    execute.add_argument("--halt", action="store_true", help="the kill switch: go flat and place no buys")
    execute.add_argument("--guard", default=str(pilot.GUARD), help="the order guard's tools/guard.py")
