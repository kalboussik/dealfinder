"""Entry point: scanner + Telegram bot + dashboard in one asyncio process."""
from __future__ import annotations

import argparse
import asyncio
import logging
import os

import uvicorn

from . import config
from .db import DB
from .scanner import Scanner
from .sources import EbaySource, VintedSource
from .telegram import TelegramBot
from .web import create_app

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


def build():
    s = config.load()
    db = DB(s.db_path)
    sources = {"ebay": EbaySource(s.ebay_client_id, s.ebay_client_secret),
               "vinted": VintedSource()}
    bot = TelegramBot(s.telegram_token, s.telegram_chat_id, db)
    scanner = Scanner(s, db, sources, bot)
    return s, db, sources, bot, scanner


async def run():
    s, db, sources, bot, scanner = build()
    if not sources["ebay"].enabled:
        log.warning("eBay disabled: set EBAY_CLIENT_ID / EBAY_CLIENT_SECRET")
    if not bot.enabled:
        log.warning("Telegram disabled: set TELEGRAM_TOKEN / TELEGRAM_CHAT_ID")
    if not s.dashboard_password:
        log.warning("Dashboard locked: set DASHBOARD_PASSWORD to use it")

    app = create_app(s, db, scanner)
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0",
                                           port=int(os.getenv("PORT", "8080")), log_level="warning"))
    tasks = [scanner.run_forever(), server.serve()]
    if bot.enabled:
        await bot.send(f"🟢 Deal finder démarré — {len(s.watches)} recherches, "
                       f"scan toutes les {s.scan_interval_min} min. /help")
        tasks.append(bot.poll_forever())
    await asyncio.gather(*tasks)


async def once():
    """One scan, print results (for testing your config)."""
    s, db, sources, bot, scanner = build()
    ids = await scanner.scan_once()
    print(f"{len(ids)} new deal(s)")
    for i in ids:
        d = db.get_deal(i)
        print(f"  #{i} [{d['source']}] {d['title'][:60]} — {d['buy_price']}€ → LBC {d['lbc_price']}€ "
              f"(+{d['net_margin']}€)")
    print("stats:", scanner.last_run)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true", help="run one scan and exit")
    a = p.parse_args()
    asyncio.run(once() if a.once else run())


if __name__ == "__main__":
    main()
