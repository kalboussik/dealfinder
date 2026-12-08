import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings, Watch
from app.db import DB
from app.listing import make_draft
from app.pricing import buy_cost, evaluate, is_excluded
from app.scanner import Scanner
from app.sources.base import Item
from app.sources.ebay import EbaySource
from app.sources.vinted import VintedSource
from app.telegram import TelegramBot, deal_caption, draft_message
from app.web import create_app

W = Watch(name="switch", query="switch oled", max_buy=200)
S = Settings(watches=[W], dashboard_password="pw")
MARKET = [250, 260, 255, 270, 245, 265, 258, 252]


def item(price, title="Nintendo Switch OLED blanche", src="vinted", **kw):
    return Item(source=src, ext_id=f"{src}{price}{title}", title=title, price=price,
                url="https://x/1", **kw)


def test_buy_cost_vinted_and_ebay():
    assert buy_cost(item(100), S) == 100 + 0.70 + 5 + 6
    assert buy_cost(item(100, src="ebay", shipping=0, fee=0), S) == 100


def test_good_deal_detected():
    d = evaluate(item(150), W, MARKET, S)
    assert d and d["lbc_price"] == 240 and d["net_margin"] == round(240 - (150 + .7 + 7.5 + 6), 2)


def test_not_cheap_enough_or_too_expensive():
    assert evaluate(item(215), W, MARKET, S) is None      # margin < 20
    assert evaluate(item(201), W, MARKET, S) is None      # above max_buy


def test_excluded_titles():
    for t in ["Switch OLED HS écran", "Switch OLED pour pièces", "Boîte vide switch oled",
              "coque switch oled"]:
        assert is_excluded(t, W, S), t
    assert not is_excluded("Switch OLED avec câbles et boîte", W, S)
    assert evaluate(item(80, "Switch OLED cassée"), W, MARKET, S) is None


def test_needs_comparables_unless_fixed_price():
    assert evaluate(item(100), W, [250, 260], S) is None
    w2 = Watch(name="x", query="x", max_buy=200, resale_price=260)
    assert evaluate(item(100), w2, [], S)


def test_draft_is_clean():
    d = evaluate(item(150, "🔥 URGENT switch oled TOP AFFAIRE !!!", brand="Nintendo",
                      condition="Très bon état"), W, MARKET, S)
    dr = make_draft(d)
    assert dr["title"].startswith("Nintendo") and "URGENT" not in dr["title"] and "🔥" not in dr["title"]
    assert "Très bon état" in dr["description"] and dr["price"] == 240


def test_parsers():
    v = VintedSource._parse({"id": 9, "title": "t", "price": {"amount": "12.5", "currency_code": "EUR"},
                             "service_fee": {"amount": "1.3"}, "url": "/items/9-t",
                             "photo": {"url": "p"}, "brand_title": "Sony", "status": "Bon état"},
                            "https://www.vinted.fr")
    assert v.price == 12.5 and v.fee == 1.3 and v.url == "https://www.vinted.fr/items/9-t"
    v2 = VintedSource._parse({"id": 1, "title": "t", "price": "7,0"}, "https://www.vinted.fr")
    assert v2.price == 7.0 and v2.fee is None
    e = EbaySource._parse({"itemId": "v1|1", "title": "t", "price": {"value": "99.0"},
                           "itemWebUrl": "u", "shippingOptions": [{"shippingCost": {"value": "4.5"}}]})
    assert e.price == 99 and e.shipping == 4.5


class FakeSource:
    enabled = True

    def __init__(self, items):
        self.items = items

    async def search(self, q, mx):
        return self.items


class FakeBot:
    enabled, paused = True, False

    def __init__(self):
        self.sent = []

    async def send_deal(self, i, d):
        self.sent.append(i)


def test_scanner_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr("app.scanner.random.uniform", lambda a, b: 0)
    db = DB(str(tmp_path / "d.db"))
    market = [item(p, f"Switch OLED annonce {i}") for i, p in enumerate(MARKET)]
    src = FakeSource(market + [item(140, "Switch OLED bon plan"), item(60, "Switch OLED HS")])
    bot = FakeBot()
    sc = Scanner(S, db, {"vinted": src}, bot)
    ids = asyncio.run(sc.scan_once())
    assert len(ids) == 1 and bot.sent == ids
    assert db.get_deal(ids[0])["title"] == "Switch OLED bon plan"
    # second scan: nothing new
    assert asyncio.run(sc.scan_once()) == []


def test_telegram_flow(tmp_path):
    db = DB(str(tmp_path / "d.db"))
    d = evaluate(item(150), W, MARKET, S)
    did = db.add_deal(d)
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.url.path.split("/")[-1], json.loads(req.content or b"{}")))
        return httpx.Response(200, json={"ok": True, "result": []})

    bot = TelegramBot("T", "42", db)
    bot.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    asyncio.run(bot.send_deal(did, db.get_deal(did)))
    assert calls[-1][0] == "sendPhoto" or calls[-1][0] == "sendMessage"
    cb = {"callback_query": {"id": "c", "data": f"bought:{did}", "message": {"chat": {"id": 42}}}}
    asyncio.run(bot.handle(cb))
    assert db.get_deal(did)["status"] == "bought"
    assert "Brouillon Leboncoin" in calls[-1][1]["text"]
    asyncio.run(bot.handle({"message": {"chat": {"id": 42}, "text": f"/sold {did} 235"}}))
    assert db.get_deal(did)["status"] == "sold" and db.stats()["profit"] > 0
    # stranger ignored
    n = len(calls)
    asyncio.run(bot.handle({"message": {"chat": {"id": 7}, "text": "/stats"}}))
    assert len(calls) == n
    assert "<b>" in deal_caption(db.get_deal(did)) and "<pre>" in draft_message(db.get_deal(did))


def test_dashboard(tmp_path):
    db = DB(str(tmp_path / "d.db"))
    did = db.add_deal(evaluate(item(150), W, MARKET, S))
    c = TestClient(create_app(S, db))
    assert c.get("/").status_code == 401
    r = c.get("/", auth=("admin", "pw"))
    assert r.status_code == 200 and "Nintendo Switch OLED" in r.text
    r = c.post(f"/deal/{did}/bought", auth=("admin", "pw"), follow_redirects=True)
    assert "Brouillon Leboncoin" in r.text
    c.post(f"/deal/{did}/sold", data={"price": "230"}, auth=("admin", "pw"))
    assert db.get_deal(did)["sold_price"] == 230
