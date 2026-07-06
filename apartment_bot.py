#!/usr/bin/env python3
"""apartment-digger — Telegram notifier for NEW Bucharest rental listings (<=300 EUR).

Polls several Romanian real-estate sites, keeps only genuinely new, non-promoted
listings, de-duplicates the same flat posted on multiple sites, and pushes a
compact Telegram message:

    big photo + [SOURCE] + price + phone + location (Google Maps link) + link

Secrets (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID) come from the environment / .env.
Runs completely separately from the OLX/Vinted notifiers.
"""
import argparse
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "apartment_state.json"
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"

MAX_PRICE_EUR = int(os.getenv("MAX_PRICE_EUR", "300"))
MAX_NOTIFY_PER_RUN = int(os.getenv("MAX_NOTIFY_PER_RUN", "25"))
IGNORE_PROMOTED = os.getenv("IGNORE_PROMOTED", "true").lower() not in ("0", "false", "no")
SEEN_CAP = 4000

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


def log(msg):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}Z] {msg}", flush=True)


def load_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            log(f"WARN: could not parse {path.name}: {e}")
    return default


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def make_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.8"})
    return s


def maps_link(query=None, lat=None, lon=None):
    if lat and lon:
        return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"
    if query:
        return "https://www.google.com/maps/search/?api=1&query=" + quote(query)
    return None


def signature(title, price, phone):
    """Cross-source dedup key: phone if we have it, else title+price."""
    if phone:
        digits = re.sub(r"\D", "", phone)
        if len(digits) >= 9:
            return "tel:" + digits[-9:]
    t = re.sub(r"[^a-z0-9]", "", (title or "").lower())[:45]
    return f"{t}|{price}"


# --------------------------------------------------------------------------- #
#  Sources — each returns a list of normalized listing dicts.                  #
#  Normalized keys: source, uid, title, price, phone, loc_text, maps_url,      #
#                   url, photo, promoted                                       #
# --------------------------------------------------------------------------- #

def olx_phone(session, oid):
    try:
        r = session.get(f"https://www.olx.ro/api/v1/offers/{oid}/limited-phones/", timeout=20)
        if r.ok:
            phones = r.json().get("data", {}).get("phones", [])
            return phones[0] if phones else None
    except Exception:
        pass
    return None


def fetch_olx(session):
    params = {
        "offset": 0, "limit": 40,
        "category_id": 909,   # Apartamente/garsoniere de inchiriat
        "region_id": 46,      # Bucuresti - Ilfov
        "currency": "EUR", "filter_float_price:to": MAX_PRICE_EUR,
        "sort_by": "created_at:desc",
    }
    r = session.get("https://www.olx.ro/api/v1/offers/", params=params,
                    headers={"Accept": "application/json"}, timeout=30)
    r.raise_for_status()
    out = []
    for o in r.json().get("data", []):
        loc = o.get("location") or {}
        city = ((loc.get("city") or {}).get("name") or "")
        if "bucure" not in city.lower():   # only Bucharest city (not Ilfov)
            continue
        title = o.get("title", "")
        if re.search(r"regim hotelier|hotelier|cazare|in regim", title, re.I):
            continue
        promo = o.get("promotion") or {}
        photos = o.get("photos") or []
        photo = (photos[0]["link"].replace("{width}", "800").replace("{height}", "600")
                 if photos and photos[0].get("link") else None)
        price = next((p.get("value", {}).get("label") for p in o.get("params", [])
                      if p.get("key") == "price"), "?")
        district = ((loc.get("district") or {}).get("name") or "")
        loc_text = ", ".join(x for x in [district, city] if x) or None
        mp = o.get("map") or {}
        maps = maps_link(lat=mp.get("lat"), lon=mp.get("lon")) or maps_link(query=loc_text)
        out.append({
            "source": "OLX", "uid": f"olx:{o.get('id')}", "title": title, "price": price,
            "phone": None, "loc_text": loc_text, "maps_url": maps, "url": o.get("url"),
            "photo": photo, "promoted": bool(promo.get("top_ad") or promo.get("highlighted")),
            "_olx_id": o.get("id"),
        })
    return out


def fetch_storia(session):
    url = ("https://www.storia.ro/ro/rezultate/inchiriere/apartament/bucuresti"
           f"?distanceRadius=0&limit=36&priceMax={MAX_PRICE_EUR}&by=LATEST&direction=DESC")
    r = session.get(url, headers={"Accept": "text/html"}, timeout=30)
    r.raise_for_status()
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
    if not m:
        return []
    items = (json.loads(m.group(1)).get("props", {}).get("pageProps", {})
             .get("data", {}).get("searchAds", {}).get("items", []))
    out = []
    for it in items:
        tp = it.get("totalPrice") or it.get("rentPrice") or {}
        price = f"{tp.get('value')} {tp.get('currency')}" if tp.get("value") is not None else "?"
        addr = ((it.get("location") or {}).get("address") or {})
        street = ((addr.get("street") or {}) or {}).get("name") or ""
        city = ((addr.get("city") or {}) or {}).get("name") or ""
        loc_text = ", ".join(x for x in [street, city] if x) or None
        maps = maps_link(query=(loc_text + " Bucuresti") if loc_text else None)
        imgs = it.get("images") or []
        photo = (imgs[0].get("medium") or imgs[0].get("large")) if imgs else None
        slug = it.get("slug") or ""
        if slug:
            listing_url = "https://www.storia.ro/ro/oferta/" + slug
        else:
            href = (it.get("href", "") or "").replace("[lang]", "ro").replace("/ad/", "/oferta/").lstrip("/")
            listing_url = "https://www.storia.ro/" + href
        out.append({
            "source": "STORIA", "uid": f"storia:{it.get('id')}", "title": it.get("title", ""),
            "price": price, "phone": None, "loc_text": loc_text, "maps_url": maps,
            "url": listing_url, "photo": photo,
            "promoted": bool(it.get("isPromoted")),
        })
    return out


def fetch_publi24(session):
    """publi24.ro via its JSON-LD ItemList. (romimo.ro proxies the same data.)
    No structured location/phone → best-effort location from the title."""
    url = ("https://www.publi24.ro/anunturi/imobiliare/de-inchiriat/apartamente/"
           "bucuresti/?commercial=false&maxprice=" + str(MAX_PRICE_EUR))
    r = session.get(url, headers={"Accept": "text/html"}, timeout=30)
    r.raise_for_status()
    m = re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', r.text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1).strip(), strict=False)
    except Exception as e:
        log(f"publi24 ld+json parse failed: {e}")
        return []
    import html as _html
    out = []
    for it in data.get("itemListElement", []):
        if not isinstance(it, dict) or not it.get("url"):
            continue
        title = _html.unescape((it.get("name") or "").strip())
        href = it["url"]
        u = href if href.startswith("http") else "https://www.publi24.ro/" + href.lstrip("/")
        imgs = it.get("image") or []
        photo = None
        if imgs:
            photo = imgs[0].get("contentUrl") if isinstance(imgs[0], dict) else imgs[0]
        offers = it.get("offers") or {}
        pv = offers.get("price")
        cur = offers.get("priceCurrency", "")
        try:
            num = float(pv)
            pv = str(int(num))
            # publi24 mislabels RON prices as EUR; a >300 "EUR" value is really RON.
            if num > MAX_PRICE_EUR and cur == "EUR":
                cur = "RON"
        except Exception:
            pass
        price = f"{pv} {cur}".strip() if pv else "?"
        # Best-effort location from the title (publi24 has no structured field).
        loc_text = None
        ms = re.search(r"(Sector(?:ul)?\s*\d)", title, re.I)
        if ms:
            loc_text = ms.group(1)
        else:
            head = re.split(r"[-,|/]", title)[0].strip()
            if 3 <= len(head) <= 30:
                loc_text = head
        maps = maps_link(query=loc_text + " Bucuresti") if loc_text else None
        out.append({
            "source": "PUBLI24", "uid": f"publi24:{u}", "title": title, "price": price,
            "phone": None, "loc_text": loc_text, "maps_url": maps, "url": u,
            "photo": photo, "promoted": False,
        })
    return out


SOURCES = [fetch_olx, fetch_storia, fetch_publi24]


# --------------------------------------------------------------------------- #

def enrich_phone(session, listing):
    """Fetch the phone number lazily, only for a listing we are about to send."""
    if listing.get("phone"):
        return listing["phone"]
    if listing["source"] == "OLX" and listing.get("_olx_id"):
        return olx_phone(session, listing["_olx_id"])
    return None


def caption(l):
    src = html.escape(l["source"])
    title = html.escape(l.get("title") or "(fără titlu)")
    price = html.escape(l.get("price") or "?")
    phone = html.escape(l["phone"]) if l.get("phone") else "nr not found"
    if l.get("loc_text") and l.get("maps_url"):
        loc = f'<a href="{l["maps_url"]}">{html.escape(l["loc_text"])}</a>'
    elif l.get("maps_url"):
        loc = f'<a href="{l["maps_url"]}">vezi pe hartă</a>'
    else:
        loc = "location not found"
    return (f'🏠 <b>[{src}]</b> {title}\n'
            f'💶 {price}\n'
            f'📞 {phone}\n'
            f'📍 {loc}\n'
            f'🔗 {l.get("url")}')


def send_photo(token, chat_id, photo, cap):
    if photo:
        url = TELEGRAM_API.format(token=token, method="sendPhoto")
        r = requests.post(url, data={"chat_id": chat_id, "photo": photo,
                                     "caption": cap, "parse_mode": "HTML"}, timeout=30)
        if r.status_code == 429:
            retry = 5
            try:
                retry = r.json().get("parameters", {}).get("retry_after", 5)
            except Exception:
                pass
            time.sleep(retry + 1)
            r = requests.post(url, data={"chat_id": chat_id, "photo": photo,
                                         "caption": cap, "parse_mode": "HTML"}, timeout=30)
        if r.ok:
            return r
    msg_url = TELEGRAM_API.format(token=token, method="sendMessage")
    return requests.post(msg_url, data={"chat_id": chat_id, "text": cap,
                                        "parse_mode": "HTML"}, timeout=30)


def run_once():
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log("ERROR: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set.")
        sys.exit(1)

    state = load_json(STATE_FILE, {})
    seen_uid = set(state.get("seen_uid", []))
    seen_sig = set(state.get("seen_sig", []))
    uid_order = state.get("seen_uid", [])
    sig_order = state.get("seen_sig", [])
    first_ever = "started" not in state

    session = make_session()

    # Collect from all sources.
    listings = []
    for src in SOURCES:
        try:
            got = src(session)
            listings.extend(got)
            log(f"{src.__name__}: {len(got)} listings")
        except Exception as e:
            log(f"{src.__name__} failed: {type(e).__name__}: {e}")

    sent = 0
    for l in listings:
        uid = l["uid"]
        if uid in seen_uid:
            continue
        seen_uid.add(uid)
        uid_order.append(uid)

        if first_ever:
            continue  # seeding: record only, no notification
        if IGNORE_PROMOTED and l.get("promoted"):
            continue
        if sent >= MAX_NOTIFY_PER_RUN:
            continue

        phone = enrich_phone(session, l)
        l["phone"] = phone
        sig = signature(l.get("title"), l.get("price"), phone)
        if sig in seen_sig:
            continue  # same flat already sent from another source
        seen_sig.add(sig)
        sig_order.append(sig)

        try:
            resp = send_photo(token, chat_id, l.get("photo"), caption(l))
        except Exception as e:
            log(f"[{l['source']}] Telegram exception: {type(e).__name__}")
            continue
        if resp.ok:
            sent += 1
            log(f"[{l['source']}] sent {uid}: {l.get('title','')[:45]}")
        else:
            log(f"[{l['source']}] Telegram error {resp.status_code}: {resp.text[:150]}")
        time.sleep(1.2)

    state["started"] = True
    state["seen_uid"] = uid_order[-SEEN_CAP:]
    state["seen_sig"] = sig_order[-SEEN_CAP:]
    save_state(state)
    log(f"Done. New listings sent: {sent}"
        + (" (first run = seeding, nothing sent)" if first_ever else ""))
    return sent


def run_test():
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    session = make_session()
    sample = None
    for src in SOURCES:
        got = src(session)
        log(f"{src.__name__}: {len(got)} listings")
        for l in got[:2]:
            l["phone"] = enrich_phone(session, l)
            print("-" * 60)
            print(caption(l))
            if sample is None:
                sample = l
    if sample:
        send_photo(token, chat_id, sample.get("photo"),
                   "✅ TEST apartment-digger\n" + caption(sample))
        log("TEST: sent one sample to Telegram.")


def main():
    ap = argparse.ArgumentParser(description="apartment-digger — Bucharest rentals -> Telegram")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--loop", type=int, metavar="SECONDS", default=0)
    args = ap.parse_args()
    if args.test:
        run_test()
    elif args.loop > 0:
        log(f"Loop mode: every {args.loop}s.")
        while True:
            start = time.monotonic()
            try:
                run_once()
            except Exception as e:
                log(f"Run error: {type(e).__name__}: {e}")
            time.sleep(max(5, args.loop - (time.monotonic() - start)))
    else:
        run_once()


if __name__ == "__main__":
    main()
