"""Scan loop: fetch → record comparables → evaluate → alert."""
from __future__ import annotations

import asyncio
import logging
import random

from .config import Settings
from .db import DB
from .pricing import evaluate, is_excluded

log = logging.getLogger("scanner")


class Scanner:
    def __init__(self, s: Settings, db: DB, sources: dict, bot=None):
        self.s, self.db, self.sources, self.bot = s, db, sources, bot
        self.last_run: dict = {}

    async def scan_once(self) -> list[int]:
        new_deals: list[int] = []
        for w in self.s.watches:
            items = []
            for src_name in w.sources:
                src = self.sources.get(src_name)
                if not src or not src.enabled:
                    continue
                try:
                    # search a bit above max_buy so comparables reflect the real market
                    found = await src.search(w.query, w.max_buy * 3)
                    items += found
                    log.info("%s / %s: %d items", w.name, src_name, len(found))
                except Exception as e:
                    log.warning("%s / %s failed: %s", w.name, src_name, e)
                await asyncio.sleep(random.uniform(2, 5))  # be polite

            # 1) record every valid listing as a comparable price (first time seen)
            fresh = []
            for it in items:
                if self.db.is_seen(it.source, it.ext_id):
                    continue
                if not is_excluded(it.title, w, self.s):
                    self.db.add_listing(it.source, it.ext_id, w.name, it.title, it.price)
                else:
                    self.db.add_listing(it.source, it.ext_id, w.name, it.title, 0)
                fresh.append(it)

            # 2) evaluate fresh listings against the market
            comps = self.db.recent_prices(w.name)
            for it in fresh:
                d = evaluate(it, w, comps, self.s)
                if not d:
                    continue
                deal_id = self.db.add_deal(d)
                if deal_id:
                    new_deals.append(deal_id)
                    log.info("DEAL #%d %s +%.0f€", deal_id, d["title"], d["net_margin"])
                    if self.bot and self.bot.enabled and not self.bot.paused:
                        await self.bot.send_deal(deal_id, d)
            self.last_run[w.name] = {"items": len(items), "fresh": len(fresh), "comps": len(comps)}
        return new_deals

    async def run_forever(self):
        while True:
            try:
                await self.scan_once()
            except Exception:
                log.exception("scan failed")
            await asyncio.sleep(self.s.scan_interval_min * 60 + random.uniform(0, 60))
