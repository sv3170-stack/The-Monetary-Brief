"""Public feed definitions, strict CSV validation, and last-good caching."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd
import requests

from src.analytics import START, annual_inflation, target_midpoint

CACHE_DIR = Path(__file__).resolve().parents[1] / ".macropulse-cache"
CACHE_TTL = timedelta(hours=1)
BIS = "https://stats.bis.org/api/v1/data/WS_CBPOL/"
OECD = "https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0/"
ECB_KEY = "HICP.M.U2.N.000000.4D0.ANR"
ONS_PAGE = "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23"


@dataclass(frozen=True)
class Feed:
    key: str
    label: str
    provider: str
    series_id: str
    source: str
    url: str
    frequency: str
    units: str
    columns: tuple[str, str] = ("TIME_PERIOD", "OBS_VALUE")
    filters: tuple[tuple[str, str], ...] = ()
    positive: bool = False


@dataclass(frozen=True)
class Observation:
    values: pd.Series
    fetched_at: datetime | None = None
    error: str | None = None


def fred(key, label, series_id, units, frequency="Daily", positive=False):
    start = "2009-01-01" if key == "us_cpi" else "2010-01-01"
    return Feed(
        key, label, "FRED", series_id, f"https://fred.stlouisfed.org/series/{series_id}",
        f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start}",
        frequency, units, ("observation_date", series_id), positive=positive,
    )


def bis(key, label, area):
    return Feed(
        key, label, "BIS", f"WS_CBPOL:D.{area}",
        f"https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.{area}",
        f"{BIS}D.{area}?startPeriod=2010-01-01&format=csvfile",
        "Daily", "% per year",
        filters=(("FREQ", "D"), ("REF_AREA", area), ("UNIT_MEASURE", "368"), ("UNIT_MULT", "0")),
    )


def oecd(key, label, area, frequency):
    series_id = f"{area}.{frequency}.N.CPI.PA._T.N.GY"
    return Feed(
        key, label, "OECD", series_id, "https://data-explorer.oecd.org/vis?df[ag]=OECD.SDD.TPS&df[id]=DSD_PRICES_COICOP2018%40DF_PRICES_C2018_ALL",
        f"{OECD}{series_id}?startPeriod=2010",
        "Monthly" if frequency == "M" else "Quarterly", "% YoY",
        filters=tuple(zip(
            ("REF_AREA", "FREQ", "METHODOLOGY", "MEASURE", "UNIT_MEASURE",
             "EXPENDITURE", "ADJUSTMENT", "TRANSFORMATION"), series_id.split("."),
        )),
    )


MACRO_FEED_KEYS = ("vix", "us10y", "wti")

FEEDS = (
    fred("fed_lower", "Fed target range lower limit", "DFEDTARL", "% per year"),
    fred("fed_upper", "Fed target range upper limit", "DFEDTARU", "% per year"),
    fred("ecb", "ECB deposit facility rate", "ECBDFR", "% per year"),
    bis("boe", "BoE Bank Rate", "GB"),
    bis("boj", "BoJ policy rate (BIS)", "JP"),
    bis("rba", "RBA cash rate target", "AU"),
    fred("us_cpi", "US CPI-U, all items (unadjusted)", "CPIAUCNS", "Index (1982–84 = 100)", "Monthly", True),
    Feed("ea_cpi", "Euro area HICP, all items", "ECB / Eurostat", ECB_KEY,
         f"https://data.ecb.europa.eu/data/datasets/HICP/{ECB_KEY}",
         "https://data-api.ecb.europa.eu/service/data/HICP/M.U2.N.000000.4D0.ANR?format=csvdata&startPeriod=2010-01",
         "Monthly", "% YoY", filters=(("KEY", ECB_KEY),)),
    Feed("uk_cpi", "UK CPI, all items", "ONS", "D7G7 (MM23)", ONS_PAGE,
         f"{ONS_PAGE}/data", "Monthly", "% YoY"),
    oecd("jp_cpi", "Japan CPI, all items", "JPN", "M"),
    oecd("au_cpi", "Australia CPI, all items", "AUS", "Q"),
    fred("EUR/USD", "EUR/USD", "DEXUSEU", "USD per EUR", positive=True),
    fred("GBP/USD", "GBP/USD", "DEXUSUK", "USD per GBP", positive=True),
    fred("USD/JPY", "USD/JPY", "DEXJPUS", "JPY per USD", positive=True),
    fred("AUD/USD", "AUD/USD", "DEXUSAL", "USD per AUD", positive=True),
    fred("vix", "Cboe Volatility Index (VIX)", "VIXCLS", "Index points", positive=True),
    fred("us10y", "US Treasury 10-year constant maturity yield", "DGS10", "% per year"),
    fred("wti", "WTI Cushing spot crude", "DCOILWTICO", "USD per barrel"),
)
FEED_BY_KEY = {feed.key: feed for feed in FEEDS}


def parse_feed(feed: Feed, payload: str, today: pd.Timestamp) -> pd.Series:
    if feed.key == "uk_cpi":
        data = json.loads(payload)
        if data["description"]["cdid"].upper() != "D7G7":
            raise ValueError("Unexpected ONS series")
        frame = pd.DataFrame(data["months"]).rename(columns={"date": "TIME_PERIOD", "value": "OBS_VALUE"})
    else:
        frame = pd.read_csv(StringIO(payload), dtype=str, keep_default_na=False)

    for column, expected in feed.filters:
        if frame.empty or not frame[column].eq(expected).all():
            raise ValueError(f"Unexpected {column} in source response")

    period_column, value_column = feed.columns
    periods = frame[period_column].str.strip()
    if feed.frequency == "Quarterly":
        if not periods.str.fullmatch(r"\d{4}-Q[1-4]").all():
            raise ValueError("Invalid quarterly observation date")
        dates = pd.PeriodIndex(periods, freq="Q").to_timestamp()
    else:
        date_format = "%Y-%m" if feed.frequency == "Monthly" and feed.provider != "FRED" else "%Y-%m-%d"
        if feed.key == "uk_cpi":
            date_format = "%Y %b"
        dates = pd.DatetimeIndex(pd.to_datetime(periods, format=date_format, errors="raise"))

    if dates.hasnans or dates.has_duplicates or (dates > today).any():
        raise ValueError("Missing, duplicate or future observation date")
    if feed.frequency == "Monthly" and (dates.day != 1).any():
        raise ValueError("Monthly dates must mark the start of the period")

    raw = frame[value_column].str.strip()
    missing = raw.isin((".", ""))
    if feed.provider == "BIS":
        missing |= raw.eq("NaN") & frame["OBS_STATUS"].eq("M")
    values = pd.to_numeric(raw.mask(missing), errors="coerce")
    if (values.isna() & ~missing).any() or not np.isfinite(values.dropna()).all():
        raise ValueError("Invalid numeric observation")
    if feed.positive and (values.dropna() <= 0).any():
        raise ValueError("Expected strictly positive observations")

    series = pd.Series(values.to_numpy(dtype=float), index=dates, name=feed.label).sort_index()
    if feed.key == "boj":
        # BIS documents this interval as a period without an adopted policy rate.
        series.loc["2013-04-04":"2016-09-20"] = np.nan
        gap_edges = pd.to_datetime(["2013-04-04", "2016-09-20"])
        series = series.reindex(series.index.union(gap_edges).sort_values())
    if feed.key == "us_cpi":
        series = annual_inflation(series)
    elif feed.frequency == "Monthly":
        series = series.asfreq("MS")
    elif feed.frequency == "Quarterly":
        series = series.asfreq("QS")
    series = series.loc[START:]
    if not series.notna().any():
        raise ValueError("No valid observations since 2010")
    if "OBS_STATUS" in frame:
        latest_date = series.last_valid_index()
        status = frame.loc[dates == latest_date, "OBS_STATUS"]
        if not status.empty:
            series.attrs["latest_flag"] = {"E": "Estimate", "P": "Provisional"}.get(status.iloc[0])
    return series


def read_cache(path, feed, now):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(record["fetched_at"])
        if record["url"] == feed.url and fetched_at <= now:
            return Observation(parse_feed(feed, record["payload"], pd.Timestamp(now.date())), fetched_at)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return Observation(pd.Series(dtype=float))


def write_cache(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            json.dump(record, temporary)
            temporary.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)


def load_feed(feed: Feed, force: bool = False) -> Observation:
    now = datetime.now(timezone.utc)
    path = CACHE_DIR / f"{feed.key.replace('/', '-')}.json"
    cached = read_cache(path, feed, now)
    if not force and cached.fetched_at and now - cached.fetched_at < CACHE_TTL:
        return cached
    accept = "application/json" if feed.key == "uk_cpi" else "text/csv"
    try:
        response = requests.get(feed.url, headers={"Accept": accept}, timeout=(5, 15))
        response.raise_for_status()
        fetched_at = datetime.now(timezone.utc)
        values = parse_feed(feed, response.text, pd.Timestamp(fetched_at.date()))
    except requests.HTTPError as exc:
        return replace(cached, error=f"{feed.provider} refresh failed (HTTP {exc.response.status_code})")
    except requests.RequestException as exc:
        return replace(cached, error=f"{feed.provider} refresh failed ({type(exc).__name__})")
    except (ValueError, KeyError, TypeError, AttributeError):
        return replace(cached, error=f"{feed.provider} refresh failed (source data validation failed)")

    try:
        write_cache(path, {"url": feed.url, "fetched_at": fetched_at.isoformat(), "payload": response.text})
    except OSError:
        return Observation(values, fetched_at, "Validated live data; local cache write failed")
    return Observation(values, fetched_at)


def load_all(force: bool = False) -> dict[str, Observation]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        observations = dict(zip((feed.key for feed in FEEDS), pool.map(lambda feed: load_feed(feed, force), FEEDS)))
    lower, upper = observations["fed_lower"], observations["fed_upper"]
    try:
        midpoint = target_midpoint(lower.values, upper.values)
        timestamps = [item.fetched_at for item in (lower, upper) if item.fetched_at]
        error = " / ".join(item.error for item in (lower, upper) if item.error) or None
        observations["fed"] = Observation(midpoint, min(timestamps) if timestamps else None, error)
    except ValueError as exc:
        observations["fed"] = Observation(pd.Series(dtype=float), error=str(exc))
    return observations


def reference_date(date: pd.Timestamp, frequency: str) -> str:
    if frequency == "Quarterly":
        return str(date.to_period("Q"))
    return date.strftime("%Y-%m" if frequency == "Monthly" else "%Y-%m-%d")


def freshness(observation: Observation, frequency: str, today: pd.Timestamp) -> str:
    valid = observation.values.dropna()
    if valid.empty:
        return "Unavailable"
    limits = {"Daily": 10, "Monthly": 50, "Quarterly": 75}
    last = valid.index[-1]
    if frequency != "Daily":
        last = last.to_period("M" if frequency == "Monthly" else "Q").end_time.normalize()
    if (today - last).days > limits[frequency]:
        return "Stale"
    if observation.error and "refresh failed" in observation.error:
        return "Cached · refresh failed"
    return "Available"


if __name__ == "__main__":
    for key, observation in load_all(force=True).items():
        valid = observation.values.dropna()
        if valid.empty:
            print(f"{key:12} unavailable | {observation.error}")
        else:
            print(f"{key:12} {valid.index[0].date()} to {valid.index[-1].date()} "
                  f"| {len(valid):5} observations | latest {valid.iloc[-1]:g}"
                  f"{' | ' + observation.error if observation.error else ''}")
