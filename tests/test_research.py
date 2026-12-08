"""Regression, chronology and missing-data checks for the policy and FX models."""

import numpy as np
import pandas as pd
import pytest

from src.analytics import (
    basis_points, differential_matrix, policy_direction, policy_spread, real_policy_rate,
    recent_policy_changes,
)
from src.research import (
    FX_RETURN, LAGGED_SPREAD, SPREAD, SPREAD_CHANGE, explanatory_regression, monthly_fx_panel,
    pearson_correlation, predictive_regression, rolling_correlations,
)


def history(dates, values):
    return pd.Series(values, index=pd.to_datetime(dates), dtype=float)


def test_basis_points_and_real_rate_preserve_negative_values_and_missing_values():
    assert basis_points(1) == 100
    assert basis_points(-0.25) == -25
    assert real_policy_rate(0.1, 2.3) == pytest.approx(-2.2)
    assert real_policy_rate(2, -1) == 3
    assert np.isnan(real_policy_rate(np.nan, 2))
    assert np.isnan(real_policy_rate(2, np.nan))


@pytest.mark.parametrize(("pair", "expected"), [
    ("EUR/USD", -150), ("GBP/USD", 50), ("USD/JPY", 325), ("AUD/USD", 75),
])
def test_rate_differential_signs(pair, expected):
    rates = {"USD": 4, "EUR": 2.5, "GBP": 4.5, "JPY": .75, "AUD": 4.75}
    base, quote = pair.split("/")
    day = ["2025-01-02"]
    result = policy_spread(history(day, [rates[base]]), history(day, [rates[quote]]))
    assert basis_points(result.iloc[0]) == expected


def test_matrix_is_antisymmetric_and_does_not_mix_dates():
    rates = pd.DataFrame({
        "USD": [4, 3.75], "EUR": [2.5, 2.25], "GBP": [4.5, 4.25],
        "JPY": [.75, np.nan], "AUD": [4.75, 4.5],
    }, index=pd.date_range("2025-01-02", periods=2))
    date, matrix = differential_matrix(rates)
    assert date == pd.Timestamp("2025-01-02")
    assert matrix.shape == (5, 5)
    assert matrix.at["USD", "JPY"] == 325
    np.testing.assert_allclose(matrix, -matrix.T)
    np.testing.assert_allclose(matrix.to_numpy().diagonal(), 0)
    missing_date, missing = differential_matrix(rates.iloc[1:])
    assert missing_date is None and missing.isna().all().all()


def test_policy_changes_use_calendar_anchors_and_reject_older_observations():
    policy = history(["2023-12-28", "2024-01-02", "2024-06-20", "2024-09-30", "2024-12-31"],
                     [2.5, 2.75, 3.25, 3.5, 3.25])
    changes = recent_policy_changes(policy)
    assert changes[3] == -25
    assert changes[12] == 75
    assert np.isnan(changes[6])
    assert [policy_direction(value) for value in [-25, 0, 25, np.nan]] == [
        "Easing", "Unchanged", "Tightening", "Unavailable",
    ]


def test_monthly_returns_and_spreads_use_strictly_prior_shared_dates():
    fx = history(["2024-01-31", "2024-02-29", "2024-03-28", "2024-04-30"], [1, 1.1, 1.05, 1.2])
    base = history(["2024-01-30", "2024-01-31", "2024-02-27", "2024-02-28", "2024-03-27"],
                   [4, 9, 3, 7, 5])
    quote = history(["2024-01-30", "2024-01-31", "2024-02-27", "2024-03-27"], [2, 1, 2, 2])
    panel = monthly_fx_panel(fx, base, quote, pd.Timestamp("2024-04-30"))
    assert panel.index.astype(str).tolist() == ["2024-01", "2024-02", "2024-03"]
    feb = panel.loc["2024-02"]
    assert feb[FX_RETURN] == pytest.approx(100 * np.log(1.1))
    assert feb[SPREAD] == 100 and feb[SPREAD_CHANGE] == -100 and feb[LAGGED_SPREAD] == 200
    assert feb["Policy observation date"] == pd.Timestamp("2024-02-27")
    assert feb["Predictor observation date"] < feb["Return start date"] < feb["FX observation date"]
    assert panel.loc["2024-03", FX_RETURN] == pytest.approx(100 * np.log(1.05 / 1.1))


def test_unsupported_policy_and_fx_months_stay_missing():
    fx = history(["2024-01-31", "2024-02-15", "2024-03-28", "2024-04-30"], [1, 1.1, .9, 1.0])
    base = history(["2024-01-29", "2024-03-20", "2024-04-29"], [4, 4.25, 4.5])
    quote = history(["2024-01-29", "2024-03-20", "2024-04-29"], [2.5, 2.5, 2.5])
    panel = monthly_fx_panel(fx, base, quote, pd.Timestamp("2024-05-01"))
    assert np.isnan(panel.loc["2024-02", "FX fixing"])
    assert np.isnan(panel.loc["2024-03", FX_RETURN])
    assert np.isnan(panel.loc["2024-03", SPREAD])
    assert np.isnan(panel.loc["2024-04", SPREAD_CHANGE])
    assert np.isnan(panel.loc["2024-04", LAGGED_SPREAD])
    assert panel.loc["2024-04", FX_RETURN] == pytest.approx(100 * np.log(1 / .9))


def test_monthly_panel_handles_unavailable_sources():
    empty = pd.Series(dtype=float)
    assert monthly_fx_panel(empty, empty, empty, pd.Timestamp("2024-05-01")).empty
    fx = history(["2024-01-31", "2024-02-29"], [1, 1.1])
    panel = monthly_fx_panel(fx, empty, empty, pd.Timestamp("2024-05-01"))
    assert panel[SPREAD].isna().all()
    assert panel[FX_RETURN].notna().sum() == 1


def sample_frame():
    x = np.arange(60, dtype=float)
    y = 2 + .3 * x + np.tile([1, -2, 1], 20)
    return pd.DataFrame({
        SPREAD_CHANGE: x, FX_RETURN: y, LAGGED_SPREAD: x,
    }, index=pd.period_range("2015-01", periods=len(x), freq="M"))


def test_ols_and_pearson_match_known_coefficients_and_sample():
    panel = sample_frame()
    model = explanatory_regression(panel)
    assert model.n == 60
    assert model.coefficients.at["Intercept", "Coefficient"] == pytest.approx(2)
    assert model.coefficients.at[SPREAD_CHANGE, "Coefficient"] == pytest.approx(.3)
    term = model.coefficients.loc[SPREAD_CHANGE]
    assert term["95% CI lower"] < .3 < term["95% CI upper"]
    assert term["p-value"] < .01
    correlation, n = pearson_correlation(panel)
    assert n == 60
    assert model.r_squared == pytest.approx(correlation ** 2)


def test_rolling_windows_require_consecutive_paired_months_and_variation():
    panel = sample_frame()
    panel.loc["2016-01", SPREAD_CHANGE] = np.nan
    rolling = rolling_correlations(panel)
    assert rolling["12-month"].first_valid_index() == pd.Period("2015-12", freq="M")
    assert rolling.loc["2016-01":"2016-12", "12-month"].isna().all()
    window = panel.loc["2016-02":"2017-01"]
    assert rolling.loc["2017-01", "12-month"] == pytest.approx(window[SPREAD_CHANGE].corr(window[FX_RETURN]))
    assert rolling["36-month"].first_valid_index() == pd.Period("2019-01", freq="M")
    assert rolling_correlations(panel.assign(**{SPREAD_CHANGE: 4})).isna().all().all()
    omitted = rolling_correlations(panel.drop(index=pd.Period("2016-01", freq="M")))
    pd.testing.assert_frame_equal(omitted, rolling)


def test_predictive_model_is_chronological_and_holdout_targets_do_not_affect_fit():
    panel = sample_frame()
    result = predictive_regression(panel)
    assert result.metrics["Training months"] == 48
    assert result.metrics["Test months"] == 12
    assert result.metrics["Train end"] < result.metrics["Test start"]
    assert result.metrics["Test RMSE (pp)"] == pytest.approx(np.sqrt(2))
    assert result.metrics["Test MAE (pp)"] == pytest.approx(4 / 3)
    assert result.metrics["OOS R² vs. train mean"] > .95

    panel.loc[result.predictions.index, FX_RETURN] += 1000
    changed = predictive_regression(panel)
    pd.testing.assert_frame_equal(result.regression.coefficients, changed.regression.coefficients)
    pd.testing.assert_series_equal(result.predictions["Predicted FX log return (%)"],
                                   changed.predictions["Predicted FX log return (%)"])
    assert changed.metrics["Test RMSE (pp)"] > result.metrics["Test RMSE (pp)"]


def test_regression_rejects_degenerate_samples_and_drops_missing_values():
    panel = sample_frame()
    assert explanatory_regression(panel.assign(**{SPREAD_CHANGE: 1})) is None
    assert predictive_regression(panel.head(20)) is None
    panel.iloc[0, panel.columns.get_loc(FX_RETURN)] = np.nan
    panel.iloc[1, panel.columns.get_loc(SPREAD_CHANGE)] = np.inf
    assert explanatory_regression(panel).n == 58
    assert pearson_correlation(panel)[1] == 58
