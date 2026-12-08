"""Margin engine: turns a raw listing into a deal (or None)."""
from __future__ import annotations

import math
import re
import statistics

from .config import Settings, Watch
from .sources.base import Item

# Listings that look cheap because they're broken, parts-only or accessories.
DEFAULT_EXCLUDE = [
    "hs", "cassé", "casse", "pour pièce", "pour piece", "pièces", "pieces", "défectueux",
    "defectueux", "ne fonctionne pas", "en panne", "écran fissuré", "ecran fissure",
    "bloqué", "bloque", "icloud", "boîte vide", "boite vide", "coque", "housse", "étui",
    "etui", "skin", "sticker", "chargeur seul", "boîte seule", "boite seule",
    "lot de", "for parts", "broken", "faulty", "empty box", "case only", "replica",
    "réplique", "copie", "factice",
]


def is_excluded(title: str, watch: Watch, s: Settings) -> bool:
    t = title.lower()
    words = DEFAULT_EXCLUDE + s.global_exclude + watch.exclude
    # allow French feminine/plural endings: cassé → cassée, cassés, cassées
    return any(re.search(rf"(?<!\w){re.escape(w.lower())}(?:e|s|es)?(?!\w)", t) for w in words)


def buy_cost(item: Item, s: Settings) -> float:
    if item.source == "vinted":
        fee = item.fee if item.fee is not None else s.vinted_fee_fixed + item.price * s.vinted_fee_pct / 100
    else:
        fee = item.fee or 0.0
    ship = item.shipping if item.shipping is not None else s.shipping_in
    return round(item.price + fee + ship, 2)


def market_median(prices: list[float]) -> float | None:
    """Median after trimming the cheapest/most expensive 10% (kills outliers)."""
    p = sorted(x for x in prices if x > 0)
    if not p:
        return None
    k = int(len(p) * 0.1)
    p = p[k: len(p) - k] or p
    return statistics.median(p)


def round_price(x: float, step: int) -> float:
    return float(max(step, math.floor(x / step) * step)) if step > 1 else round(x)


def evaluate(item: Item, watch: Watch, comparables: list[float], s: Settings) -> dict | None:
    if item.price <= 0 or item.price > watch.max_buy or is_excluded(item.title, watch, s):
        return None

    median = market_median(comparables)
    if watch.resale_price:
        resale = watch.resale_price
    elif median and len(comparables) >= s.min_comparables:
        resale = median * s.resale_factor
    else:
        return None  # not enough data yet to judge

    # Must be clearly below the market, not just "cheap"
    ref = median or watch.resale_price
    discount = (1 - item.price / ref) * 100 if ref else 0
    if discount < s.min_discount_pct:
        return None

    cost = buy_cost(item, s)
    lbc_price = round_price(resale, s.round_to)
    net = lbc_price - s.lbc_fee - s.shipping_out_seller - cost
    min_margin = watch.min_margin if watch.min_margin is not None else s.min_margin
    if net < min_margin:
        return None

    return {
        "source": item.source, "ext_id": item.ext_id, "watch": watch.name,
        "title": item.title, "url": item.url, "photo": item.photo,
        "condition": item.condition, "brand": item.brand, "size": item.size,
        "buy_price": item.price, "buy_cost": cost,
        "market_median": round(median, 2) if median else None,
        "resale_est": round(resale, 2), "net_margin": round(net, 2),
        "lbc_price": lbc_price, "lbc_category": watch.lbc_category,
    }
