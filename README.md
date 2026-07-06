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
| Publi24 | ✅ | JSON-LD; basic data, location best-effort |
| Romimo | ✅ | same data as Publi24 (covered by it) |
| Imoradar24 | ⏭️ | skipped — JS SPA aggregator, mostly duplicates |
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

## 🖥️ Where to run it

Anything that stays on and has internet works — it's a featherweight task
(~2 s of work every few minutes):

- **A small cloud VM** (e.g. Oracle Cloud Free Tier) — always on, set-and-forget.
- **A Raspberry Pi** at home (a Pi Zero 2 W is plenty, ~1 W ≈ pennies/month) — its
  residential IP also helps with sites that block datacenter IPs.
- **An old Android phone** via [Termux](https://termux.dev) — free, but disable
  battery optimization so Android doesn't kill it.

## 📄 License

[MIT](LICENSE) — free to use, copy, modify and share. Attribution appreciated
but not required.
