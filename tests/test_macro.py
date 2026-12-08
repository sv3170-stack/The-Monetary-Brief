"""Tests for release timing, matched forecast validation and research windows."""

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from src.data import FEED_BY_KEY, Observation, freshness, parse_feed
from src.macro import (
    EXTRA_TERMS, INFLATION, MACRO_MODEL, MARKET_FACTORS, MEAN_MODEL, OIL_RETURN, RATE_MODEL,
    REAL, VIX, YIELD_CHANGE, compare_models, daily_as_of, factor_correlations, inflation_as_of,
    lagged, macro_features, window_statistics,
)
from src.research import (
    FX_RETURN, LAGGED_SPREAD, SPREAD, SPREAD_CHANGE, fit_ols, monthly_fx_panel, regression_summary,
)


def series(dates, values):
    return pd.Series(values, index=pd.to_datetime(dates), dtype=float)


def fixings(dates):
    index = pd.to_datetime(dates)
    return pd.Series(index, index=index.to_period("M").rename("Month"))


@pytest.mark.parametrize(("frequency", "reference", "eligible", "next_day", "old"), [
    ("Monthly", "2020-01-01", "2020-03-16", "2020-03-17", "2020-06-30"),
    ("Quarterly", "2020-01-01", "2020-05-30", "2020-05-31", "2020-10-31"),
])
def test_inflation_proxy_excludes_release_day_and_expired_reference(
    frequency, reference, eligible, next_day, old,
):
    values = series([reference], [2])
    for day in (eligible, old):
        assert inflation_as_of(values, frequency, fixings([day]))["Inflation"].isna().all()
    eligible_row = inflation_as_of(values, frequency, fixings([next_day])).iloc[0]
    assert eligible_row["Inflation"] == 2
    assert eligible_row["Availability proxy"] == pd.Timestamp(eligible)


def test_market_buffer_respects_weekdays_same_month_and_age():
    dates = fixings(["2020-02-28", "2020-03-31", "2020-04-30"])
    values = series(["2020-02-25", "2020-02-27", "2020-03-16", "2020-03-31"], [10, 999, 11, 999])
    dated = daily_as_of(values, dates, weekdays=2)
    assert dated.loc["2020-02", "Value"] == 10
    assert dated.loc["2020-02", "Date"] == pd.Timestamp("2020-02-25")
    assert dated.loc["2020-03":, "Value"].isna().all()


def test_macro_features_preserve_periods_signed_oil_and_lag_dates():
    dates = ["2020-03-31", "2020-04-30", "2020-05-29", "2020-06-30", "2020-07-31"]
    fx = series(dates, [1.0, 1.1, 1.2, 1.3, 1.4])
    base = series(["2020-03-30", "2020-04-29", "2020-05-28", "2020-07-30"], [3] * 4)
    quote = base - 1
    monthly = monthly_fx_panel(fx, base, quote, pd.Timestamp("2020-08-01"))
    market_days = ["2020-03-24", "2020-04-23", "2020-05-21", "2020-06-23", "2020-07-24"]
    market = {
        "vix": series(market_days, [15, 30, 20, 18, 15]),
        "us10y": series(market_days, [1, .8, 1, 1.1, 1.3]),
        "wti": series(market_days, [12, -5, 16, 24, 20]),
    }
    result = macro_features(monthly, (series(["2020-01-01", "2020-04-01"], [2, 2.5]), "Monthly"),
                            (series(["2020-01-01"], [1]), "Quarterly"), market)
    assert result.loc["2020-06", INFLATION] == 150
    assert pd.isna(result.loc["2020-06", REAL])
    assert result.loc["2020-07", lagged(INFLATION)] == 150
    assert result.loc["2020-07", lagged(VIX)] == 18
    assert result.loc["2020-04", YIELD_CHANGE] == pytest.approx(-20)
    assert result.loc["2020-04":"2020-05", OIL_RETURN].isna().all()
    assert result.loc["2020-06", OIL_RETURN] == pytest.approx(100 * np.log(24 / 16))
    assert result.loc["2020-04", "WTI spot (USD per barrel)"] == -5
    row = result.loc["2020-07"]
    assert row[lagged("Quote Availability proxy")] < row["Return start date"] < row["FX observation date"]
    assert row[lagged("US10Y observation date")] < row["Return start date"]
    assert pd.isna(row[LAGGED_SPREAD])


def synthetic_panel():
    rng = np.random.default_rng(113)
    features = (LAGGED_SPREAD, *EXTRA_TERMS)
    panel = pd.DataFrame(rng.normal(size=(75, len(features))), columns=features,
                         index=pd.period_range("2016-01", periods=75, freq="M", name="Month"))
    panel[FX_RETURN] = 1 + panel[LAGGED_SPREAD] + 3 * panel[EXTRA_TERMS[0]] + rng.normal(0, .25, 75)
    panel[lagged(REAL)] = panel[LAGGED_SPREAD] - panel[EXTRA_TERMS[0]]
    return panel


def test_comparison_uses_one_sample_and_training_ignores_holdout_actuals():
    panel = synthetic_panel()
    panel.loc[panel.index[[2, 66]], EXTRA_TERMS[0]] = np.nan
    comparison = compare_models(panel)
    stats = comparison.metrics.set_index("Model")
    assert list(stats.index) == [MEAN_MODEL, RATE_MODEL, MACRO_MODEL]
    assert stats["Train n"].eq(58).all() and stats["Test n"].eq(15).all()
    assert stats["Train end"].max() < stats["Test start"].min()
    assert stats["Test start"].nunique() == stats["Test end"].nunique() == 1
    assert stats.at[MEAN_MODEL, "Train R²"] == stats.at[MEAN_MODEL, "OOS R²"] == 0
    assert stats.at[MACRO_MODEL, "OOS R²"] > .95
    assert stats.at[MACRO_MODEL, "RMSE (pp)"] < stats.at[RATE_MODEL, "RMSE (pp)"]
    assert lagged(REAL) not in comparison.macro_terms
    assert "HAC SE" in comparison.coefficients

    altered = panel.copy()
    altered.loc[comparison.holdout.index, FX_RETURN] += 500
    retest = compare_models(altered)
    pd.testing.assert_frame_equal(retest.coefficients, comparison.coefficients)
    pd.testing.assert_frame_equal(retest.holdout[[RATE_MODEL, MACRO_MODEL, MEAN_MODEL]],
                                  comparison.holdout[[RATE_MODEL, MACRO_MODEL, MEAN_MODEL]])
    assert retest.metrics["RMSE (pp)"].min() > 450


def test_unavailable_factor_fallback_and_rank_deficiency_use_only_comparable_models():
    panel = synthetic_panel()
    panel[EXTRA_TERMS[-1]] = np.nan
    reduced = compare_models(panel, EXTRA_TERMS[:-1])
    assert reduced.omitted_terms == (EXTRA_TERMS[-1],)
    assert MACRO_MODEL in reduced.metrics["Model"].tolist()
    panel[EXTRA_TERMS[-1]] = panel[LAGGED_SPREAD]
    fallback = compare_models(panel)
    assert fallback.note
    assert fallback.metrics["Model"].tolist() == [MEAN_MODEL, RATE_MODEL]
    assert compare_models(panel.iloc[:18]) is None


def test_calendar_hac_matches_standard_hac_on_contiguous_data():
    panel = synthetic_panel()
    predictors = (LAGGED_SPREAD, *EXTRA_TERMS)
    fit = fit_ols(panel, predictors)
    expected = fit.get_robustcov_results(cov_type="HAC", maxlags=3, use_correction=True, use_t=True)
    summary = regression_summary(fit, panel.index)
    np.testing.assert_allclose(summary.coefficients["HAC SE"], expected.bse)
    np.testing.assert_allclose(summary.coefficients["p-value"], expected.pvalues)
    assert summary.adjusted_r_squared == pytest.approx(fit.rsquared_adj)


def test_calendar_hac_preserves_distance_across_missing_months():
    panel = synthetic_panel().iloc[:12].copy()
    panel.index = pd.PeriodIndex(pd.date_range("2010-01-01", periods=len(panel), freq="5MS"), freq="M")
    fit = fit_ols(panel, (LAGGED_SPREAD,))
    expected = fit.get_robustcov_results(cov_type="HC1", use_t=True)
    np.testing.assert_allclose(regression_summary(fit, panel.index).coefficients["HAC SE"], expected.bse)


def test_predefined_windows_clip_to_selection_and_report_actual_sample_counts():
    panel = pd.DataFrame(index=pd.period_range("2010-11", "2025-02", freq="M", name="Month"))
    panel[FX_RETURN] = 1.0
    panel.loc["2020-03", FX_RETURN] = np.nan
    panel[SPREAD] = -25
    panel[SPREAD_CHANGE] = 0
    for term in (LAGGED_SPREAD, *EXTRA_TERMS, lagged(REAL)):
        panel[term] = -1
    results = window_statistics({"EUR/USD": panel}).set_index("Research window")
    assert results.at["Sovereign debt crisis", "First month"] == "2010-11"
    assert results.at["COVID-19 disruption", "FX months"] == 11
    assert results.at["COVID-19 disruption", "Observed FX log return (%)"] == 11
    assert results.at["COVID-19 disruption", "Annualized volatility (%)"] == 0
    assert results.at["Global tightening", "Mean spread (bp)"] == -25
    assert results.at["Recent policy", "Last month"] == "2025-02"
    assert results["Spread change / FX r"].isna().all()


def test_absent_feeds_leave_missing_factors_and_keep_oil_parser_signed():
    empty = pd.Series(dtype=float)
    panel = monthly_fx_panel(empty, empty, empty, pd.Timestamp("2026-12-08"))
    result = macro_features(panel, (empty, "Monthly"), (empty, "Quarterly"),
                            dict.fromkeys(MARKET_FACTORS, empty))
    assert compare_models(result) is None
    assert factor_correlations(result)["Pearson r"].isna().all()

    today = pd.Timestamp("2026-12-08")
    wti = parse_feed(FEED_BY_KEY["wti"], "observation_date,DCOILWTICO\n2020-04-20,-36.98\n", today)
    assert wti.iloc[0] == -36.98
    assert freshness(Observation(wti), "Daily", today) == "Stale"
    assert freshness(Observation(empty), "Daily", today) == "Unavailable"
