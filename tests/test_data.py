from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import requests

from src import data
from src.analytics import annual_inflation, policy_spread, target_midpoint

TODAY = pd.Timestamp("2026-12-08")
FX = data.FEED_BY_KEY["EUR/USD"]
FX_CSV = "observation_date,DEXUSEU\n2010-01-05,1.4\n2010-01-04,.\n"


def test_parser_sorts_and_keeps_missing_values():
    result = data.parse_feed(FX, FX_CSV, TODAY)
    assert result.index.is_monotonic_increasing
    assert pd.isna(result.iloc[0])
    assert result.iloc[-1] == 1.4


@pytest.mark.parametrize("row", [
    "2010-01-05,1.3", "2027-01-01,1.3", "bogus,1.3", "2010-01-06,error",
    "2010-01-06,0", "2010-01-06,inf",
])
def test_parser_rejects_invalid_extra_rows(row):
    with pytest.raises(ValueError):
        data.parse_feed(FX, FX_CSV + row + "\n", TODAY)


def test_bis_policy_gap_and_missing_status():
    payload = (
        "FREQ,REF_AREA,UNIT_MEASURE,UNIT_MULT,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n"
        "D,JP,368,0,2010-01-01,0.1,A\nD,JP,368,0,2011-01-01,NaN,M\n"
        "D,JP,368,0,2015-01-01,0.3,A\nD,JP,368,0,2016-09-21,-0.1,A\n"
    )
    series = data.parse_feed(data.FEED_BY_KEY["boj"], payload, TODAY)
    assert series.loc["2011-01-01":"2016-09-20"].isna().all()
    assert series.loc["2016-09-21"] == -0.1
    assert series.index.is_monotonic_increasing


def test_midpoint_requires_both_bounds_on_the_same_date():
    lower = pd.Series([3.75, 4], index=pd.to_datetime(["2026-01-01", "2026-01-03"]))
    upper = pd.Series([4, 4.25], index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    result = target_midpoint(lower, upper)
    assert result.dropna().tolist() == [3.875]
    with pytest.raises(ValueError, match="exceeds"):
        target_midpoint(upper, lower)


def test_inflation_uses_the_exact_calendar_month():
    cpi = pd.Series([100.0, 104.0, 110.0], index=pd.to_datetime([
        "2009-01-01", "2010-01-01", "2010-02-01",
    ]))
    inflation = annual_inflation(cpi)
    assert inflation.loc["2010-01-01"] == pytest.approx(4)
    assert pd.isna(inflation.loc["2010-02-01"])


def test_spread_uses_common_dates_and_preserves_missing_values():
    base = pd.Series([3.0, 4.0, float("nan")], index=pd.date_range("2026-01-01", periods=3))
    quote = pd.Series([2.0, 2.0], index=pd.date_range("2026-01-02", periods=2))
    spread = policy_spread(base, quote)
    assert len(spread) == 2
    assert spread.iloc[0] == 2.0
    assert pd.isna(spread.iloc[1])


def test_failed_refresh_preserves_last_good_data(monkeypatch, tmp_path):
    monkeypatch.setattr(data, "CACHE_DIR", tmp_path)
    fetched_at = datetime.now(timezone.utc) - timedelta(hours=2)
    path = tmp_path / "EUR-USD.json"
    data.write_cache(path, {"url": FX.url, "fetched_at": fetched_at.isoformat(), "payload": FX_CSV})

    def unreachable(*args, **kwargs):
        raise requests.ConnectionError

    monkeypatch.setattr(data.requests, "get", unreachable)
    cached = data.load_feed(FX)
    assert cached.fetched_at == fetched_at
    assert cached.values.dropna().tolist() == [1.4]
    assert "refresh failed" in cached.error
    assert data.freshness(cached, "Daily", TODAY) == "Stale"
    path.unlink()
    assert data.freshness(data.load_feed(FX), "Daily", TODAY) == "Unavailable"


def test_quarterly_freshness_counts_from_period_end():
    series = pd.Series([3.9], index=pd.to_datetime(["2026-07-01"]))
    assert data.freshness(data.Observation(series), "Quarterly", TODAY) == "Available"


def test_hicp_marks_estimate_and_preserves_omitted_month():
    key = data.ECB_KEY
    payload = (
        f"KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n{key},2026-09,3.8,A\n{key},2026-11,3.7,E\n"
    )
    series = data.parse_feed(data.FEED_BY_KEY["ea_cpi"], payload, TODAY)
    assert pd.isna(series.loc["2026-10-01"])
    assert series.attrs["latest_flag"] == "Estimate"
