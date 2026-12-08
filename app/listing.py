"""Leboncoin listing draft generator (French, ready to paste)."""
from __future__ import annotations

import re

CONDITION_MAP = {
    # Vinted statuses
    "neuf avec étiquette": "Neuf avec étiquette",
    "neuf sans étiquette": "Neuf",
    "très bon état": "Très bon état",
    "bon état": "Bon état",
    "satisfaisant": "État satisfaisant",
    # eBay conditions
    "new": "Neuf", "neuf": "Neuf", "brand new": "Neuf",
    "like new": "Comme neuf", "open box": "Comme neuf",
    "used": "Bon état", "occasion": "Bon état", "d'occasion": "Bon état",
    "very good": "Très bon état", "good": "Bon état",
    "certified - refurbished": "Reconditionné", "seller refurbished": "Reconditionné",
}

NOISE = re.compile(r"(?i)\b(urgent|wow|l@@k|look|top affaire|bonne affaire|prix ferme|"
                   r"livraison gratuite|free shipping|envoi gratuit|neuf\?|!!+)\b|[!★☆✨🔥💥]+")


def clean_title(title: str, brand: str = "") -> str:
    t = NOISE.sub(" ", title)
    t = re.sub(r"\s+", " ", t).strip(" -–|,.")
    if brand and brand.lower() not in t.lower():
        t = f"{brand} {t}"
    t = t[:1].upper() + t[1:]
    return t[:100]


def condition_fr(raw: str) -> str:
    return CONDITION_MAP.get((raw or "").strip().lower(), "Bon état")


def make_draft(deal: dict) -> dict:
    title = clean_title(deal["title"], deal.get("brand") or "")
    cond = condition_fr(deal.get("condition", ""))
    lines = [
        f"{title}",
        "",
        f"État : {cond}.",
    ]
    if deal.get("brand"):
        lines.append(f"Marque : {deal['brand']}.")
    if deal.get("size"):
        lines.append(f"Taille / format : {deal['size']}.")
    lines += [
        "",
        "Fonctionne parfaitement, testé avant envoi.",
        "Photos réelles de l'article.",
        "",
        "Envoi rapide et soigné via le paiement sécurisé leboncoin, "
        "ou remise en main propre possible.",
        "N'hésitez pas si vous avez des questions.",
    ]
    return {
        "title": title,
        "price": int(deal["lbc_price"]),
        "category": deal.get("lbc_category") or "",
        "description": "\n".join(lines),
        "checklist": [
            "Prends tes propres photos une fois l'article reçu (pas celles du vendeur d'origine).",
            "Teste l'article et corrige l'état / la description si besoin.",
            "Retire les mentions qui ne sont pas vraies pour ton exemplaire.",
        ],
    }
