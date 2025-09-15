from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from typing import Dict, Any, List
import math

from app.config import THEODDSAPI_KEY, DEFAULT_BANKROLL, BOOK_WEIGHTS
from app.services.odds_providers import TheOddsAPI
from app.services.pricing import (
    implied_prob_from_decimal, remove_vig, weighted_avg,
    decimal_from_prob, ev_percent, kelly_fraction, confidence_multiplier
)

app = FastAPI()
templates = Jinja2Templates(directory="app/templates")


def normalize_book_name(name: str) -> str:
    """Lowercase, strip, remove separators and common TLD suffixes."""
    if not name:
        return ""
    n = name.strip().lower()
    for ch in (" ", "_", "-", "."):
        n = n.replace(ch, "")
    for suf in ("com", "pl", "eu", "uk"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n


def compute_market_tight(overround: float) -> bool:
    # Treat <= 2% overround as fairly tight
    return overround <= 0.02


@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    sport_key: str = Query("soccer_epl"),
    regions: str = Query("eu"),
    bankroll: float = Query(DEFAULT_BANKROLL),
):
    # 1) fetch odds
    api = TheOddsAPI(THEODDSAPI_KEY)
    try:
        events = await api.get_odds(
            sport_key=sport_key, regions=regions, markets="h2h", odds_format="decimal"
        )
    except Exception as e:
        return HTMLResponse(f"<h1>Error</h1><pre>{e}</pre>", status_code=500)

    rows: List[Dict[str, Any]] = []

    for ev in events:
        home_team = ev.get("home_team")
        away_team = ev.get("away_team")

        per_book_probs: List[List[float]] = []
        per_book_names: List[str] = []
        per_book_overround: List[float] = []

        best_offer = {"home": (None, 0.0), "draw": (None, 0.0), "away": (None, 0.0)}  # (book, odds)

        for bk in ev.get("bookmakers", []):
            bk_key = normalize_book_name(bk.get("key") or bk.get("title") or "")
            markets = bk.get("markets", [])
            for m in markets:
                if m.get("key") != "h2h":
                    continue

                # collect decimal odds per outcome
                prices: Dict[str, float] = {}
                for o in m.get("outcomes", []):
                    name = o.get("name", "")
                    price = o.get("price")
                    if not name or not price:
                        continue
                    nm = normalize_book_name(name)
                    if "draw" in nm:
                        prices["draw"] = float(price)
                    elif home_team and normalize_book_name(home_team) == nm:
                        prices["home"] = float(price)
                    else:
                        prices["away"] = float(price)

                # Need full 3-way market
                if not all(k in prices for k in ("home", "draw", "away")):
                    continue

                # track best price per side
                for side in ("home", "draw", "away"):
                    if prices[side] > (best_offer[side][1] or 0.0):
                        best_offer[side] = (bk_key, prices[side])

                # implied probs and overround
                imp = [
                    implied_prob_from_decimal(prices["home"]),
                    implied_prob_from_decimal(prices["draw"]),
                    implied_prob_from_decimal(prices["away"]),
                ]
                overround = max(0.0, sum(p for p in imp if p and p > 0) - 1.0)
                per_book_overround.append(overround)

                no_vig = remove_vig(imp)
                per_book_probs.append(no_vig)
                per_book_names.append(bk_key)

        if not per_book_probs:
            continue

        # Weights per book (fallback tiny weight = 0.05)
        raw_weights = [BOOK_WEIGHTS.get(bk, 0.05) for bk in per_book_names]

        fair_probs = weighted_avg(per_book_probs, raw_weights)

        # Market tightness (median overround)
        overround_sorted = sorted(per_book_overround)
        median_overround = overround_sorted[len(overround_sorted) // 2] if overround_sorted else 0.03
        tight = compute_market_tight(median_overround)

        labels = {"home": home_team or "Home", "draw": "Draw", "away": away_team or "Away"}
        fair_odds = {
            "home": decimal_from_prob(fair_probs[0]),
            "draw": decimal_from_prob(fair_probs[1]),
            "away": decimal_from_prob(fair_probs[2]),
        }

        for idx, side in enumerate(("home", "draw", "away")):
            best_book, best_odds = best_offer[side]
            fp = fair_probs[idx]
            fo = fair_odds[side]
            edge = ev_percent(best_odds, fp) if best_odds and fp else None
            kelly = kelly_fraction(fp, best_odds) if best_odds and fp else 0.0
            conf_mult = confidence_multiplier(edge or 0.0, num_books=len(per_book_probs), market_tight=tight)
            stake_pln = bankroll * kelly * conf_mult
            rows.append({
                "match": f"{home_team} vs {away_team}",
                "outcome": labels[side],
                "best_book": best_book or "-",
                "best_odds": best_odds or 0.0,
                "fair_odds": fo or 0.0,
                "edge_pct": edge,
                "kelly": kelly,
                "conf_mult": conf_mult,
                "stake_pln": stake_pln if (edge is not None and edge > 0 and stake_pln > 0) else 0.0,
            })

    # Keep only positive EV
    rows = [r for r in rows if (r["edge_pct"] is not None and r["edge_pct"] > 0)]
    rows.sort(key=lambda r: r["edge_pct"], reverse=True)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "rows": rows,
            "sport_key": sport_key,
            "regions": regions,
            "bankroll": bankroll,
        },
    )


@app.get("/debug/books", response_class=PlainTextResponse)
async def debug_books(
    sport_key: str = Query("soccer_epl"),
    regions: str = Query("eu,uk"),
):
    api = TheOddsAPI(THEODDSAPI_KEY)
    events = await api.get_odds(sport_key=sport_key, regions=regions, markets="h2h", odds_format="decimal")
    seen: Dict[str, set] = {}
    for ev in events:
        for bk in ev.get("bookmakers", []):
            raw = bk.get("key") or bk.get("title") or ""
            norm = normalize_book_name(raw)
            seen.setdefault(norm, set()).add(raw)
    lines = ["Found bookmakers (normalized -> examples):"]
    for norm in sorted(seen.keys()):
        examples = ", ".join(sorted(list(seen[norm]))[:3])
        lines.append(f"- {norm:20s} -> {examples}")
    return "\n".join(lines) if lines else "No bookmakers found."


@app.get("/debug/sports", response_class=PlainTextResponse)
async def debug_sports():
    api = TheOddsAPI(THEODDSAPI_KEY)
    sports = await api.list_sports()
    out = []
    for s in sports:
        if "soccer" in s.get("key", ""):
            out.append(f"{s.get('key')}  |  {s.get('title')}")
    return "\n".join(out) if out else "No soccer sports found."
