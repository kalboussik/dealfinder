"""eBay via the official Browse API (free developer account: developer.ebay.com)."""
from __future__ import annotations

import base64
import logging
import time

import httpx

from .base import Item

log = logging.getLogger("ebay")

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"


class EbaySource:
    name = "ebay"

    def __init__(self, client_id: str, client_secret: str, marketplace: str = "EBAY_FR"):
        self.client_id, self.client_secret = client_id, client_secret
        self.marketplace = marketplace
        self._token, self._exp = "", 0.0
        self.http = httpx.AsyncClient(timeout=20)

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.client_secret)

    async def _get_token(self) -> str:
        if self._token and time.time() < self._exp - 60:
            return self._token
        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        r = await self.http.post(
            TOKEN_URL,
            headers={"Authorization": f"Basic {basic}",
                     "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials",
                  "scope": "https://api.ebay.com/oauth/api_scope"},
        )
        r.raise_for_status()
        j = r.json()
        self._token, self._exp = j["access_token"], time.time() + j.get("expires_in", 7200)
        return self._token

    async def search(self, query: str, max_price: float) -> list[Item]:
        token = await self._get_token()
        params = {
            "q": query,
            "limit": 50,
            "sort": "newlyListed",
            "filter": f"price:[1..{max_price:.0f}],priceCurrency:EUR,"
                      "buyingOptions:{FIXED_PRICE},itemLocationCountry:FR",
        }
        r = await self.http.get(SEARCH_URL, params=params, headers={
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": self.marketplace,
        })
        r.raise_for_status()
        return [self._parse(x) for x in r.json().get("itemSummaries", []) if x.get("price")]

    @staticmethod
    def _parse(x: dict) -> Item:
        ship = None
        opts = x.get("shippingOptions") or []
        if opts and opts[0].get("shippingCost"):
            ship = float(opts[0]["shippingCost"]["value"])
        return Item(
            source="ebay",
            ext_id=x["itemId"],
            title=x.get("title", ""),
            price=float(x["price"]["value"]),
            url=x.get("itemWebUrl", ""),
            photo=(x.get("image") or {}).get("imageUrl", ""),
            condition=x.get("condition", ""),
            shipping=ship,
            fee=0.0,
        )
