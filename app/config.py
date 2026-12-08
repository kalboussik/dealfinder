"""Load config.yaml + environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Watch:
    name: str
    query: str
    max_buy: float                      # never alert above this purchase price (EUR)
    resale_price: float | None = None   # fixed expected Leboncoin price; None = auto-estimate
    min_margin: float | None = None     # overrides global min_margin
    exclude: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=lambda: ["ebay", "vinted"])
    lbc_category: str = "Informatique"


@dataclass
class Settings:
    watches: list[Watch]
    scan_interval_min: int = 10
    min_margin: float = 20.0
    min_discount_pct: float = 25.0      # item must be >= X% below market median
    resale_factor: float = 0.95         # expected LBC price = market median * factor
    min_comparables: int = 5            # need this many prices before auto-estimating
    shipping_in: float = 6.0            # what you pay to receive an item (if not given by source)
    shipping_out_seller: float = 0.0    # what YOU pay to ship to LBC buyer (0 = buyer pays)
    lbc_fee: float = 0.0                # LBC fee charged to seller (0 for private sellers)
    vinted_fee_fixed: float = 0.70      # Vinted buyer protection
    vinted_fee_pct: float = 5.0
    round_to: int = 5                   # round LBC price to multiple of N euros
    global_exclude: list[str] = field(default_factory=list)
    # secrets / env
    telegram_token: str = ""
    telegram_chat_id: str = ""
    ebay_client_id: str = ""
    ebay_client_secret: str = ""
    dashboard_user: str = "admin"
    dashboard_password: str = ""
    db_path: str = "data/deals.db"


def load(path: str | None = None) -> Settings:
    path = path or os.getenv("DEALFINDER_CONFIG", "config.yaml")
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    watches = [Watch(**w) for w in raw.pop("watches", [])]
    s = Settings(watches=watches, **raw)
    s.telegram_token = os.getenv("TELEGRAM_TOKEN", s.telegram_token)
    s.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", s.telegram_chat_id)
    s.ebay_client_id = os.getenv("EBAY_CLIENT_ID", s.ebay_client_id)
    s.ebay_client_secret = os.getenv("EBAY_CLIENT_SECRET", s.ebay_client_secret)
    s.dashboard_user = os.getenv("DASHBOARD_USER", s.dashboard_user)
    s.dashboard_password = os.getenv("DASHBOARD_PASSWORD", s.dashboard_password)
    s.db_path = os.getenv("DB_PATH", s.db_path)
    return s
