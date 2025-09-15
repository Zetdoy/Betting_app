from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi import Request
from typing import Dict, Any, List, Tuple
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
    if not name:
        return ""
    n = name.strip().lower()
    # remove common separators and trivial suffixes
    for ch in (" ", "_", "-", "."):
        n = n.replace(ch, "")
    # drop common TLDs if present in raw names
    for suf in ("com", "pl", "eu", "uk"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n

def compute_market_tight(overround: float) -> bool:
    # overround close to 0 => tight market; naive threshold:
    return overround <= 0.02  # 2%

@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    sport_key: str = Query("soccer_epl"),
    regions: str = Query("eu"),
    bankroll: float = Query(DEFAULT_BANKROLL)
):
    # 1) fetch odds
    api = TheOddsAPI(THEODDSAPI_KEY)
    try:
        events = await api.get_odds(sport_key=sport_key, regions=regions, markets="h2h", odds_format="decimal")
    except Exception as e:
        return HTMLResponse(f"<h1>Error</h1><p>{e}</p>", status_code=500)

    rows = []  # rows for template

    for ev in events:
        home = ev.get("home_team")
        # Many feeds present "away_team" as team2; TheOddsAPI returns a list of bookmakers with outcomes
        # outcomes typically have names matching teams + possibly "Draw" for 3-way.
        # We'll scan bookmakers, build per-book probabilities (no-vig), then weight.

        # Per-book no-vig probs, structure: [(book_key, [p_home, p_draw, p_away])]
        per_book_probs = []
        per_book_overround = []  # store overround to estimate tightness
        best_offer = {"home": (None, 0.0), "draw": (None, 0.0), "away": (None, 0.0)}  # (book, odds)

        for bk in ev.get("bookmakers", []):
            bk_key = normalize_book_name(bk.get("key") or bk.get("title") or "")
            markets = bk.get("markets", [])
            # We want the h2h market:
            for m in markets:
                if m.get("key") != "h2h":
                    continue
                outcomes = m.get("outcomes", [])
                # collect decimal odds per outcome
                prices: Dict[str, float] = {}
                for o in outcomes:
                    name = o.get("name", "")
                    price = o.get("price")
                    if not name or not price:
                        continue
                    nm = normalize_book_name(name)
                    if "draw" in nm:
                        prices["draw"] = float(price)
                    elif home and normalize_book_name(home) == nm:
                        prices["home"] = float(price)
                    else:
                        prices["away"] = float(price)

                # Skip if we don't have full 3 outcomes
                if not all(k in prices for k in ("home","draw","away")):
                    continue

                # track best offers (max odds)
                for side in ("home","draw","away"):
                    if prices[side] > (best_offer[side][1] or 0.0):
                        best_offer[side] = (bk_key, prices[side])

                # implied probs
                imp = [
                    implied_prob_from_decimal(prices["home"]),
                    implied_prob_from_decimal(prices["draw"]),
                    implied_prob_from_decimal(prices["away"]),
                ]
                overround = sum([p for p in imp if p and p>0]) - 1.0
                per_book_overround.append(max(0.0, overround))
                no_vig = remove_vig(imp)
                per_book_probs.append((bk_key, no_vig))

        if not per_book_probs:
            continue

        # weights per book (fallback equal if not listed)
        names = [bk for bk,_ in per_book_probs]
        raw_weights = []
        for bk in names:
            raw_weights.append(BOOK_WEIGHTS.get(bk, 0.05))  # tiny default weight for unknowns

        fair_probs = weighted_avg([p for _,p in per_book_probs], raw_weights)
        # Market tightness (median overround)
        overround_sorted = sorted(per_book_overround)
        median_overround = overround_sorted[len(overround_sorted)//2] if overround_sorted else 0.03
        tight = compute_market_tight(median_overround)

        # Build rows for each outcome:
        labels = {"home": home or "Home", "draw":"Draw", "away":"Away"}
        fair_odds = {
            "home": decimal_from_prob(fair_probs[0]),
            "draw": decimal_from_prob(fair_probs[1]),
            "away": decimal_from_prob(fair_probs[2]),
        }

        for idx, side in enumerate(("home","draw","away")):
            best_book, best_odds = best_offer[side]
            fp = fair_probs[idx]
            fo = fair_odds[side]
            edge = ev_percent(best_odds, fp) if best_odds and fp else None
            kelly = kelly_fraction(fp, best_odds) if best_odds and fp else 0.0
            conf_mult = confidence_multiplier(edge if edge is not None else 0.0, num_books=len(per_book_probs), market_tight=tight)
            stake_pln = bankroll * kelly * conf_mult
            rows.append({
                "match": f'{ev.get("home_team")} vs {ev.get("away_team")}',
                "outcome": labels[side],
                "best_book": best_book or "-",
                "best_odds": best_odds or 0.0,
                "fair_odds": fo or 0.0,
                "edge_pct": edge,
                "kelly": kelly,
                "conf_mult": conf_mult,
                "stake_pln": stake_pln if (edge is not None and edge > 0 and stake_pln>0) else 0.0
            })

    # Filter to positive EV only (top signal view)
    rows = [r for r in rows if (r["edge_pct"] is not None and r["edge_pct"] > 0)]

    # Sort by edge descending
    rows.sort(key=lambda r: r["edge_pct"], reverse=True)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "rows": rows,
            "sport_key": sport_key,
            "regions": regions,
            "bankroll": bankroll,
        }
    from fastapi.responses import PlainTextResponse
    
    @app.get("/debug/sports", response_class=PlainTextResponse)
    async def debug_sports():
        api = TheOddsAPI(THEODDSAPI_KEY)
        sports = await api.list_sports()
        out = []
        for s in sports:
            if "soccer" in s.get("key", ""):
                out.append(f"{s.get('key')}  |  {s.get('title')}")
        return "\n".join(out) if out else "No soccer sports found."


    @app.get("/debug/books", response_class=PlainTextResponse)
    async def debug_books(
        sport_key: str = Query("soccer_epl"),
        regions: str = Query("eu,uk"),
    ):
        api = TheOddsAPI(THEODDSAPI_KEY)
        events = await api.get_odds(sport_key=sport_key, regions=regions, markets="h2h", odds_format="decimal")
        seen = {}
        for ev in events:
            for bk in ev.get("bookmakers", []):
                raw = bk.get("key") or bk.get("title") or ""
                norm = normalize_book_name(raw)
                seen.setdefault(norm, set()).add(raw)
        lines = ["Found bookmakers (normalized -> examples):"]
        for norm, raws in sorted(seen.items()):
            examples = ", ".join(sorted(list(raws))[:3])
            lines.append(f"- {norm:20s} -> {examples}")
        return "\n".join(lines) if lines else "No bookmakers found."

    )
