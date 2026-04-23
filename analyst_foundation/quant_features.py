"""
Quant features — statistical properties of return series.
Uses numpy/scipy only (no external quant libs).
"""
import logging
import numpy as np
import pandas as pd
from typing import Optional

logger = logging.getLogger(__name__)


def _hurst_rs(series: np.ndarray) -> float:
    """R/S analysis hurst exponent."""
    n = len(series)
    if n < 20:
        return float("nan")
    lags = range(10, n // 2)
    rs_vals = []
    lag_vals = []
    for lag in lags:
        segments = n // lag
        if segments < 2:
            continue
        rs_list = []
        for i in range(segments):
            seg = series[i * lag:(i + 1) * lag]
            mean = np.mean(seg)
            dev = np.cumsum(seg - mean)
            r = dev.max() - dev.min()
            s = np.std(seg, ddof=1)
            if s > 0:
                rs_list.append(r / s)
        if rs_list:
            rs_vals.append(np.mean(rs_list))
            lag_vals.append(lag)
    if len(lag_vals) < 2:
        return float("nan")
    log_lags = np.log(lag_vals)
    log_rs = np.log(rs_vals)
    h, _ = np.polyfit(log_lags, log_rs, 1)
    return float(h)


def _shannon_entropy(returns: np.ndarray, n_bins: int = 10) -> float:
    if len(returns) < n_bins:
        return float("nan")
    counts, _ = np.histogram(returns, bins=n_bins)
    probs = counts / counts.sum()
    probs = probs[probs > 0]
    return float(-np.sum(probs * np.log(probs)))


def _permutation_entropy(series: np.ndarray, m: int = 3, tau: int = 1) -> float:
    """Bandt-Pompe permutation entropy."""
    n = len(series)
    if n < m * tau:
        return float("nan")
    from itertools import permutations
    import math
    perms = {}
    for i in range(n - (m - 1) * tau):
        pattern = tuple(np.argsort(series[i:i + m * tau:tau]))
        perms[pattern] = perms.get(pattern, 0) + 1
    total = sum(perms.values())
    probs = [v / total for v in perms.values()]
    return float(-sum(p * math.log(p) for p in probs if p > 0))


def _ou_halflife(returns: np.ndarray) -> Optional[float]:
    """Fit OU process via OLS on lag-1 returns: returns[t] = a + b*returns[t-1]."""
    if len(returns) < 30:
        return None
    y = returns[1:]
    x = returns[:-1]
    x_mean = np.mean(x)
    y_mean = np.mean(y)
    ss_xy = np.sum((x - x_mean) * (y - y_mean))
    ss_xx = np.sum((x - x_mean) ** 2)
    if ss_xx == 0:
        return None
    b = ss_xy / ss_xx
    if b >= 0 or b <= -1:
        return None
    return float(-np.log(1 + b))


def compute_all_quant_features(
    ticker: str,
    returns: pd.Series,
    prices: pd.Series,
    correlation_matrix=None,
) -> dict:
    """Compute all quant features for a single ticker."""
    r = returns.dropna().values if not returns.empty else np.array([])
    p = prices.dropna().values if not prices.empty else np.array([])

    result = {
        "hurst_exponent_63d": None,
        "hurst_exponent_252d": None,
        "shannon_entropy_21d": None,
        "shannon_entropy_63d": None,
        "shannon_entropy_252d": None,
        "permutation_entropy": None,
        "ornstein_uhlenbeck_halflife": None,
        "realized_vol_21d": None,
        "return_skewness_63d": None,
        "return_kurtosis_63d": None,
        "autocorrelation_lag1": None,
        # Not implemented
        "realized_vs_implied_vol_ratio": None,
        "eigenvalue_concentration": None,
        "cross_asset_correlation_stability": None,
        "beta_regime_dependence": None,
    }

    try:
        if len(r) >= 63:
            result["hurst_exponent_63d"] = _hurst_rs(r[-63:])
        if len(r) >= 252:
            result["hurst_exponent_252d"] = _hurst_rs(r[-252:])
        if len(r) >= 21:
            result["shannon_entropy_21d"] = _shannon_entropy(r[-21:])
        if len(r) >= 63:
            result["shannon_entropy_63d"] = _shannon_entropy(r[-63:])
        if len(r) >= 252:
            result["shannon_entropy_252d"] = _shannon_entropy(r[-252:])
        if len(r) >= 30:
            result["permutation_entropy"] = _permutation_entropy(r)
        result["ornstein_uhlenbeck_halflife"] = _ou_halflife(r)
        if len(r) >= 21:
            result["realized_vol_21d"] = float(np.std(r[-21:], ddof=1) * np.sqrt(252))
        if len(r) >= 63:
            from scipy import stats as sp_stats
            s63 = r[-63:]
            result["return_skewness_63d"] = float(sp_stats.skew(s63))
            result["return_kurtosis_63d"] = float(sp_stats.kurtosis(s63))
        if len(r) >= 2:
            result["autocorrelation_lag1"] = float(np.corrcoef(r[:-1], r[1:])[0, 1])
    except Exception as e:
        logger.warning("compute_all_quant_features(%s): %s", ticker, e)

    return result
