#!/usr/bin/env python3
"""Surveille le flux RSS officiel du forum Ikariam (section FR ~Informations~)
et prépare les annonces de promotions pour un webhook Discord.

Par défaut, le script n'envoie rien : il affiche les nouveautés.
L'envoi Discord n'a lieu qu'avec --send et une URL de webhook.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

RSS_URL = "https://forum.ikariam.gameforge.com/forum/board-feed/113/"
USER_AGENT = (
    "IkariamPromoWatch/1.0 "
    "(lecteur RSS personnel ; contact via le propriétaire du webhook)"
)

# Fils récurrents mis à jour sur place (le GUID RSS ne change pas).
WATCH_THREAD_IDS = {
    "111466",  # Remises, offres et promotions Ikariam !
    "111679",  # Happy Day !
}

# Mots-clés cherchés dans le titre (limites de mot, pour éviter les faux positifs).
TITLE_KEYWORDS = [
    "promo",
    "promotion",
    "promotions",
    "remise",
    "remises",
    "offre",
    "offres",
    "réduction",
    "reduction",
    "réductions",
    "reductions",
    "ambroisie",
    "ambrosia",
    "happy day",
    "happy hour",
    "cashback",
    "événement",
    "évènement",
    "evenement",
    "roue des dieux",
    "piège en haute mer",
    "piege en haute mer",
]

# Expressions typiques des annonces boutique / Ambroisie, cherchées dans le texte.
BODY_PHRASES = [
    "en promotion",
    "période de remise",
    "periode de remise",
    "happy day",
    "happy hour",
    "cashback",
    "ambroisie supplémentaire",
    "ambroisie supplementaire",
    "bonus d'ambroisie",
]

CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
DC_NS = "http://purl.org/dc/elements/1.1/"

TAG_RE = re.compile(r"<[^>]+>")
THREAD_ID_RE = re.compile(r"/thread/(\d+)-")


def strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|div|tr|li|h[1-6])>", "\n", text, flags=re.I)
    text = re.sub(r"</td>", " | ", text, flags=re.I)
    text = TAG_RE.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def thread_id_from_link(link: str) -> str | None:
    match = THREAD_ID_RE.search(link or "")
    return match.group(1) if match else None


def contains_phrase(haystack: str, phrase: str) -> bool:
    pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
    return re.search(pattern, haystack, flags=re.IGNORECASE) is not None


def matches_filter(title: str, body: str, thread_id: str | None) -> bool:
    if thread_id and thread_id in WATCH_THREAD_IDS:
        return True
    title_norm = normalize(title)
    if any(contains_phrase(title_norm, keyword) for keyword in TITLE_KEYWORDS):
        return True
    body_norm = normalize(body)
    return any(contains_phrase(body_norm, phrase) for phrase in BODY_PHRASES)


def item_key(guid: str, pub_date: str, body: str) -> str:
    digest = hashlib.sha256(normalize(body).encode("utf-8")).hexdigest()[:16]
    return f"{guid}|{pub_date}|{digest}"


def parse_rss(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Flux RSS invalide : pas d'élément channel.")

    items: list[dict] = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link).strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        creator = ""
        for el in item:
            if el.tag.endswith("creator"):
                creator = (el.text or "").strip()
        encoded = item.find(f"{{{CONTENT_NS}}}encoded")
        raw = (encoded.text if encoded is not None and encoded.text else None) or (
            item.findtext("description") or ""
        )
        body = strip_html(raw)
        tid = thread_id_from_link(link or guid)
        items.append(
            {
                "title": title,
                "link": link,
                "guid": guid,
                "pub_date": pub_date,
                "creator": creator,
                "body": body,
                "thread_id": tid,
                "key": item_key(guid, pub_date, body),
            }
        )
    return items


def fetch_rss(url: str, timeout: int = 30) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def load_seen(path: Path) -> set[str]:
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        keys = data.get("keys", [])
    else:
        keys = data
    return set(keys)


def save_seen(path: Path, keys: set[str]) -> None:
    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "keys": sorted(keys),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def format_console(item: dict) -> str:
    preview = item["body"]
    if len(preview) > 800:
        preview = preview[:800].rstrip() + "…"
    lines = [
        f"- {item['title']}",
        f"  Date RSS : {item['pub_date'] or '(absente)'}",
        f"  Auteur   : {item['creator'] or '(inconnu)'}",
        f"  Lien     : {item['link']}",
        f"  Texte    :",
    ]
    for line in preview.splitlines() or [""]:
        lines.append(f"    {line}")
    return "\n".join(lines)


def discord_embed(item: dict) -> dict:
    description = item["body"]
    if len(description) > 3500:
        description = description[:3500].rstrip() + "…"
    if item["link"]:
        description = f"{description}\n\n[Voir le message sur le forum]({item['link']})"
    embed = {
        "title": item["title"][:256],
        "description": description,
        "color": 0x0C7D48,
    }
    if item["link"]:
        embed["url"] = item["link"]
    if item["creator"]:
        embed["footer"] = {"text": f"Annonce : {item['creator']}"}
    return embed


def send_webhook(url: str, items: list[dict]) -> None:
    for item in items:
        payload = json.dumps(
            {
                "username": "Ikariam Promos",
                "embeds": [discord_embed(item)],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            # Discord répond 204 No Content en cas de succès.
            if response.status not in (200, 204):
                raise RuntimeError(f"Webhook Discord : HTTP {response.status}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Lit le RSS officiel Ikariam FR et filtre les promotions."
    )
    parser.add_argument("--rss", default=RSS_URL, help="URL du flux RSS à lire.")
    parser.add_argument(
        "--seen",
        default=str(Path(__file__).resolve().parent / "seen.json"),
        help="Fichier d'historique des annonces déjà vues.",
    )
    parser.add_argument(
        "--webhook",
        default=os.environ.get("DISCORD_WEBHOOK_URL", ""),
        help="URL du webhook Discord (ou variable DISCORD_WEBHOOK_URL).",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Enregistre les annonces actuelles sans les considérer comme nouvelles.",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Envoie les nouveautés au webhook. Sans ce drapeau, rien n'est envoyé.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    seen_path = Path(args.seen)

    try:
        xml_bytes = fetch_rss(args.rss)
        items = parse_rss(xml_bytes)
    except urllib.error.URLError as exc:
        print(f"Erreur réseau en lisant le flux : {exc}", file=sys.stderr)
        return 1
    except ET.ParseError as exc:
        print(f"Flux RSS illisible : {exc}", file=sys.stderr)
        return 1

    matched = [item for item in items if matches_filter(item["title"], item["body"], item["thread_id"])]
    seen = load_seen(seen_path)

    if args.init or not seen_path.exists():
        for item in matched:
            seen.add(item["key"])
        save_seen(seen_path, seen)
        print(
            f"{len(items)} entrée(s) dans le flux, {len(matched)} correspondante(s). "
            f"Historique initialisé dans {seen_path} "
            f"({'--init' if args.init else 'première exécution'}, rien n'est envoyé)."
        )
        for item in matched:
            print()
            print(format_console(item))
        return 0

    new_items = [item for item in matched if item["key"] not in seen]
    print(
        f"{len(items)} entrée(s) dans le flux, {len(matched)} correspondante(s), "
        f"{len(new_items)} nouveauté(s)."
    )

    if not new_items:
        return 0

    for item in new_items:
        print()
        print(format_console(item))

    if args.send:
        if not args.webhook:
            print(
                "Aucun webhook fourni (--webhook ou DISCORD_WEBHOOK_URL). Envoi annulé.",
                file=sys.stderr,
            )
            return 2
        send_webhook(args.webhook, new_items)
        print(f"\n{len(new_items)} message(s) envoyé(s) au webhook.")
        for item in new_items:
            seen.add(item["key"])
        save_seen(seen_path, seen)
    else:
        print("\nMode lecture seule : rien n'a été envoyé (ajoute --send pour publier).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
