"""MacroPulse Streamlit entry point."""

from datetime import datetime, timezone
from time import monotonic

import pandas as pd
import streamlit as st

from src.analytics import policy_spread
from src.charts import history_chart
from src.data import CACHE_TTL, FEEDS, FEED_BY_KEY, freshness, load_all, reference_date

BANKS = {
    "fed": "Fed · Target range midpoint",
    "ecb": "ECB · Deposit facility",
    "boe": "BoE · Bank Rate",
    "boj": "BoJ · BIS policy rate",
    "rba": "RBA · Cash rate target",
}
INFLATION = {
    "us_cpi": "US CPI-U", "ea_cpi": "Euro area HICP", "uk_cpi": "UK CPI",
    "jp_cpi": "Japan CPI", "au_cpi": "Australia CPI",
}
PAIRS = {
    "EUR/USD": ("ecb", "fed"), "GBP/USD": ("boe", "fed"),
    "USD/JPY": ("fed", "boj"), "AUD/USD": ("rba", "fed"),
}


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def dashboard_data():
    return load_all()


def utc_stamp(timestamp):
    return timestamp.strftime("%Y-%m-%d %H:%M:%S UTC") if timestamp else "—"


def row(key, label):
    obs = data[key]
    feed = FEED_BY_KEY["fed_lower" if key == "fed" else key]
    frequency = feed.frequency
    valid = obs.values.dropna()
    units = "% YoY" if key in INFLATION else feed.units
    status = freshness(obs, frequency, today)
    if flag := obs.values.attrs.get("latest_flag"):
        status = f"{status} · {flag}"
    return {
        "Instrument": label,
        "Latest": float(valid.iloc[-1]) if not valid.empty else None,
        "Unit": units,
        "Observation": reference_date(valid.index[-1], frequency) if not valid.empty else "—",
        "Status": status,
        "Retrieved (UTC)": utc_stamp(obs.fetched_at),
    }


def table(labels):
    st.dataframe(
        [row(key, label) for key, label in labels.items()],
        hide_index=True, width="stretch",
        column_config={"Latest": st.column_config.NumberColumn(format="%.4f")},
    )


def chart(series, units, **kwargs):
    populated = {label: values for label, values in series.items() if values.notna().any()}
    if not populated:
        st.info("No verified observations are available for this chart.")
        return
    st.plotly_chart(history_chart(populated, units, **kwargs), width="stretch")


st.set_page_config(page_title="MacroPulse", page_icon="◈", layout="wide")
st.sidebar.title("MacroPulse")
st.sidebar.caption("Central Bank Divergence & FX Intelligence")
page = st.sidebar.radio(
    "Navigation", ("Market Overview", "Monetary Policy", "FX Analytics", "Methodology"),
    label_visibility="collapsed",
)
force = st.sidebar.button("Refresh source data", width="stretch", type="primary")
if force:
    with st.spinner("Checking public data feeds…"):
        st.session_state["refreshed_data"] = (monotonic(), load_all(force=True))
        dashboard_data.clear()
with st.spinner("Loading historical observations…"):
    refreshed = st.session_state.get("refreshed_data")
    data = refreshed[1] if refreshed and monotonic() - refreshed[0] < CACHE_TTL.total_seconds() else dashboard_data()

today = pd.Timestamp(datetime.now(timezone.utc).date())
st.title(page)
st.caption("HISTORICAL DATA  /  2010 ONWARD  /  PUBLIC SOURCES")

if errors := {key: obs.error for key, obs in data.items() if obs.error and key != "fed"}:
    with st.expander(f"Data feed issues · {len(errors)}", expanded=True):
        for key, error in errors.items():
            st.write(f"**{FEED_BY_KEY[key].label}** · {error}")
if data["fed"].error and not (data["fed_lower"].error or data["fed_upper"].error):
    st.warning(f"Fed target range midpoint unavailable · {data['fed'].error}")

if page == "Market Overview":
    st.subheader("FX reference rates")
    cards = st.columns(4)
    for card, pair in zip(cards, PAIRS):
        item = row(pair, pair)
        value = item["Latest"]
        with card:
            st.metric(pair, f"{value:,.{2 if pair == 'USD/JPY' else 4}f}" if value is not None else "—",
                      border=True)
            st.caption(f"{item['Observation']} · {item['Status']} · {item['Unit']}")
            st.caption(f"Retrieved {item['Retrieved (UTC)']}")

    policy, inflation = st.tabs(["Policy rates", "Inflation"])
    with policy:
        table(BANKS)
    with inflation:
        table(INFLATION)
    st.subheader("Policy rate history")
    chart({label: data[key].values for key, label in BANKS.items()}, "% per year", stepped=True)
elif page == "Monetary Policy":
    st.subheader("Policy rates")
    table(BANKS)
    chart({label: data[key].values for key, label in BANKS.items()}, "% per year", stepped=True)
    st.caption("The Fed midpoint is calculated from the FOMC target range. The effective federal funds rate is a separate market measure.")
    st.subheader("Headline inflation")
    table(INFLATION)
    chart({label: data[key].values for key, label in INFLATION.items()}, "% YoY", period_label=True)
elif page == "FX Analytics":
    pair = st.selectbox("Currency pair", tuple(PAIRS))
    table({pair: pair})
    chart({pair: data[pair].values}, FEED_BY_KEY[pair].units)
    base, quote = PAIRS[pair]
    st.subheader("Policy rate differential")
    st.caption(f"{BANKS[base]} less {BANKS[quote]}. Each spread uses same-date observations from both series.")
    spread = policy_spread(data[base].values, data[quote].values)
    chart({pair: spread}, "Percentage points", stepped=True)
else:
    st.markdown(
        "Series display dates are source observation dates or reference periods. "
        "Retrieval timestamps record successful feed validation in UTC. "
        "Historical values can be revised by the source. Blank values remain gaps."
    )
    st.markdown(
        "The Fed midpoint averages the published lower and upper bounds on matching dates. "
        "US headline inflation compares CPI-U with the same month a year earlier. "
        "The missing October 2025 index leaves October 2026 annual inflation blank. "
        "Australia is quarterly. The BoJ series has a gap from 4 April 2013 through "
        "20 September 2016, when BIS documents no adopted policy rate."
    )
    st.markdown(
        "FRED FX series are Federal Reserve H.10 noon New York buying rates. "
        "Freshness flags use 10 days for daily feeds and 50 or 75 days after the period "
        "end for monthly or quarterly feeds, respectively. A failed refresh can display "
        "the last validated download with the original timestamp and a feed issue."
    )
    inventory = []
    for feed in FEEDS:
        item = row(feed.key, feed.label)
        valid = data[feed.key].values.dropna()
        inventory.append({
            "Series": feed.label, "ID": feed.series_id, "Provider": feed.provider,
            "Frequency": feed.frequency, "Source unit": feed.units,
            "First": reference_date(valid.index[0], feed.frequency) if not valid.empty else "—",
            "Latest": item["Observation"], "Status": item["Status"],
            "Retrieved (UTC)": item["Retrieved (UTC)"], "Source": feed.source, "Feed": feed.url,
        })
    st.dataframe(inventory, hide_index=True, width="stretch", column_config={
        "Source": st.column_config.LinkColumn("Source", display_text="Metadata"),
        "Feed": st.column_config.LinkColumn("Feed", display_text="Download"),
    })
