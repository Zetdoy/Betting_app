# app/config.py
from dotenv import load_dotenv
import os

load_dotenv()

THEODDSAPI_KEY = os.getenv("THEODDSAPI_KEY", "")
DEFAULT_BANKROLL = float(os.getenv("DEFAULT_BANKROLL_PLN", "1000"))

# Heavier weights for sharp/efficient books.
# NOTE: keys must match normalized bookmaker keys your feed returns:
# lowercased, spaces/underscores/hyphens removed (see normalize_book_name()).
BOOK_WEIGHTS = {
    # Global sharps / market makers
    "pinnacle": 0.40,
    "circa": 0.25,
    "betonlineag": 0.15,
    "betcris": 0.12,

    # Exchanges (if present in your feed)
    "betfair": 0.18,       # Exchange; treat as sharp
    "smarkets": 0.14,
    "matchbook": 0.14,

    # Major EU books
    "bet365": 0.15,
    "unibet": 0.12,
    "bwin": 0.10,
    "williamhill": 0.10,
    "marathonbet": 0.10,
    "888sport": 0.08,
    "betway": 0.08,
    "ladbrokes": 0.08,
    "coral": 0.08,
    "paddypower": 0.08,
    "skybet": 0.07,
    "tipico": 0.07,
    "interwetten": 0.07,
    "betano": 0.07,
    "tonybet": 0.06,
    "10bet": 0.06,
    "dafabet": 0.06,
    "sbobet": 0.06,

    # Poland (add if your feed exposes them)
    "sts": 0.07,
    "fortuna": 0.07,
    "superbet": 0.07,
    "betclic": 0.07,       # Betclic (PL)
    "totalbet": 0.06,
    "lvbet": 0.06,
    "etoto": 0.06,
    "forbet": 0.06,
    "ewinner": 0.06,
    "betfan": 0.06,
    "fuksiarz": 0.06,
    "betters": 0.05,
    "pzbuk": 0.05,
    "gobet": 0.05,         # GO+Bet (normalized to gobet)
    "betx": 0.05,

    # US softs kept with very low weight (if they appear)
    "fanduel": 0.03,
    "draftkings": 0.03,
}
