"""Calculations on aligned source observations."""

import pandas as pd

START = pd.Timestamp("2010-01-01")


def target_midpoint(lower: pd.Series, upper: pd.Series) -> pd.Series:
    bounds = pd.concat([lower.rename("lower"), upper.rename("upper")], axis=1, sort=True)
    reversed_bounds = bounds["lower"] > bounds["upper"]
    if reversed_bounds.any():
        raise ValueError("Fed target lower bound exceeds upper bound")
    return ((bounds["lower"] + bounds["upper"]) / 2).sort_index()


def annual_inflation(index: pd.Series) -> pd.Series:
    """Compare a monthly CPI index with the same calendar month one year ago."""
    monthly = index.asfreq("MS")
    return monthly.pct_change(periods=12, fill_method=None).mul(100).loc[START:]


def policy_spread(base: pd.Series, quote: pd.Series) -> pd.Series:
    """Subtract quote-currency policy rate from base-currency rate (pp)."""
    base, quote = base.align(quote, join="inner")
    return base.subtract(quote).sort_index()


def basis_points(percentage_points):
    """Convert percentage points to basis points."""
    return percentage_points * 100


def real_policy_rate(nominal: float, inflation: float) -> float:
    """Subtract observed headline inflation from the nominal rate, in percent."""
    return nominal - inflation


def differential_matrix(rates: pd.DataFrame) -> tuple[pd.Timestamp | None, pd.DataFrame]:
    """Return base-minus-quote spreads at the latest date shared by every bank."""
    common = rates.dropna().sort_index()
    currencies = rates.columns
    if common.empty:
        return None, pd.DataFrame(index=currencies, columns=currencies, dtype=float)
    latest = common.iloc[-1]
    values = latest.to_numpy()
    return common.index[-1], pd.DataFrame(
        basis_points(values[:, None] - values[None, :]), index=currencies, columns=currencies,
    )


def recent_policy_changes(policy: pd.Series, months=(3, 6, 12)) -> dict[int, float]:
    """Compare the latest valid rate with a recent observation at each calendar anchor."""
    valid = policy.dropna().sort_index()
    changes = dict.fromkeys(months, float("nan"))
    if valid.empty:
        return changes
    for horizon in months:
        anchor = valid.index[-1] - pd.DateOffset(months=horizon)
        reference = valid.loc[anchor - pd.Timedelta(days=7):anchor]
        if not reference.empty:
            changes[horizon] = round(basis_points(valid.iloc[-1] - reference.iloc[-1]), 8)
    return changes


def policy_direction(change: float) -> str:
    if pd.isna(change):
        return "Unavailable"
    if change > 0:
        return "Tightening"
    if change < 0:
        return "Easing"
    return "Unchanged"
