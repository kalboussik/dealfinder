"""Minimal Telegram bot (raw Bot API over httpx, long polling)."""
from __future__ import annotations

import asyncio
import html
import logging

import httpx

from .db import DB
from .listing import make_draft

log = logging.getLogger("telegram")

SRC_ICON = {"ebay": "🛒 eBay", "vinted": "👕 Vinted"}


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def deal_caption(d: dict) -> str:
    median = f"{d['market_median']:.0f} €" if d.get("market_median") else "fixé"
    return (
        f"<b>{_e(d['title'])}</b>\n"
        f"{SRC_ICON.get(d['source'], d['source'])} · watch <i>{_e(d['watch'])}</i>\n\n"
        f"💶 Prix : <b>{d['buy_price']:.2f} €</b> (coût total {d['buy_cost']:.2f} €)\n"
        f"📊 Médiane marché : {median}\n"
        f"🏷 Prix LBC conseillé : <b>{d['lbc_price']:.0f} €</b>\n"
        f"✅ Marge nette : <b>+{d['net_margin']:.2f} €</b>\n"
        f"État : {_e(d.get('condition') or '?')}"
    )


def deal_keyboard(deal_id: int, url: str) -> dict:
    return {"inline_keyboard": [
        [{"text": "🔗 Voir l'annonce", "url": url}],
        [{"text": "✅ Acheté → brouillon LBC", "callback_data": f"bought:{deal_id}"},
         {"text": "❌ Ignorer", "callback_data": f"skip:{deal_id}"}],
    ]}


def draft_message(d: dict) -> str:
    dr = make_draft(d)
    checklist = "\n".join(f"• {_e(c)}" for c in dr["checklist"])
    return (
        f"📝 <b>Brouillon Leboncoin</b> (deal #{d['id']})\n\n"
        f"<b>Titre</b>\n<code>{_e(dr['title'])}</code>\n\n"
        f"<b>Prix</b>\n<code>{dr['price']}</code>\n\n"
        f"<b>Catégorie</b> : {_e(dr['category'])}\n\n"
        f"<b>Description</b>\n<pre>{_e(dr['description'])}</pre>\n\n"
        f"<b>Avant de publier</b>\n{checklist}\n\n"
        f"Une fois vendu : <code>/sold {d['id']} PRIX</code>"
    )


class TelegramBot:
    def __init__(self, token: str, chat_id: str, db: DB):
        self.token, self.chat_id, self.db = token, str(chat_id), db
        self.api = f"https://api.telegram.org/bot{token}"
        self.http = httpx.AsyncClient(timeout=40)
        self.paused = False

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    async def call(self, method: str, **payload):
        r = await self.http.post(f"{self.api}/{method}", json=payload)
        j = r.json()
        if not j.get("ok"):
            log.warning("telegram %s failed: %s", method, j.get("description"))
        return j

    async def send(self, text: str, **kw):
        return await self.call("sendMessage", chat_id=self.chat_id, text=text,
                               parse_mode="HTML", disable_web_page_preview=True, **kw)

    async def send_deal(self, deal_id: int, d: dict):
        caption = deal_caption(d)
        kb = deal_keyboard(deal_id, d["url"])
        if d.get("photo"):
            j = await self.call("sendPhoto", chat_id=self.chat_id, photo=d["photo"],
                                caption=caption, parse_mode="HTML", reply_markup=kb)
            if j.get("ok"):
                return
        await self.send(caption, reply_markup=kb)

    # --- incoming updates -------------------------------------------------
    async def poll_forever(self):
        offset = 0
        while True:
            try:
                r = await self.http.get(f"{self.api}/getUpdates",
                                        params={"timeout": 30, "offset": offset})
                for u in r.json().get("result", []):
                    offset = u["update_id"] + 1
                    try:
                        await self.handle(u)
                    except Exception:
                        log.exception("update handling failed")
            except Exception as e:
                log.warning("telegram poll error: %s", e)
                await asyncio.sleep(5)

    async def handle(self, u: dict):
        if cq := u.get("callback_query"):
            if str(cq["message"]["chat"]["id"]) != self.chat_id:
                return
            action, _, raw_id = cq.get("data", "").partition(":")
            deal_id = int(raw_id)
            d = self.db.get_deal(deal_id)
            if not d:
                return await self.call("answerCallbackQuery", callback_query_id=cq["id"],
                                       text="Deal introuvable")
            if action == "bought":
                self.db.set_status(deal_id, "bought")
                await self.call("answerCallbackQuery", callback_query_id=cq["id"], text="Noté comme acheté")
                await self.send(draft_message(self.db.get_deal(deal_id)))
            elif action == "skip":
                self.db.set_status(deal_id, "skipped")
                await self.call("answerCallbackQuery", callback_query_id=cq["id"], text="Ignoré")
            return

        msg = u.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != self.chat_id:
            return  # ignore strangers
        text = (msg.get("text") or "").strip()
        cmd, *args = text.split() or [""]
        if cmd in ("/start", "/help"):
            await self.send(
                "🤖 <b>Deal finder</b>\n"
                "/stats – profit et stock\n"
                "/draft ID – régénérer le brouillon LBC\n"
                "/listed ID – marquer comme publié sur LBC\n"
                "/sold ID PRIX – marquer comme vendu\n"
                "/pause, /resume – couper/reprendre les alertes")
        elif cmd == "/stats":
            s = self.db.stats()
            await self.send(
                f"📦 En stock : {int(s['bought']) + int(s['listed'])} "
                f"({s['stock_value']:.0f} € investis)\n"
                f"🟢 Publiés : {int(s['listed'])} · 💰 Vendus : {int(s['sold'])}\n"
                f"📈 Profit réalisé : <b>{s['profit']:.2f} €</b>\n"
                f"🔔 Alertes en attente : {int(s['new'])}")
        elif cmd == "/draft" and args:
            d = self.db.get_deal(int(args[0]))
            await self.send(draft_message(d) if d else "Deal introuvable")
        elif cmd == "/listed" and args:
            self.db.set_status(int(args[0]), "listed")
            await self.send(f"Deal #{args[0]} marqué comme publié ✅")
        elif cmd == "/sold" and len(args) >= 2:
            d = self.db.get_deal(int(args[0]))
            if not d:
                return await self.send("Deal introuvable")
            price = float(args[1].replace(",", "."))
            self.db.set_status(d["id"], "sold", sold_price=price)
            await self.send(f"💰 Vendu {price:.2f} € → profit <b>{price - d['buy_cost']:+.2f} €</b>")
        elif cmd == "/pause":
            self.paused = True
            await self.send("⏸ Alertes en pause")
        elif cmd == "/resume":
            self.paused = False
            await self.send("▶️ Alertes reprises")
