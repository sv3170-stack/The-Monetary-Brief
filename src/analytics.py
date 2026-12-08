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
