"""Vinted via its public web catalog endpoint (no official API).

Keep the scan interval reasonable (>= 5 min): heavy polling gets your server IP
blocked and goes against Vinted's terms. If Vinted blocks you, disable it in
config.yaml and rely on eBay.
"""
from __future__ import annotations

import logging

import httpx

from .base import Item

log = logging.getLogger("vinted")

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def _money(v) -> float:
    if v is None:
        return 0.0
    if isinstance(v, dict):
        return float(v.get("amount") or 0)
    return float(str(v).replace(",", "."))


class VintedSource:
    name = "vinted"

    def __init__(self, domain: str = "www.vinted.fr"):
        self.base = f"https://{domain}"
        self.http = httpx.AsyncClient(timeout=20, headers={"User-Agent": UA,
                                                           "Accept-Language": "fr-FR,fr;q=0.9"})
        self._has_session = False
        self.enabled = True

    async def _session(self):
        # Visiting the homepage sets the anonymous session cookie the catalog API needs.
        r = await self.http.get(self.base + "/")
        r.raise_for_status()
        self._has_session = True

    async def search(self, query: str, max_price: float) -> list[Item]:
        if not self._has_session:
            await self._session()
        params = {"search_text": query, "order": "newest_first",
                  "per_page": 48, "price_to": int(max_price), "currency": "EUR"}
        r = await self.http.get(self.base + "/api/v2/catalog/items", params=params,
                                headers={"Accept": "application/json"})
        if r.status_code == 401:            # session expired, retry once
            self._has_session = False
            await self._session()
            r = await self.http.get(self.base + "/api/v2/catalog/items", params=params,
                                    headers={"Accept": "application/json"})
        r.raise_for_status()
        return [self._parse(x, self.base) for x in r.json().get("items", [])]

    @staticmethod
    def _parse(x: dict, base: str) -> Item:
        price = _money(x.get("price"))
        fee = x.get("service_fee")
        url = x.get("url") or f"{base}/items/{x['id']}"
        if url.startswith("/"):
            url = base + url
        return Item(
            source="vinted",
            ext_id=str(x["id"]),
            title=x.get("title", ""),
            price=price,
            url=url,
            photo=(x.get("photo") or {}).get("url", ""),
            condition=x.get("status", ""),
            brand=x.get("brand_title", ""),
            size=x.get("size_title", ""),
            fee=_money(fee) if fee is not None else None,
            shipping=None,
        )
