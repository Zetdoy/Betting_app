from typing import List, Dict, Optional
from math import isfinite

# ---------- Odds utils ----------

def implied_prob_from_decimal(odds: float) -> float:
    # guards
    if odds is None or odds <= 1.0:
        return float("nan")
    return 1.0 / odds

def remove_vig(probs: List[float]) -> List[float]:
    # Normalize probs so they sum to 1.0 (vig removed).
    clean = [p for p in probs if p and isfinite(p) and p > 0]
    denom = sum(clean)
    if denom <= 0:  # fallback: all NaN or invalid
        return [float("nan") for _ in probs]
    return [(p / denom) if (p and isfinite(p) and p > 0) else float("nan") for p in probs]

def decimal_from_prob(p: float) -> Optional[float]:
    if p and isfinite(p) and p > 0:
        return 1.0 / p
    return None

# ---------- Weighting ----------

def weighted_avg(problists: List[List[float]], weights: List[float]) -> List[float]:
    """
    problists: list over books -> [p_home, p_draw, p_away] (no-vig)
    weights:   list over books -> weight per book (same length)
    returns    weighted fair probs length 3
    """
    if not problists:
        return [float("nan"), float("nan"), float("nan")]
    nout = len(problists[0])
    num = [0.0] * nout
    den = 0.0
    for probs, w in zip(problists, weights):
        if probs is None or w <= 0:
            continue
        for i in range(nout):
            p = probs[i]
            if p and isfinite(p) and p > 0:
                num[i] += w * p
        den += w
    if den <= 0:
        return [float("nan")] * nout
    out = [v / den for v in num]
    # ensure sums to ~1; re-normalize
    s = sum(x for x in out if isfinite(x))
    if s > 0:
        out = [x / s for x in out]
    return out

# ---------- EV & Kelly ----------

def ev_percent(offer_odds: float, fair_prob: float) -> Optional[float]:
    """
    EV% ≈ offer_odds * fair_prob - 1
    """
    if not (offer_odds and fair_prob) or offer_odds <= 1.0 or fair_prob <= 0:
        return None
    return offer_odds * fair_prob - 1.0

def kelly_fraction(fair_prob: float, offer_odds: float) -> float:
    """
    Kelly (decimal odds):
      b = offer_odds - 1
      f* = (p*b - (1-p)) / b
    """
    if not (offer_odds and fair_prob) or offer_odds <= 1.0 or fair_prob <= 0 or fair_prob >= 1:
        return 0.0
    b = offer_odds - 1.0
    p = fair_prob
    q = 1.0 - p
    num = p * b - q
    if b <= 0:
        return 0.0
    f = num / b
    return max(0.0, f)  # no negative Kelly

def confidence_multiplier(edge: float, num_books: int, market_tight: bool) -> float:
    """
    Simple rule-based confidence multiplier:
    - Base = 0.5 (half Kelly)
    - +0.5 if edge >= 2%
    - +0.25 if >=5 books contributed
    - +0.25 if market is tight
    Cap at 2.0
    """
    mult = 0.5
    if edge is not None and edge >= 0.02:
        mult += 0.5
    if num_books >= 5:
        mult += 0.25
    if market_tight:
        mult += 0.25
    return min(mult, 2.0)
