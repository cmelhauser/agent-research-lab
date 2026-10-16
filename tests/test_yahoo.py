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
