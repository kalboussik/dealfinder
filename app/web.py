"""Small dashboard: deals, drafts, profit tracking. HTTP Basic auth."""
from __future__ import annotations

import html
import secrets

from fastapi import Depends, FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .listing import make_draft

security = HTTPBasic()

CSS = """
body{font-family:system-ui,sans-serif;margin:0;background:#f6f7f9;color:#1d2330}
header{background:#1d2330;color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center}
header a{color:#cfd6e4;text-decoration:none}header a.on{color:#fff;font-weight:600}
main{padding:20px 24px;max-width:1200px;margin:auto}
.kpis{display:flex;gap:12px;margin-bottom:18px;flex-wrap:wrap}
.kpi{background:#fff;border-radius:10px;padding:12px 18px;min-width:130px;box-shadow:0 1px 2px #0001}
.kpi b{display:block;font-size:22px}.kpi span{font-size:12px;color:#667}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 2px #0001}
th,td{padding:8px 10px;border-bottom:1px solid #eef;text-align:left;font-size:14px;vertical-align:middle}
th{background:#fafbfc;font-size:12px;color:#667;text-transform:uppercase}
img{width:56px;height:56px;object-fit:cover;border-radius:6px}
.pos{color:#13804b;font-weight:600}.tag{font-size:11px;padding:2px 7px;border-radius:9px;background:#eef}
form{display:inline}button,input{font:inherit;font-size:13px;padding:4px 8px;border-radius:6px;border:1px solid #ccd}
button{background:#fff;cursor:pointer}button.p{background:#1d2330;color:#fff;border-color:#1d2330}
pre{white-space:pre-wrap;background:#fff;padding:14px;border-radius:8px;border:1px solid #e3e6ee}
.copy{font-family:monospace;background:#fff;padding:8px;border:1px solid #e3e6ee;border-radius:6px}
"""

STATUSES = ["new", "bought", "listed", "sold", "skipped"]


def e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def create_app(settings, db, scanner=None) -> FastAPI:
    app = FastAPI(title="Deal finder", docs_url=None, redoc_url=None)

    def auth(c: HTTPBasicCredentials = Depends(security)):
        ok_u = secrets.compare_digest(c.username, settings.dashboard_user)
        ok_p = bool(settings.dashboard_password) and secrets.compare_digest(
            c.password, settings.dashboard_password)
        if not (ok_u and ok_p):
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

    def page(body: str, active: str = "") -> HTMLResponse:
        nav = "".join(
            f'<a class="{"on" if s == active else ""}" href="/?status={s}">{s}</a>' for s in STATUSES)
        return HTMLResponse(f"<!doctype html><html><head><meta charset=utf-8>"
                            f"<meta name=viewport content='width=device-width'>"
                            f"<title>Deal finder</title><style>{CSS}</style></head><body>"
                            f"<header><b>💸 Deal finder</b>{nav}</header><main>{body}</main></body></html>")

    @app.get("/healthz")
    def health():
        return {"ok": True, "last_run": scanner.last_run if scanner else {}}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
    def index(status: str = "new"):
        s = db.stats()
        kpis = "".join(f'<div class="kpi"><b>{v}</b><span>{k}</span></div>' for k, v in [
            ("Nouveaux deals", int(s["new"])),
            ("En stock", int(s["bought"]) + int(s["listed"])),
            ("Investi", f"{s['stock_value']:.0f} €"),
            ("Vendus", int(s["sold"])),
            ("Profit réalisé", f"{s['profit']:.2f} €"),
        ])
        rows = []
        for d in db.list_deals(status):
            actions = {
                "new": f'<form method=post action="/deal/{d["id"]}/bought"><button class=p>Acheté</button></form> '
                       f'<form method=post action="/deal/{d["id"]}/skipped"><button>Ignorer</button></form>',
                "bought": f'<a href="/deal/{d["id"]}">Brouillon LBC</a> '
                          f'<form method=post action="/deal/{d["id"]}/listed"><button>Publié</button></form>',
                "listed": f'<form method=post action="/deal/{d["id"]}/sold">'
                          f'<input name=price size=5 placeholder="prix"><button class=p>Vendu</button></form>',
                "sold": f'<span class=pos>{(d["sold_price"] or 0) - d["buy_cost"]:+.2f} €</span>',
                "skipped": "",
            }[d["status"]]
            img = f'<img src="{e(d["photo"])}" loading=lazy>' if d["photo"] else ""
            rows.append(
                f"<tr><td>{img}</td>"
                f"<td><a href='{e(d['url'])}' target=_blank>{e(d['title'])}</a><br>"
                f"<span class=tag>{e(d['source'])}</span> <span class=tag>{e(d['watch'])}</span></td>"
                f"<td>{d['buy_price']:.2f} €<br><small>coût {d['buy_cost']:.2f}</small></td>"
                f"<td>{d['lbc_price']:.0f} €</td><td class=pos>+{d['net_margin']:.2f} €</td>"
                f"<td>{actions}</td></tr>")
        table = ("<table><tr><th></th><th>Annonce</th><th>Achat</th><th>Prix LBC</th>"
                 "<th>Marge</th><th></th></tr>" + "".join(rows) + "</table>") if rows \
            else "<p>Rien ici pour l'instant.</p>"
        return page(f'<div class="kpis">{kpis}</div>{table}', status)

    @app.get("/deal/{deal_id}", response_class=HTMLResponse, dependencies=[Depends(auth)])
    def deal(deal_id: int):
        d = db.get_deal(deal_id)
        if not d:
            raise HTTPException(404)
        dr = make_draft(d)
        checklist = "".join(f"<li>{e(c)}</li>" for c in dr["checklist"])
        return page(
            f"<h2>Brouillon Leboncoin — deal #{d['id']}</h2>"
            f"<p><b>Titre</b></p><div class=copy>{e(dr['title'])}</div>"
            f"<p><b>Prix</b></p><div class=copy>{dr['price']}</div>"
            f"<p><b>Catégorie</b> : {e(dr['category'])}</p>"
            f"<p><b>Description</b></p><pre>{e(dr['description'])}</pre>"
            f"<p><b>Avant de publier</b></p><ul>{checklist}</ul>"
            f"<p><a href='https://www.leboncoin.fr/deposer-une-annonce' target=_blank>"
            f"Ouvrir le dépôt d'annonce Leboncoin →</a></p>", d["status"])

    @app.post("/deal/{deal_id}/{status}", dependencies=[Depends(auth)])
    def set_status(deal_id: int, status: str, price: str | None = Form(None)):
        if status not in STATUSES:
            raise HTTPException(400)
        sold = float(price.replace(",", ".")) if (status == "sold" and price) else None
        db.set_status(deal_id, status, sold_price=sold)
        target = f"/deal/{deal_id}" if status == "bought" else "/?status=" + status
        return RedirectResponse(target, status_code=303)

    return app
