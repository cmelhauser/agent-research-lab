"""The Yahoo daily fetcher: parsing, dividends, availability lag and the command."""

import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient

from lab.cli import EXIT_OK
from lab.data import cli, yahoo
from lab.data.store import AVAILABLE_AT, EVENT_TIME
from lab.errors import DataError

DAY0 = 1753882200  # 2025-07-30 14:30 UTC
DAY = 86400


def chart(closes, adjusted=None, dividends=None):
    stamps = [DAY0 + i * DAY for i in range(len(closes))]
    return {
        "chart": {
            "result": [
                {
                    "timestamp": stamps,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": closes,
                                "low": closes,
                                "close": closes,
                                "volume": [1000] * len(closes),
                            }
                        ],
                        "adjclose": [{"adjclose": adjusted or closes}],
                    },
                    "events": {"dividends": dividends} if dividends else {},
                }
            ],
            "error": None,
        }
    }


def test_rows_carry_the_adjusted_close_dividends_and_a_one_day_lag():
    body = chart([100.0, 99.0, 98.0], [99.0, 98.5, 98.0], {str(DAY0 + DAY): {"amount": 0.85}})
    frame = yahoo.yahoo_daily(FakeClient(lambda u, p: body), "STRC")
    assert list(frame["close"]) == [100.0, 99.0, 98.0]
    assert list(frame["adjclose"]) == [99.0, 98.5, 98.0]
    assert list(frame["dividend"]) == [0.0, 0.85, 0.0]
    assert (frame[AVAILABLE_AT] - frame[EVENT_TIME] == pd.Timedelta(days=1)).all()
    assert frame[EVENT_TIME].iloc[0] == pd.Timestamp("2025-07-30", tz="UTC")
    assert set(frame["symbol"]) == {"STRC"}


def test_rows_without_a_close_are_dropped_and_the_request_names_the_symbol():
    body = chart([100.0, None, 98.0])
    client = FakeClient(lambda u, p: body)
    frame = yahoo.yahoo_daily(client, "STRC")
    assert len(frame) == 2
    assert client.calls[0][0].endswith("/STRC")
    assert client.calls[0][1]["events"] == "div"
    assert (
        client.calls[0][1]["period1"] == yahoo.FIRST_DAY
    )  # an explicit period: range=max returns monthly bars
    assert "range" not in client.calls[0][1]


@pytest.mark.parametrize(
    "body", [{"chart": {"result": None, "error": "x"}}, {"nope": 1}, []], ids=["empty", "shape", "list"]
)
def test_an_unexpected_response_is_a_data_error(body):
    with pytest.raises(DataError, match="yahoo STRC"):
        yahoo.yahoo_daily(FakeClient(lambda u, p: body), "STRC")


def test_the_command_saves_the_dataset(tmp_path, monkeypatch, capsys):
    body = chart([100.0, 101.0])
    monkeypatch.setattr(cli, "make_client", lambda: FakeClient(lambda u, p: body))
    assert lab(tmp_path, "data", "yahoo-daily", "STRC") == EXIT_OK
    assert "yahoo/daily/STRC: fetched 2 rows, 2 new" in capsys.readouterr().out


def test_the_bar_of_a_day_still_in_progress_is_not_stored_as_a_close():
    body = chart([100.0, 101.0, 102.0])
    now = pd.Timestamp("2025-07-31T20:00:00Z").to_pydatetime()  # the 07-31 bar is still open
    frame = yahoo.yahoo_daily(FakeClient(lambda u, p: body), "SPY", now)
    assert frame[EVENT_TIME].dt.strftime("%Y-%m-%d").tolist() == ["2025-07-30"]


def test_a_dividend_dated_past_the_last_bar_is_left_for_a_later_fetch():
    body = chart([100.0, 99.0], dividends={str(DAY0 + 10 * DAY): {"amount": 0.4}})
    frame = yahoo.yahoo_daily(FakeClient(lambda u, p: body), "BIL")
    assert list(frame["dividend"]) == [0.0, 0.0]


def test_total_return_comes_from_raw_closes_and_dividends_not_from_a_stored_adjclose():
    event = pd.date_range("2026-01-01", periods=3, freq="D", tz="UTC")
    stored = pd.DataFrame(
        {
            EVENT_TIME: event,
            "close": [100.0, 100.0, 100.0],
            "dividend": [0.0, 0.5, 0.0],
            "adjclose": [100.0, 99.5, 99.5],
        }
    )
    level = yahoo.total_return(stored)
    assert level.iloc[-1] == pytest.approx(
        100.5
    )  # the dividend is credited; the splice in adjclose is ignored
    assert level.pct_change().iloc[1] == pytest.approx(0.005)
