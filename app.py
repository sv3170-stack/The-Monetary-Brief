"""The Monetary Brief editorial application."""

from datetime import datetime, timezone
from html import escape
from pathlib import Path
from time import monotonic

import pandas as pd
import streamlit as st

from src.analytics import (
    START, basis_points, differential_matrix, policy_direction, policy_spread, real_policy_rate,
    recent_policy_changes,
)
from src.charts import (
    BANK_COLORS, differential_heatmap, fx_divergence_chart, history_chart, real_rate_chart,
    regression_chart, window_correlation_chart,
)
from src.data import CACHE_TTL, FEEDS, FEED_BY_KEY, MACRO_FEED_KEYS, freshness, load_all, reference_date
from src.macro import (
    DIAGNOSTIC_TERMS, EXTRA_TERMS, MEAN_MODEL, RATE_MODEL, MACRO_MODEL, RESEARCH_WINDOWS,
    compare_models, factor_correlations, macro_features, window_statistics,
)
from src.research import (
    FX_RETURN, SPREAD, SPREAD_CHANGE, explanatory_regression, monthly_fx_panel,
    paired_sample, pearson_correlation, rolling_correlations,
)

PUBLICATION_NAME = "The Monetary Brief"
PUBLICATION_SUBTITLE = "Global Monetary Policy & FX Research"
EXPORT_PREFIX = "the-monetary-brief"

BANKS = {
    "USD": ("Federal Reserve", "fed", "us_cpi", "Target range midpoint"),
    "EUR": ("European Central Bank", "ecb", "ea_cpi", "Deposit facility rate"),
    "GBP": ("Bank of England", "boe", "uk_cpi", "Bank Rate"),
    "JPY": ("Bank of Japan", "boj", "jp_cpi", "BIS policy rate"),
    "AUD": ("Reserve Bank of Australia", "rba", "au_cpi", "Cash rate target"),
}
PAIRS = ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD")
POLICY_SOURCE = "Sources — FRED / Federal Reserve and ECB, BIS central bank policy rates."
INFLATION_SOURCE = "Sources — BLS via FRED, Eurostat via ECB, ONS, OECD."
FX_SOURCE = "Sources — Federal Reserve H.10 via FRED, FRED and BIS policy rates."
MACRO_SOURCE = "Additional sources — Cboe VIX, Federal Reserve H.15 and EIA WTI via FRED, plus official headline CPI and HICP."
PAGES = ("Market Overview", "Central Banks", "FX Research", "Methodology")


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def dashboard_data():
    return load_all()


@st.cache_data(show_spinner=False, max_entries=8)
def research_panels(fx, policies, inflation, market, date):
    panels = {}
    for pair in PAIRS:
        base, quote = pair.split("/")
        panel = monthly_fx_panel(fx[pair], policies[base], policies[quote], date)
        panels[pair] = macro_features(panel, inflation[base], inflation[quote], market)
    return panels


def utc_stamp(timestamp):
    return timestamp.strftime("%Y-%m-%d %H:%M:%S UTC") if timestamp else "—"


def observation(data, key, today):
    item = data[key]
    feed = FEED_BY_KEY["fed_lower" if key == "fed" else key]
    valid = item.values.dropna()
    status = freshness(item, feed.frequency, today)
    if flag := item.values.attrs.get("latest_flag"):
        status = f"{status} · {flag}"
    return {
        "Latest": float(valid.iloc[-1]) if not valid.empty else float("nan"),
        "Observation": reference_date(valid.index[-1], feed.frequency) if not valid.empty else "—",
        "Status": status,
        "Retrieved (UTC)": utc_stamp(item.fetched_at),
    }


def section(title):
    st.html(f'<h2 class="mp-section">{escape(title)}</h2>')


def show_chart(figure, source):
    st.plotly_chart(figure, width="stretch", config={"displaylogo": False})
    st.caption(source)


def show_history(series, units, source, **kwargs):
    available = {key: values for key, values in series.items() if values.notna().any()}
    if available:
        show_chart(history_chart(available, units, **kwargs), source)
    else:
        st.info("No verified observations in this selection.")


def table(rows, formats=None):
    columns = {name: st.column_config.NumberColumn(format=fmt) for name, fmt in (formats or {}).items()}
    st.dataframe(rows, hide_index=True, width="stretch", column_config=columns)


def monetary_snapshot(data, today):
    rows = {}
    for currency, (name, policy, inflation, _) in BANKS.items():
        nominal = observation(data, policy, today)
        headline = observation(data, inflation, today)
        changes = recent_policy_changes(data[policy].values)
        rows[currency] = {
            "Currency": currency, "Central bank": name,
            "Policy rate (%)": nominal["Latest"], "Rate date": nominal["Observation"],
            "Rate status": nominal["Status"], "Inflation (% YoY)": headline["Latest"],
            "Inflation period": headline["Observation"],
            "Inflation frequency": FEED_BY_KEY[inflation].frequency,
            "Inflation status": headline["Status"],
            "Indicative real rate (%)": real_policy_rate(nominal["Latest"], headline["Latest"]),
            "3M (bp)": changes[3], "6M (bp)": changes[6], "12M (bp)": changes[12],
            "3M direction": policy_direction(changes[3]),
        }
    return rows


def rate_strip(snapshot):
    cells = []
    for currency, item in snapshot.items():
        value = item["Policy rate (%)"]
        rate = f"{value:.3f}%" if pd.notna(value) else "—"
        cells.append(
            f'<div class="mp-rate-cell"><strong>{currency} · {escape(item["Central bank"])}</strong>'
            f'<div class="mp-rate-value">{rate}</div>'
            f'<div class="mp-rate-date">{escape(item["Rate date"])} · {escape(item["Rate status"])}</div></div>'
        )
    st.html(f'<div class="mp-rate-strip">{"".join(cells)}</div>')


def policy_colors():
    return {f"{currency} · {bank[0]}": BANK_COLORS[currency] for currency, bank in BANKS.items()}


def labelled_policy(policies):
    return {f"{currency} · {bank[0]}": policies[currency] for currency, bank in BANKS.items()}


def market_overview(data, today, snapshot, policies):
    st.header("Global Macro Brief")
    latest = pd.Series({key: value["Policy rate (%)"] for key, value in snapshot.items()}).dropna()
    if len(latest) >= 2:
        high, low = latest.idxmax(), latest.idxmin()
        st.write(
            f"Across the latest available observations, policy rates range from "
            f"{latest[low]:.3f}% for {low} to {latest[high]:.3f}% for {high}, "
            f"a span of {basis_points(latest[high] - latest[low]):.1f} basis points. "
            "Observation dates vary by central bank."
        )
    else:
        st.write("A cross-bank rate comparison requires two available policy observations.")
    rate_strip(snapshot)
    st.caption(f"USD shows the Fed target range midpoint. {POLICY_SOURCE}")

    section("Monetary policy divergence")
    show_history(labelled_policy(policies), "Policy rate (% per year)", POLICY_SOURCE,
                 stepped=True, colors=policy_colors(), height=455)

    left, right = st.columns([1, 1.4])
    with left:
        section("Recent policy moves")
        rows = [{"Currency": currency, "Three-month change (bp)": item["3M (bp)"],
                 "Direction": item["3M direction"], "As of": item["Rate date"]}
                for currency, item in snapshot.items()]
        table(rows, {"Three-month change (bp)": "%+.1f"})
        observed = [row for row in rows if pd.notna(row["Three-month change (bp)"])]
        if observed:
            largest = max(observed, key=lambda item: abs(item["Three-month change (bp)"]))
            if largest["Three-month change (bp)"] == 0:
                st.write("All available three-month comparisons show unchanged rates.")
            else:
                st.write(f"The largest three-month move was {largest['Currency']} "
                         f"at {largest['Three-month change (bp)']:+.1f} bp.")
        st.caption(POLICY_SOURCE)
    with right:
        section("Indicative real policy rates")
        real = pd.Series({key: item["Indicative real rate (%)"] for key, item in snapshot.items()})
        if real.notna().any():
            show_chart(real_rate_chart(real), f"{POLICY_SOURCE} {INFLATION_SOURCE}")
        st.caption("Backward-looking approximations based on the latest policy and inflation observations.")
        with st.expander("Observation dates and freshness"):
            rate_columns = ("Currency", "Policy rate (%)", "Rate date", "Rate status",
                            "Inflation (% YoY)", "Inflation period", "Inflation frequency",
                            "Inflation status", "Indicative real rate (%)")
            table([{key: row[key] for key in rate_columns} for row in snapshot.values()],
                  {"Policy rate (%)": "%.3f", "Inflation (% YoY)": "%.2f",
                   "Indicative real rate (%)": "%.2f"})

    section("FX reference rates")
    table([{"Pair": pair, "Quote unit": FEED_BY_KEY[pair].units, **observation(data, pair, today)}
           for pair in PAIRS], {"Latest": "%.4f"})
    st.caption("Source — Federal Reserve H.10 via FRED. Noon New York buying rates.")


def central_banks(data, snapshot, policies):
    st.header("Central Banks")
    st.caption("Current settings, changes in policy rates, and bilateral rate differentials.")
    profile_rows = [{
        "Bank": f"{item['Currency']} · {item['Central bank']}",
        "Policy (%)": item["Policy rate (%)"], "Rate date": item["Rate date"], "Rate status": item["Rate status"],
        "Inflation (% YoY)": item["Inflation (% YoY)"], "CPI period": item["Inflation period"],
        "Frequency": item["Inflation frequency"], "CPI status": item["Inflation status"],
        "Real rate (%)": item["Indicative real rate (%)"], "3M direction": item["3M direction"],
    } for item in snapshot.values()]
    table(profile_rows, {"Policy (%)": "%.3f", "Inflation (% YoY)": "%.2f", "Real rate (%)": "%.2f"})
    st.caption(f"Indicative real rates use backward-looking headline inflation. {POLICY_SOURCE} {INFLATION_SOURCE}")

    left, right = st.columns([1, 1])
    with left:
        section("Bilateral policy differentials")
        aligned = pd.concat(policies, axis=1, sort=True)
        date, matrix = differential_matrix(aligned)
        if date is None:
            st.info("A complete matrix requires a common observation date for all five currencies.")
        else:
            st.caption(f"{date:%d %b %Y} · Latest shared date · Rows are base currencies, columns are quote currencies")
            show_chart(differential_heatmap(matrix), POLICY_SOURCE)
    with right:
        section("Recent changes")
        table([{key: item[key] for key in ("Currency", "3M (bp)", "6M (bp)", "12M (bp)", "3M direction", "Rate date")}
               for item in snapshot.values()], {horizon: "%+.1f" for horizon in ("3M (bp)", "6M (bp)", "12M (bp)")})
        st.caption("Direction reflects the three-month net change. Earlier reference rates use observations within seven days before each calendar anchor.")

    section("Policy and inflation history")
    currency = st.selectbox("Central bank profile", tuple(BANKS), format_func=lambda key: f"{key} · {BANKS[key][0]}")
    name, policy, inflation, instrument = BANKS[currency]
    st.write(f"**{name}** · {instrument} · {FEED_BY_KEY[inflation].label}")
    description = {
        "USD": "The rate averages the two observed FOMC target limits. The effective federal funds rate is a separate market measure.",
        "EUR": "The deposit facility rate applies to overnight deposits with the Eurosystem.",
        "GBP": "BIS reports the official Bank Rate.",
        "JPY": "BIS follows the operating framework in force. The 2013–2016 interval without an adopted policy rate remains a gap.",
        "AUD": "BIS reports the cash rate target. The inflation series is quarterly.",
    }
    st.write(description[currency])
    rate, cumulative, prices = st.tabs(("Policy rate", "Cumulative change", "Headline inflation"))
    series = policies[currency]
    colors = {name: BANK_COLORS[currency]}
    with rate:
        show_history({name: series}, "Policy rate (% per year)", POLICY_SOURCE, stepped=True, colors=colors)
    with cumulative:
        valid = series.dropna()
        if valid.empty:
            st.info("No verified policy observations are available.")
        else:
            show_history({name: basis_points(series - valid.iloc[0])}, "Change from first observation (bp)",
                         POLICY_SOURCE, stepped=True, colors=colors)
            st.caption(f"Base observation {valid.index[0]:%d %b %Y}. Values show the net change from that date.")
    with prices:
        show_history({name: data[inflation].values}, "Headline inflation (% YoY)", INFLATION_SOURCE,
                     colors=colors, period_label=True)


def relationship_findings(panels):
    summaries = []
    for pair, panel in panels.items():
        correlation, n = pearson_correlation(panel)
        summaries.append({"Pair": pair, "Pearson r": correlation, "Paired months": n})
    available = [item for item in summaries if pd.notna(item["Pearson r"])]
    if len(available) >= 2:
        ranked = sorted(available, key=lambda item: abs(item["Pearson r"]), reverse=True)
        strongest, weakest = ranked[0], ranked[-1]
        st.write(
            f"By absolute Pearson correlation, **{strongest['Pair']}** had the strongest observed "
            f"relationship (r = {strongest['Pearson r']:+.3f}, {strongest['Paired months']} months) "
            f"and **{weakest['Pair']}** the weakest (r = {weakest['Pearson r']:+.3f}, "
            f"{weakest['Paired months']} months). Available months can differ across pairs."
        )
    elif not available:
        st.info("No pair has enough varying, aligned observations in the selected months.")
    table(summaries, {"Pearson r": "%+.3f"})


def regression_results(regression):
    st.caption(f"R² {regression.r_squared:.4f} · Adjusted R² {regression.adjusted_r_squared:.4f} · {regression.n} observations")
    table(regression.coefficients.reset_index(), {
        "Coefficient": "%+.5f", "HAC SE": "%.5f", "p-value": "%.4g", "95% CI lower": "%+.5f", "95% CI upper": "%+.5f",
    })


def download(label, records, name):
    st.download_button(label, records.to_csv().encode(), file_name=f"{EXPORT_PREFIX}-{name}", mime="text/csv")


def comparison_findings(comparisons):
    rows = []
    for pair, comparison in comparisons.items():
        if comparison is None:
            continue
        scores = comparison.metrics.set_index("Model")
        if MACRO_MODEL in scores.index and RATE_MODEL in scores.index:
            rows.append({
                "Pair": pair, "Holdout months": scores.at[MACRO_MODEL, "Test n"],
                "Macro RMSE (pp)": scores.at[MACRO_MODEL, "RMSE (pp)"],
                "Nominal RMSE (pp)": scores.at[RATE_MODEL, "RMSE (pp)"],
                "Mean RMSE (pp)": scores.at[MEAN_MODEL, "RMSE (pp)"],
                "Macro OOS R²": scores.at[MACRO_MODEL, "OOS R²"],
            })
    if not rows:
        st.info("No matched macro comparisons are available in the selected months.")
        return
    nominal_wins = sum(row["Macro RMSE (pp)"] < row["Nominal RMSE (pp)"] for row in rows)
    mean_wins = sum(row["Macro RMSE (pp)"] < row["Mean RMSE (pp)"] for row in rows)
    st.write(f"The macro model reduced holdout RMSE for **{nominal_wins} of {len(rows)} pairs** "
             f"against the nominal model and **{mean_wins} of {len(rows)} pairs** against the training mean.")
    table(rows, {key: "%.4f" for key in ("Macro RMSE (pp)", "Nominal RMSE (pp)", "Mean RMSE (pp)", "Macro OOS R²")})
    st.caption("The models share observations within each pair. Date coverage and eligible terms can differ across pairs.")


def macro_findings(panel, pair, comparisons):
    section("Research findings")
    factors = factor_correlations(panel)
    observed = factors.dropna(subset=["Pearson r"])
    if not observed.empty:
        strongest = observed.loc[observed["Pearson r"].abs().idxmax()]
        st.write(
            f"**{pair}** had its largest absolute lagged correlation with "
            f"**{strongest['Predictor'].replace('Prior month ', '', 1)}** "
            f"(r = {strongest['Pearson r']:+.3f}, {strongest['Paired months']} paired months)."
        )
    else:
        st.info("No lagged factors have enough varying observations in the selected months.")
    table(factors, {"Pearson r": "%+.3f"})
    st.caption("Pairwise correlations compare prior-month factors with the following monthly FX return. "
               "The real-rate spread is descriptive. It equals nominal spread minus inflation spread.")
    section("Did the extra factors help?")
    comparison_findings(comparisons)


def model_comparison_view(comparison):
    section("Matched chronological holdout")
    if comparison is None:
        st.info("The selected dates do not provide 24 training and six holdout observations.")
        return
    metrics = comparison.metrics
    dates = metrics.iloc[0]
    st.write(
        f"**Train** {dates['Train start']} to {dates['Train end']} ({dates['Train n']} months) · "
        f"**Holdout** {dates['Test start']} to {dates['Test end']} ({dates['Test n']} months)"
    )
    st.caption("The earliest 80% of eligible observations fit each model. Each displayed model uses the same calendar and holdout.")
    if comparison.note:
        st.info(comparison.note)
    if comparison.omitted_terms:
        st.caption(f"Unavailable macro inputs in the full history — {', '.join(comparison.omitted_terms)}.")
    if comparison.macro_terms:
        st.caption(f"Macro specification — {', '.join(comparison.macro_terms)}.")
    measures = ("Train R²", "Adjusted train R²", "OOS R²", "MAE (pp)", "RMSE (pp)")
    table(metrics[["Model", *measures]], {key: "%.4f" for key in measures})
    st.caption("The training mean sets the OOS R² baseline. A negative score means higher squared error than that benchmark.")
    if comparison.macro_terms:
        macro = metrics.set_index("Model").loc[MACRO_MODEL]
        st.write(f"The macro model’s adjusted training R² was **{macro['Adjusted train R²']:.3f}** "
                 f"and its holdout R² was **{macro['OOS R²']:+.3f}**.")
    holdout = comparison.holdout
    calendar = pd.period_range(holdout.index.min(), holdout.index.max(), freq="M")
    plotted = holdout.reindex(calendar).set_axis(calendar.to_timestamp("M"))
    show_history(
        {"Observed": plotted[FX_RETURN], **{name: plotted[name] for name in metrics["Model"]}},
        "Monthly FX log return (%)", f"{FX_SOURCE} {MACRO_SOURCE}", period_label=True,
        colors={"Observed": "#173E39", MEAN_MODEL: "#6F6E64", RATE_MODEL: "#64899A", MACRO_MODEL: "#B66A49"},
        height=315,
    )
    with st.expander("Coefficients and HAC inference"):
        table(comparison.coefficients[["Model", "Term", "Coefficient", "HAC SE", "p-value",
                                       "95% CI lower", "95% CI upper"]], {
            "Coefficient": "%+.5f", "HAC SE": "%.5f", "p-value": "%.4g",
            "95% CI lower": "%+.5f", "95% CI upper": "%+.5f",
        })
        st.caption("Newey–West standard errors use three calendar lags and a finite-sample correction. "
                   "Intervals and p-values describe the training fit and are unadjusted for multiple comparisons.")
    st.caption("The timing buffers are release proxies. Current historical downloads can contain revisions, and they lack point-in-time vintages.")


def historical_windows_view(windows, pair):
    section("Historical research windows")
    st.write("The windows are calendar groupings chosen in advance. Results reflect the overlap with the selected month range.")
    if windows.empty:
        st.info("The selected months do not overlap a predefined window with FX data.")
        return
    labels = {
        "Sovereign debt crisis": "European sovereign debt crisis · 2010–2012",
        "COVID-19 disruption": "COVID-19 market disruption · 2020",
        "Global tightening": "Global monetary tightening · 2022–2023",
        "Recent policy": "Recent monetary policy · 2024 onward",
    }
    left, right = st.columns(2)
    with left:
        selection = st.selectbox("Historical window", ("All windows", *RESEARCH_WINDOWS),
                                 format_func=lambda key: labels.get(key, key))
    with right:
        feature = st.selectbox("Correlate with FX returns", ("Monthly change in nominal spread", *DIAGNOSTIC_TERMS))
    contemporaneous = feature == "Monthly change in nominal spread"
    correlation = "Spread change / FX r" if contemporaneous else f"{feature} / FX r"
    count = "Paired months" if contemporaneous else f"{feature} paired months"
    correlations = windows.pivot(index="Research window", columns="Pair", values=correlation)
    grid = correlations.reindex(index=list(RESEARCH_WINDOWS), columns=PAIRS)
    if grid.notna().any().any():
        show_chart(window_correlation_chart(grid), FX_SOURCE if contemporaneous else f"{FX_SOURCE} {MACRO_SOURCE}")
    if selection == "All windows":
        zoned = windows.loc[windows["Pair"].eq(pair)]
    else:
        zoned = windows.loc[windows["Research window"].eq(selection)]
    summary_columns = ["Research window", "Pair", "First month", "Last month", "FX months",
                       "Observed FX log return (%)", "Annualized volatility (%)", "Mean spread (bp)",
                       "Spread months", correlation, count]
    table(zoned[summary_columns].rename(columns={correlation: "Pearson r", count: "Paired months"}), {
        "Observed FX log return (%)": "%+.2f", "Annualized volatility (%)": "%.2f",
        "Mean spread (bp)": "%+.1f", "Pearson r": "%+.3f",
    })
    observed = zoned.dropna(subset=[correlation])
    if len(observed) >= 2:
        strongest = observed.loc[observed[correlation].abs().idxmax()]
        st.write(f"The largest absolute correlation in this view was **{strongest['Pair']}** in "
                 f"**{strongest['Research window']}** (r = {strongest[correlation]:+.3f}, "
                 f"{strongest[count]} paired months).")
    st.caption("FX log returns sum observed months. Volatility is the monthly sample standard deviation × √12. "
               "The spread is the mean of available end-period observations. Short windows and small samples limit comparisons.")
    download("Historical window statistics", windows.set_index(["Research window", "Pair"]), "historical-windows.csv")


def market_history_view(panel, pair, unit, policies, data, start, end, selected, correlations, model):
    section("FX performance and rate divergence")
    if panel["FX fixing"].notna().any():
        chart_data = panel.set_axis(panel.index.to_timestamp("M"))
        show_chart(fx_divergence_chart(chart_data["FX fixing"], chart_data[SPREAD], unit), FX_SOURCE)
    else:
        st.info("No comparable monthly fixings are available in this range.")
    with st.expander("Daily reference rates and policy spread"):
        first, last = start.start_time, end.end_time
        days = data[pair].values
        show_history({pair: days.loc[first:last] if not days.empty else days}, unit,
                     "Source — Federal Reserve H.10 via FRED.")
        base, quote = pair.split("/")
        daily = policy_spread(policies[base], policies[quote])
        show_history({pair: basis_points(daily.loc[first:last] if not daily.empty else daily)},
                     "Base − quote (bp)", POLICY_SOURCE, stepped=True)
    section("Contemporaneous policy and FX relationships")
    relationship_findings(selected)
    show_history(
        {label: values.set_axis(values.index.to_timestamp("M")) for label, values in correlations.items()},
        "Rolling Pearson correlation", FX_SOURCE, period_label=True,
    )
    st.caption("Rolling windows require 12 or 36 consecutive paired months with variation in both series.")
    with st.expander("Contemporaneous OLS and fitted line"):
        if model is None:
            st.info("OLS requires at least three complete, varying pairs of observations.")
        else:
            regression_results(model)
            show_chart(regression_chart(paired_sample(panel, SPREAD_CHANGE), SPREAD_CHANGE, FX_RETURN, model,
                                       "Monthly change in policy differential (bp)"), FX_SOURCE)
            st.caption("OLS fits FX returns against spread changes for the same month. Inference uses calendar HAC standard errors.")


def fx_research(data, today, policies):
    st.header("FX Research")
    controls = st.columns([1, 2])
    with controls[0]:
        pair = st.selectbox("Currency pair", PAIRS)
    with controls[1]:
        bounds = st.date_input("Month range", value=(START.date(), (today.replace(day=1) - pd.Timedelta(days=1)).date()),
                               min_value=START.date(), max_value=today.date())
    if len(bounds) != 2:
        st.info("Choose a start and end date to run the research.")
        return
    start, end = (pd.Timestamp(day).to_period("M") for day in bounds)
    base, quote = pair.split("/")
    unit = FEED_BY_KEY[pair].units
    inflation = {currency: (data[bank[2]].values, FEED_BY_KEY[bank[2]].frequency)
                 for currency, bank in BANKS.items()}
    market = {key: data[key].values for key in MACRO_FEED_KEYS}
    panels = research_panels({key: data[key].values for key in PAIRS}, policies, inflation, market, today)
    selected = {key: panel.loc[start:end] for key, panel in panels.items()}
    panel = selected[pair]
    comparisons = {
        key: compare_models(current, tuple(term for term in EXTRA_TERMS if panels[key][term].notna().any()))
        for key, current in selected.items()
    }
    comparison = comparisons[pair]
    close = observation(data, pair, today)
    spread = policy_spread(policies[base], policies[quote]).dropna()
    nominal = (f"{basis_points(spread.iloc[-1]):+.1f} bp at {spread.index[-1]:%d %b %Y}"
               if not spread.empty else "unavailable")
    fixing = (f"{close['Latest']:,.4f} {unit} at {close['Observation']} · {close['Status']}"
              if pd.notna(close["Latest"]) else "unavailable")
    if not spread.empty and (today - spread.index[-1]).days > 10:
        nominal = f"{nominal} · Stale"
    st.write(f"**Latest fixing** {fixing}  |  **{base} − {quote} policy spread** {nominal}")
    st.caption("Positive returns indicate base-currency appreciation. Research uses complete calendar months.")
    with st.expander("Macro inputs and freshness"):
        table([{"Series": FEED_BY_KEY[key].label, "Unit": FEED_BY_KEY[key].units, **observation(data, key, today)}
               for key in MACRO_FEED_KEYS], {"Latest": "%.2f"})
        st.caption(MACRO_SOURCE)
    correlations = rolling_correlations(panel)
    model = explanatory_regression(panel)
    findings, models, windows, history = st.tabs(("Findings", "Model comparison", "Historical windows", "Market history"))
    with findings:
        macro_findings(panel, pair, comparisons)
    with models:
        model_comparison_view(comparison)
    with windows:
        historical_windows_view(window_statistics(selected), pair)
    with history:
        market_history_view(panel, pair, unit, policies, data, start, end, selected, correlations, model)

    section("Research downloads")
    stem = pair.replace("/", "-")
    cols = st.columns(3)
    with cols[0]:
        download("Monthly analytical data", panel.join(correlations).assign(Pair=pair), f"{stem}-monthly.csv")
    with cols[1]:
        records = []
        if comparison is not None:
            records.append(comparison.coefficients.merge(comparison.metrics, on="Model"))
        if model is not None:
            records.append(model.coefficients.reset_index().assign(
                Model="Contemporaneous OLS", **{"Train n": model.n, "Train R²": model.r_squared,
                                               "Adjusted train R²": model.adjusted_r_squared},
            ))
        if records:
            download("Regression results", pd.concat(records, ignore_index=True).assign(
                Pair=pair, **{"Selected start": str(start), "Selected end": str(end)},
            ).set_index(["Model", "Term"]), f"{stem}-regression.csv")
    with cols[2]:
        if comparison is not None:
            predictions = comparison.holdout[comparison.metrics["Model"].tolist()]
            audit = panel.loc[predictions.index]
            download("Holdout predictions", audit.join(predictions).assign(Pair=pair), f"{stem}-holdout.csv")


def methodology(data, today):
    st.header("Methodology")
    section("Rates and policy divergence")
    st.markdown(
        "- **Nominal differential.** (Base policy rate − quote policy rate) × 100 in basis points. "
        "The matrix uses the latest same-date values across all five banks. The Fed midpoint averages its two published target bounds.\n"
        "- **Indicative real rate.** Latest policy rate − latest year-over-year headline CPI or HICP. "
        "Asynchronous monthly or quarterly inflation is a backward-looking approximation of the real policy setting. "
        "The calculation uses observed inflation and carries no inference about expected real yields. "
        "US inflation is 100 × (CPI-U ÷ CPI-U 12 months earlier − 1).\n"
        "- **Policy changes.** The 3-, 6-, and 12-month changes compare the latest observation with the last value "
        "on or up to seven days before each calendar anchor. The 3-month sign determines direction. "
        "Cumulative change compares each observed rate with that bank’s first valid observation."
    )
    section("Monthly FX statistics")
    st.markdown(
        "- **Fixings and alignment.** Each complete calendar month uses its last H.10 fixing within seven days of month-end. "
        "Both policy rates must share a date within the same month, strictly before the fixing and at most seven days earlier. "
        "Missing policy and FX observations remain gaps.\n"
        "- **Returns and changes.** FX return = 100 × ln(current fixing ÷ preceding month’s fixing). "
        "Rate changes subtract the preceding month’s differential in basis points. Both require consecutive months. "
        "Months before the selected range can supply the first return, change, or lag.\n"
        "- **Contemporaneous relationships.** Pearson correlation and OLS use complete aligned monthly pairs. "
        "Rolling windows require 12 or 36 consecutive paired months. R² measures fit in the selected sample. "
        "The OLS slope is expressed in percentage points of FX log return per basis point of spread change."
    )
    section("Macro factors and model comparison")
    st.markdown(
        "- **Fixed specifications.** The nominal model uses only the prior-month policy differential. "
        "The macro model adds the lagged inflation differential, VIX level, change in the US 10-year yield, and WTI log return. "
        "All use an intercept. The indicative real differential equals nominal minus inflation and appears only in descriptive comparisons.\n"
        "- **Reference periods and release proxies.** For inflation, use the latest dated reference period available at the FX fixing "
        "under buffers of 45 days after month-end or 60 days after quarter-end. Reference periods expire after 100 or 160 days, respectively. "
        "The base and quote economies can have different reference periods.\n"
        "- **Market inputs.** Sample within 14 calendar days before the fixing in the same month, with buffers of two weekdays "
        "for VIX and the Treasury yield and five for WTI. The weekday offsets ignore holidays. Yield changes in bp and WTI log "
        "returns in percent use consecutive months. Oil log returns require positive endpoints. All predictors are shifted one calendar month.\n"
        "- **Matched validation.** The first 80% of common complete cases fit each model, with at least 24 training and six holdout months. "
        "The training-mean forecast sets the benchmark. OOS R² is one minus the ratio of model to benchmark squared error. "
        "MAE and RMSE are in percentage points of FX log return. Factors with no full-history coverage are omitted and disclosed. "
        "When a macro model cannot be estimated, the nominal model and mean benchmark can use their own matched sample.\n"
        "- **Inference.** Coefficients use OLS. Newey–West standard errors use Bartlett weights and three calendar-month lags, "
        "with a finite-sample correction. The two-sided p-values and 95% intervals are unadjusted for multiple comparisons."
    )
    section("Predefined historical windows")
    st.write("The research windows cover the European sovereign debt crisis (2010–2012), COVID-19 disruption (2020), "
             "global monetary tightening (2022–2023), and recent policy developments (2024 onward). "
             "Their bounds are set by calendar date. The table shows observed monthly log-return sums, annualized "
             "sample volatility, mean available policy spreads, and Pearson correlations with usable sample counts.")
    st.write("The historical downloads can reflect revisions and do not establish original release timestamps or point-in-time availability. "
             "The models are exploratory. Their results do not establish causality or provide trading recommendations.")
    section("Sources, refresh, and coverage")
    st.write("Observation dates identify the source day or reference period. Retrieval timestamps record UTC validation times. "
             "Daily series are marked stale after 10 days, monthly after 50 days from month-end, and quarterly after 75 days from quarter-end. "
             "A failed update may use the previously validated download with its original timestamp.")
    st.write("The BoJ gap from 4 April 2013 through 20 September 2016 is excluded from policy analytics. "
             "The October 2025 US CPI gap carries through to October 2026 year-over-year inflation.")
    inventory = []
    for feed in FEEDS:
        item = observation(data, feed.key, today)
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


st.set_page_config(page_title=PUBLICATION_NAME, layout="wide", initial_sidebar_state="collapsed")
st.html((Path(__file__).parent / "assets" / "terminal.css").read_text())
# Streamlit controls the tab title. Set publication tags in the browser's document head.
st.html(
    f'<header class="mp-masthead"><div class="mp-wordmark">{escape(PUBLICATION_NAME)}</div>'
    f'<div class="mp-subtitle">{escape(PUBLICATION_SUBTITLE)}</div></header>'
    """<script>
    (() => {
        const wordmark = document.querySelector(".mp-wordmark").textContent;
        const subtitle = document.querySelector(".mp-subtitle").textContent;
        for (const [attribute, key, content] of [
            ["name", "application-name", wordmark],
            ["name", "description", subtitle],
            ["property", "og:title", wordmark],
            ["property", "og:description", subtitle],
            ["property", "og:site_name", wordmark],
        ]) {
            const tag = document.head.querySelector(`meta[${attribute}="${key}"]`) ||
                document.head.appendChild(document.createElement("meta"));
            tag.setAttribute(attribute, key);
            tag.content = content;
        }
    })();
    </script>""",
    unsafe_allow_javascript=True,
)
nav_col, refresh_col = st.columns([5, 1], vertical_alignment="center")
with nav_col:
    page = st.radio("Research navigation", PAGES, horizontal=True, label_visibility="collapsed")
with refresh_col, st.popover("Data refresh"):
    st.caption("Automatic cache lifetime is one hour. Refresh to check public feeds now.")
    if st.button("Refresh source data"):
        with st.spinner("Checking public data feeds…"):
            st.session_state["refreshed_data"] = (monotonic(), load_all(force=True))
            dashboard_data.clear()
with st.spinner("Loading historical observations…"):
    refreshed = st.session_state.get("refreshed_data")
    if refreshed and monotonic() - refreshed[0] < CACHE_TTL.total_seconds():
        data = refreshed[1]
    else:
        data = dashboard_data()
today = pd.Timestamp(datetime.now(timezone.utc).date())
errors = {key: obs.error for key, obs in data.items() if obs.error and key != "fed"}
if errors:
    with st.expander(f"Data feed issues · {len(errors)}", expanded=True):
        for key, error in errors.items():
            st.write(f"**{FEED_BY_KEY[key].label}** · {error}")
if data["fed"].error and not (data["fed_lower"].error or data["fed_upper"].error):
    st.warning(f"Fed target range midpoint unavailable · {data['fed'].error}")

policies = {currency: data[bank[1]].values for currency, bank in BANKS.items()}
snapshot = monetary_snapshot(data, today)
if page == "Market Overview":
    market_overview(data, today, snapshot, policies)
elif page == "Central Banks":
    central_banks(data, snapshot, policies)
elif page == "FX Research":
    fx_research(data, today, policies)
else:
    methodology(data, today)

st.html(
    f'<footer class="mp-footer"><strong>{escape(PUBLICATION_NAME)}</strong>'
    f'<span>{escape(PUBLICATION_SUBTITLE)}</span></footer>'
)
