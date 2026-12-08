"""Monthly FX research with explicit observation dates and chronological validation."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.analytics import basis_points, policy_spread

FX_RETURN = "FX log return (%)"
SPREAD = "Policy differential (bp)"
SPREAD_CHANGE = "Change in differential (bp)"
LAGGED_SPREAD = "Prior month differential (bp)"


@dataclass(frozen=True)
class Regression:
    coefficients: pd.DataFrame
    r_squared: float
    n: int


@dataclass(frozen=True)
class Prediction:
    regression: Regression
    metrics: dict
    predictions: pd.DataFrame


def monthly_observations(values: pd.Series, label: str) -> pd.DataFrame:
    valid = values.dropna().sort_index()
    valid.index = pd.DatetimeIndex(valid.index, name="Date")
    rows = valid.rename(label).reset_index()
    rows["Month"] = rows["Date"].dt.to_period("M")
    rows = rows.groupby("Month").tail(1).set_index("Month")
    near_end = (rows.index.to_timestamp("M") - rows["Date"]).dt.days <= 7
    return rows.loc[near_end]


def monthly_fx_panel(
    fx: pd.Series, base: pd.Series, quote: pd.Series, as_of: pd.Timestamp,
) -> pd.DataFrame:
    """Use near-month-end closes and policy observations strictly before the fixing."""
    fx_months = monthly_observations(fx.loc[:as_of] if not fx.empty else fx, "FX fixing")
    fx_months = fx_months.loc[fx_months.index < as_of.to_period("M")]
    if fx_months.empty:
        months = pd.PeriodIndex([], freq="M", name="Month")
    else:
        months = pd.period_range(fx_months.index[0], fx_months.index[-1], freq="M", name="Month")
    panel = fx_months.rename(columns={"Date": "FX observation date"}).reindex(months)
    spread = policy_spread(base, quote).dropna()
    panel[SPREAD] = np.nan
    panel["Policy observation date"] = pd.NaT
    for month, fixing_date in panel["FX observation date"].dropna().items():
        earliest = max(month.start_time, fixing_date - pd.Timedelta(days=7))
        eligible = spread.loc[earliest:fixing_date - pd.Timedelta(days=1)] if not spread.empty else spread
        if not eligible.empty:
            panel.loc[month, SPREAD] = basis_points(eligible.iloc[-1])
            panel.loc[month, "Policy observation date"] = eligible.index[-1]

    panel["Return start date"] = panel["FX observation date"].shift(1)
    panel[FX_RETURN] = np.log(panel["FX fixing"]).diff().mul(100)
    panel[SPREAD_CHANGE] = panel[SPREAD].diff()
    panel[LAGGED_SPREAD] = panel[SPREAD].shift(1)
    panel["Predictor observation date"] = panel["Policy observation date"].shift(1)
    return panel


def rolling_correlations(panel: pd.DataFrame, windows=(12, 36)) -> pd.DataFrame:
    if not panel.empty:
        calendar = pd.period_range(panel.index.min(), panel.index.max(), freq="M", name=panel.index.name)
        panel = panel.reindex(calendar)
    correlations = {}
    x, y = panel[SPREAD_CHANGE], panel[FX_RETURN]
    for window in windows:
        corr = x.rolling(window, min_periods=window).corr(y)
        varying = x.rolling(window).std().gt(0) & y.rolling(window).std().gt(0)
        correlations[f"{window}-month"] = corr.where(varying).clip(-1, 1)
    return pd.DataFrame(correlations)


def paired_sample(panel: pd.DataFrame, predictor: str) -> pd.DataFrame:
    return panel[[predictor, FX_RETURN]].replace([np.inf, -np.inf], np.nan).dropna().sort_index()


def pearson_correlation(panel: pd.DataFrame) -> tuple[float, int]:
    sample = paired_sample(panel, SPREAD_CHANGE)
    if len(sample) < 3 or sample.nunique().min() < 2:
        return float("nan"), len(sample)
    return float(sample[SPREAD_CHANGE].corr(sample[FX_RETURN])), len(sample)


def _fit(sample: pd.DataFrame, predictor: str):
    if len(sample) < 3 or sample.nunique().min() < 2:
        return None
    design = sm.add_constant(sample[[predictor]], has_constant="add")
    fit = sm.OLS(sample[FX_RETURN], design).fit()
    return fit


def _summary(fit) -> Regression:
    confidence = fit.conf_int()
    coefficients = pd.DataFrame({
        "Coefficient": fit.params, "p-value": fit.pvalues,
        "95% CI lower": confidence.iloc[:, 0], "95% CI upper": confidence.iloc[:, 1],
    }).rename(index={"const": "Intercept"})
    coefficients.index.name = "Term"
    return Regression(coefficients, float(fit.rsquared), int(fit.nobs))


def explanatory_regression(panel: pd.DataFrame) -> Regression | None:
    fit = _fit(paired_sample(panel, SPREAD_CHANGE), SPREAD_CHANGE)
    return _summary(fit) if fit is not None else None


def predictive_regression(panel: pd.DataFrame) -> Prediction | None:
    sample = paired_sample(panel, LAGGED_SPREAD)
    split = int(len(sample) * 0.8)
    train, test = sample.iloc[:split], sample.iloc[split:]
    if len(train) < 24 or len(test) < 6:
        return None
    fit = _fit(train, LAGGED_SPREAD)
    if fit is None:
        return None
    predicted = fit.predict(sm.add_constant(test[[LAGGED_SPREAD]], has_constant="add"))
    actual = test[FX_RETURN]
    errors = actual - predicted
    mse = float(errors.pow(2).mean())
    benchmark_mse = float((actual - train[FX_RETURN].mean()).pow(2).mean())
    metrics = {
        "Training months": len(train), "Test months": len(test),
        "Train start": str(train.index[0]), "Train end": str(train.index[-1]),
        "Test start": str(test.index[0]), "Test end": str(test.index[-1]),
        "Test RMSE (pp)": np.sqrt(mse), "Test MAE (pp)": errors.abs().mean(),
        "Benchmark RMSE (pp)": np.sqrt(benchmark_mse),
        "OOS R² vs. train mean": 1 - mse / benchmark_mse if benchmark_mse > 0 else np.nan,
    }
    predictions = test.assign(**{
        "Predicted FX log return (%)": predicted,
        "Training mean FX log return (%)": train[FX_RETURN].mean(),
    })
    return Prediction(_summary(fit), metrics, predictions)
