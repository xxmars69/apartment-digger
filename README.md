# 🏠 apartment-digger

Real-time **Telegram notifier for new apartment rentals in Bucharest** (≤ 300 €/month).

It polls several Romanian real-estate sites every few minutes, filters out
promoted ads, de-duplicates the same flat listed on multiple sites, and sends a
clean Telegram card the moment a genuinely new listing appears.

Each notification looks like this:

```
🏠 [OLX] Garsonieră Drumul Taberei, mobilată
💶 300 €
📞 077 562 6825
📍 Sectorul 6, București        ← tap → opens Google Maps
🔗 https://www.olx.ro/d/oferta/...
```

*(a big photo of the apartment is attached above the text)*

---

## ✨ Features

- **Multi-source** — aggregates listings from several portals into one feed.
- **New-only** — first run silently learns existing ads; afterwards only truly
  new listings are pushed.
- **No promoted ads** — paid/bumped listings are skipped automatically.
- **Cross-site de-duplication** — the same flat posted on two sites (or the same
  phone number) is sent only once.
- **Rich cards** — big photo, source tag, price, phone (when available), a
  location that opens **Google Maps** at the exact spot, and the listing link.
- **Runs 24/7** in the cloud via a `systemd` timer — no computer needed.

## 🔌 Sources

| Source | Status | Notes |
|--------|--------|-------|
| OLX | ✅ | full data incl. phone + exact GPS pin |
| Storia | ✅ | full data (phone hidden by the site) |
| Romimo | 🚧 | planned |
| Publi24 | 🚧 | planned |
| Imoradar24 | 🚧 | planned |
| Imobiliare.ro | ⚠️ | anti-bot; needs a residential IP |
| Facebook groups | ⚠️ | requires a logged-in session; not reliable server-side |

## 🚀 Run it

```bash
pip install -r requirements.txt
cp .env.example .env          # add your bot token + chat id
python apartment_bot.py --test    # print sample cards + send one test message
python apartment_bot.py           # one poll (first run = silent seeding)
python apartment_bot.py --loop 180  # poll forever, every 3 minutes
```

### Deploy on a server (Ubuntu)
```bash
bash setup_apartment.sh
```
Installs a `systemd` timer that runs the bot every 3 minutes.

## ⚙️ Configuration

- Secrets in `.env` (git-ignored): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- Optional env: `MAX_PRICE_EUR` (default 300), `MAX_NOTIFY_PER_RUN`.
- Runtime memory is kept in `apartment_state.json` (also git-ignored).

## 📄 License

**All Rights Reserved** — see [LICENSE](LICENSE). The code is public for
demonstration only; copying or reuse is not permitted.
