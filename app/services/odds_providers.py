import httpx
from typing import Dict, Any, List

class TheOddsAPI:
    """
    Minimal wrapper for TheOddsAPI (https://the-odds-api.com/).
    """
    BASE_URL = "https://api.the-odds-api.com/v4"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def get_odds(
        self,
        sport_key: str = "soccer_epl",
        regions: str = "eu",
        markets: str = "h2h",
        odds_format: str = "decimal",
    ) -> List[Dict[str, Any]]:
        params = {
            "apiKey": self.api_key,
            "regions": regions,
            "markets": markets,
            "oddsFormat": odds_format,
        }
        url = f"{self.BASE_URL}/sports/{sport_key}/odds"
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(url, params=params)
            r.raise_for_status()
            return r.json()

    async def list_sports(self) -> List[Dict[str, Any]]:
        """List available sports and their keys (useful to find Ekstraklasa key)."""
        url = f"{self.BASE_URL}/sports"
        params = {"apiKey": self.api_key, "all": "true"}
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(url, params=params)
            r.raise_for_status()
            return r.json()
