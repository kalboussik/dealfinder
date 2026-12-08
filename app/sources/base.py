from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Item:
    source: str            # "ebay" | "vinted"
    ext_id: str
    title: str
    price: float           # item price, EUR
    url: str
    photo: str = ""
    condition: str = ""
    brand: str = ""
    size: str = ""
    shipping: float | None = None   # shipping to you, if the source tells us
    fee: float | None = None        # buyer fee, if the source tells us
