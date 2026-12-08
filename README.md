# 💸 Deal finder — eBay + Vinted → Telegram → Leboncoin drafts

Scans eBay and Vinted for underpriced items, works out your **real net margin**
(buyer fees, shipping in, rounding), and sends deals to your **Telegram bot**.
Tap **"Acheté"** and it sends a ready-to-paste **Leboncoin listing** (title, price, description).
Then track sales and profit with `/sold` or in the web dashboard.

```
eBay Browse API ─┐                         ┌─► Telegram alert  [Voir] [Acheté] [Ignorer]
                 ├─► margin engine ─► SQLite┤
Vinted catalog ──┘   (median, fees,        └─► Dashboard :8080  (deals, drafts, profit)
                      exclusions)
```

## 1. Setup (10 min)

**Telegram bot**
1. In Telegram, message **@BotFather** → `/newbot` → copy the token.
2. Send any message to your new bot, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `message.chat.id`.

**eBay keys** (free)
1. Create an account at https://developer.ebay.com → *Application Keys*.
2. Create a **Production** keyset → copy *App ID (Client ID)* and *Cert ID (Client Secret)*.

**On your server**
```bash
git clone <this folder> dealfinder   # or scp/unzip it
cd dealfinder
cp .env.example .env                  # paste the tokens + choose a dashboard password
cp config.example.yaml config.yaml    # edit your watches
docker compose run --rm dealfinder python -m app.main --once   # dry-run one scan
docker compose up -d
docker compose logs -f
```
Dashboard: `http://SERVER_IP:8080`. If the server is exposed to the internet,
put it behind your reverse proxy / VPN instead of opening the port.

Without Docker: `pip install -r requirements.txt && python -m app.main`.

## 2. How a deal is decided

For each watch, every listing seen is stored as a **comparable price** (30-day window).
A new listing becomes a deal only if:

| Check | Default |
|---|---|
| price ≤ `max_buy` | per watch |
| title has no exclusion words (HS, cassé, pour pièces, coque, boîte vide…) | built-in + yours |
| price is ≥ `min_discount_pct` below the market median | 25 % |
| `LBC price − fees − shipping − buy cost ≥ min_margin` | 20 € |

- **Buy cost** = price + Vinted buyer protection (0.70 € + 5 %, or the real fee if Vinted gives it) + shipping.
- **LBC price** = market median × `resale_factor` (0.95), rounded down to 5 €.
  Or set `resale_price` on a watch to fix it yourself (better for niche items).
- The first scans are "learning" ones: no alerts until a watch has `min_comparables` prices (5),
  unless it has a fixed `resale_price`.

**Tuning:** too many bad alerts → add `exclude` words, raise `min_discount_pct`, or set `resale_price`.
Too few → widen the `query` or lower `min_margin`.

## 3. Telegram commands

| | |
|---|---|
| buttons on each alert | **Voir** · **Acheté → brouillon LBC** · **Ignorer** |
| `/stats` | stock, money invested, realised profit |
| `/draft ID` | resend the Leboncoin draft |
| `/listed ID` | mark as published on Leboncoin |
| `/sold ID PRICE` | mark as sold → profit computed |
| `/pause` `/resume` | stop/start alerts |

Only your `TELEGRAM_CHAT_ID` can control the bot.

## 4. Notes

- **Vinted** has no official API. The tool reads its public catalog endpoint gently
  (one call per watch per scan, random delays). If your server IP gets blocked,
  set `sources: [ebay]` on the watches and increase `scan_interval_min`.
- **Publishing on Leboncoin is manual on purpose:** take your own photos once the item arrives,
  test it, and paste the draft (~30 s). See "Auto-listing" below.
- **Selling regularly for profit = professional activity in France.** Use a Leboncoin
  *Compte Pro* and declare the income (micro-entreprise is the simplest route).

## 5. Files

```
app/sources/ebay.py     eBay Browse API (OAuth client credentials)
app/sources/vinted.py   Vinted catalog
app/pricing.py          exclusions, fees, median, margin
app/scanner.py          scan loop
app/telegram.py         bot: alerts, buttons, commands
app/listing.py          Leboncoin draft generator (FR)
app/web.py              dashboard
tests/                  pytest (run: python -m pytest -q)
```
