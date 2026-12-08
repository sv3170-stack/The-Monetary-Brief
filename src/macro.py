"""Lagged macro features, comparable holdout models and predefined research windows."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.analytics import basis_points
from src.research import (
    FX_RETURN, LAGGED_SPREAD, SPREAD, pearson_correlation, fit_ols, regression_summary,
)

INFLATION = "Inflation differential (bp)"
REAL = "Indicative real rate differential (bp)"
VIX = "VIX (index points)"
YIELD_CHANGE = "US 10Y yield change (bp)"
OIL_RETURN = "WTI log return (%)"
MARKET_FACTORS = {
    "vix": (VIX, 2),
    "us10y": ("US 10Y yield (%)", 2),
    "wti": ("WTI spot (USD per barrel)", 5),
}
INFLATION_BUFFER = {"Monthly": 45, "Quarterly": 60}
INFLATION_MAX_AGE = {"Monthly": 100, "Quarterly": 160}
RATE_MODEL = "Nominal spread"
MACRO_MODEL = "Macro factors"
MEAN_MODEL = "Training mean"
RESEARCH_WINDOWS = {
    "Sovereign debt crisis": ("2010-01", "2012-12"),
    "COVID-19 disruption": ("2020-01", "2020-12"),
    "Global tightening": ("2022-01", "2023-12"),
    "Recent policy": ("2024-01", None),
}


def lagged(feature):
    return f"Prior month {feature}"


EXTRA_TERMS = tuple(lagged(feature) for feature in (INFLATION, VIX, YIELD_CHANGE, OIL_RETURN))
DIAGNOSTIC_TERMS = (LAGGED_SPREAD, *EXTRA_TERMS, lagged(REAL))


@dataclass(frozen=True)
class ModelComparison:
    metrics: pd.DataFrame
    coefficients: pd.DataFrame
    holdout: pd.DataFrame
    macro_terms: tuple[str, ...]
    omitted_terms: tuple[str, ...]
    note: str | None = None


def inflation_as_of(series: pd.Series, frequency: str, fixings: pd.Series) -> pd.DataFrame:
    """Apply conservative release-date proxies and a finite maximum observation age."""
    reference = series.dropna().sort_index()
    periods = pd.DatetimeIndex(reference.index).to_period("Q" if frequency == "Quarterly" else "M")
    period_ends = periods.to_timestamp(how="end").normalize().astype("datetime64[ns]")
    source = pd.DataFrame({
        "Inflation": reference.to_numpy(),
        "Reference end": period_ends,
        "Availability proxy": period_ends + pd.Timedelta(days=INFLATION_BUFFER[frequency]),
    })
    result = pd.merge_asof(
        fixings.dropna().astype("datetime64[ns]").rename("Fixing").reset_index().sort_values("Fixing"), source,
        left_on="Fixing", right_on="Availability proxy", allow_exact_matches=False,
        tolerance=pd.Timedelta(days=INFLATION_MAX_AGE[frequency] - INFLATION_BUFFER[frequency]),
    )
    return result.drop(columns="Fixing").set_index(fixings.index.name).reindex(fixings.index)


def daily_as_of(values: pd.Series, fixings: pd.Series, weekdays: int, max_age=14) -> pd.DataFrame:
    """Use a dated same-month market observation before the FX fixing."""
    valid = values.dropna().sort_index()
    result = pd.DataFrame({"Value": np.nan, "Date": pd.NaT}, index=fixings.index)
    if not valid.empty:
        for month, fixing in fixings.dropna().items():
            cutoff = fixing - pd.offsets.BDay(weekdays)
            earliest = max(month.start_time, fixing - pd.Timedelta(days=max_age))
            observations = valid.loc[earliest:cutoff]
            if not observations.empty:
                result.loc[month] = (observations.iloc[-1], observations.index[-1])
    return result


def macro_features(panel, base_inflation, quote_inflation, market):
    """Add contemporaneous inputs and their strictly prior-calendar-month predictors."""
    panel = panel.copy()
    fixings = panel["FX observation date"]
    for side, (inflation, frequency) in (("Base", base_inflation), ("Quote", quote_inflation)):
        dated = inflation_as_of(inflation, frequency, fixings)
        panel[f"{side} inflation frequency"] = frequency
        panel = panel.join(dated.add_prefix(f"{side} "))
    panel[INFLATION] = basis_points(panel["Base Inflation"] - panel["Quote Inflation"])
    panel[REAL] = panel[SPREAD] - panel[INFLATION]

    audit_columns = ["Policy observation date", "Base Reference end", "Base Availability proxy",
                     "Quote Reference end", "Quote Availability proxy"]
    for key, (label, buffer) in MARKET_FACTORS.items():
        points = daily_as_of(market[key], fixings, buffer)
        panel[label] = points["Value"]
        date_label = f"{key.upper()} observation date"
        panel[date_label] = points["Date"]
        audit_columns.append(date_label)
    panel[YIELD_CHANGE] = basis_points(panel["US 10Y yield (%)"].diff())
    oil = panel["WTI spot (USD per barrel)"]
    panel[OIL_RETURN] = np.log(oil.where(oil > 0)).diff().mul(100)
    for feature in (INFLATION, REAL, VIX, YIELD_CHANGE, OIL_RETURN, *audit_columns):
        panel[lagged(feature)] = panel[feature].shift(1)
    return panel


def factor_correlations(panel: pd.DataFrame) -> pd.DataFrame:
    """Pairwise Pearson correlations of lagged features with subsequent returns."""
    rows = []
    for feature in DIAGNOSTIC_TERMS:
        paired = panel[[feature, FX_RETURN]].replace([np.inf, -np.inf], np.nan).dropna()
        correlation = (paired[feature].corr(paired[FX_RETURN])
                       if len(paired) >= 3 and paired.nunique().min() >= 2 else np.nan)
        rows.append({"Predictor": feature, "Pearson r": correlation, "Paired months": len(paired)})
    return pd.DataFrame(rows)


def _split(panel, terms):
    sample = panel[[FX_RETURN, *terms]].replace([np.inf, -np.inf], np.nan).dropna().sort_index()
    cut = int(len(sample) * .8)
    return sample.iloc[:cut], sample.iloc[cut:]


def compare_models(panel, available_terms=EXTRA_TERMS) -> ModelComparison | None:
    """Fit fixed nested models on one complete-case calendar and chronological split."""
    omitted = tuple(term for term in EXTRA_TERMS if term not in available_terms)
    rate_terms = (LAGGED_SPREAD,)
    macro_terms = (*rate_terms, *available_terms)
    train, test = _split(panel, macro_terms)
    note = None
    macro_fit = None
    if available_terms and len(train) >= 24 and len(test) >= 6:
        macro_fit = fit_ols(train, macro_terms)
    if macro_fit is None:
        note = ("Macro comparison needs 24 training months, six holdout months, and a full-rank training design. "
                "The nominal model and benchmark use their own common sample.")
        if not available_terms:
            note = "Extra factors are unavailable. The nominal model and benchmark use their own common sample."
        train, test = _split(panel, rate_terms)
    if len(train) < 24 or len(test) < 6:
        return None

    rate_fit = fit_ols(train, rate_terms)
    mean_fit = fit_ols(train, ())
    specs = [(MEAN_MODEL, (), mean_fit), (RATE_MODEL, rate_terms, rate_fit)]
    if macro_fit is not None:
        specs.append((MACRO_MODEL, macro_terms, macro_fit))
    if rate_fit is None:
        note = "The training target or nominal differential has no variation. Only the training-mean benchmark is available."

    holdout = test.copy()
    target = test[FX_RETURN]
    benchmark_mse = float((target - train[FX_RETURN].mean()).pow(2).mean())
    rows, coefficients = [], []
    for name, terms, fit in specs:
        if fit is None:
            continue
        design = sm.add_constant(test[list(terms)], has_constant="add")
        predicted = fit.predict(design)
        error = target - predicted
        mse = float(error.pow(2).mean())
        summary = regression_summary(fit, train.index)
        holdout[name] = predicted
        rows.append({
            "Model": name, "Train n": len(train), "Test n": len(test),
            "Train start": str(train.index[0]), "Train end": str(train.index[-1]),
            "Test start": str(test.index[0]), "Test end": str(test.index[-1]),
            "Train R²": 0.0 if name == MEAN_MODEL and train[FX_RETURN].nunique() > 1 else summary.r_squared,
            "Adjusted train R²": 0.0 if name == MEAN_MODEL and train[FX_RETURN].nunique() > 1 else summary.adjusted_r_squared,
            "OOS R²": 1 - mse / benchmark_mse if benchmark_mse > 0 else np.nan,
            "MAE (pp)": error.abs().mean(), "RMSE (pp)": np.sqrt(mse),
        })
        coefficients.append(summary.coefficients.reset_index().assign(Model=name))
    return ModelComparison(pd.DataFrame(rows), pd.concat(coefficients, ignore_index=True),
                           holdout, macro_terms if macro_fit is not None else (), omitted, note)


def window_statistics(panels: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for name, (start, end) in RESEARCH_WINDOWS.items():
        for pair, panel in panels.items():
            window = panel.loc[start:end]
            if window.empty:
                continue
            returns = window[FX_RETURN].dropna()
            correlation, paired_months = pearson_correlation(window)
            factors = factor_correlations(window)
            factor_fields = {}
            for feature, coefficient, count in factors.itertuples(index=False, name=None):
                factor_fields[f"{feature} / FX r"] = coefficient
                factor_fields[f"{feature} paired months"] = count
            rows.append({
                "Research window": name, "Pair": pair,
                "First month": str(window.index[0]), "Last month": str(window.index[-1]),
                "FX months": len(returns), "Observed FX log return (%)": returns.sum(min_count=1),
                "Annualized volatility (%)": returns.std() * np.sqrt(12),
                "Mean spread (bp)": window[SPREAD].mean(), "Spread months": window[SPREAD].count(),
                "Spread change / FX r": correlation, "Paired months": paired_months, **factor_fields,
            })
    return pd.DataFrame(rows)
