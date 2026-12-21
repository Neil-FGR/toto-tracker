# Toto4 / Toto5 tracker – standalone version

Theory-only trotting predictor. Every day it builds one small Veikkaus system (max €1.50, so up to 15 rows at 10c): Toto4, else Toto5, or a Toto75 on jackpot Saturdays. In the most open race it adds one outsider, but only when its chance looks bigger than the crowd thinks or it has hidden form (top driver, bad draw or break last time, one bad run hiding good form). It also tracks a notional €1 win bet on the best-value horse, settles results each evening, and adjusts its own weights after every 7 settled days.

It runs free on GitHub: **GitHub Actions** runs the Python script on a schedule and **GitHub Pages** shows the tracker page. Nothing here needs Claude.

## What runs when (Helsinki time, winter)

| Time | Step | What it does |
|---|---|---|
| 09:12 | morning | Retries yesterday's result if it was missing, then picks today's game and value horse |
| 14:12 | midday | Checks for scratched horses and refreshes crowd shares |
| 23:42 | evening | Records winners, return vs cost, pool vs fixed odds, running totals, learning |

GitHub's scheduled runs can start 5–30 minutes late. That's normal.

## Setup (about 15 minutes, once)

1. **Create the repo.** On github.com: **+ → New repository**, name it `toto-tracker`, choose **Public** (free Pages needs a public repo), then click **Create**.
2. **Upload the files.** Unzip `toto-tracker.zip`. On the new repo page, click **uploading an existing file**, drag in everything *inside* the `toto-tracker` folder, then click **Commit changes**.
   - Check that `.github/workflows/tracker.yml` arrived (Mac and Windows hide folders starting with a dot). If it didn't: **Add file → Create new file**, type `.github/workflows/tracker.yml` as the name, paste the contents of that file, then commit.
3. **Let the robot save results.** Go to **Settings → Actions → General → Workflow permissions**, choose **Read and write permissions**, then **Save**.
4. **Turn on the page.** Go to **Settings → Pages → Build and deployment**: Source **Deploy from a branch**, Branch **main**, folder **/docs**, then **Save**. After a minute the page is live at `https://<your-username>.github.io/toto-tracker/`.
5. **Put that link in `config.json`** (`"tracker_url"`) so messages include it. You can edit it straight on GitHub with the pencil icon.
6. **First test.** Go to **Actions → Toto tracker → Run workflow**, choose step **probe**, then **Run**. This only downloads today's raw Veikkaus data into `raw/<date>/`. If it shows green and the log lists tracks and pools, the data feed works. Then run **morning** the same way.

## Install it on your phone like an app

Open the tracker page on your phone. **Android (Chrome):** menu ⋮ → **Add to Home screen / Install app**. **iPhone (Safari):** Share → **Add to Home Screen**. It opens full-screen with its own icon and still shows the last data when you're offline.

## Optional: messages to your phone (free, Telegram)

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token it gives you.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the `"chat":{"id": ...}` number.
3. In the repo: **Settings → Secrets and variables → Actions → New repository secret**. Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

Without these, everything still runs. You just check the page instead.

## Files

- `run.py` – entry point: `python run.py morning|midday|evening|probe [--date YYYY-MM-DD]`
- `predictor/api.py` – reads the Veikkaus toto feed and saves every raw reply in `raw/`
- `predictor/model.py` – factor scores (0–10), win chances, crowd share and value edge
- `predictor/system.py` – builds the €1.50 system, adds the outsider and picks the value single
- `predictor/steps.py` – the morning, midday and evening steps
- `predictor/learn.py` – running totals and the every-7-days weight adjustment
- `docs/index.html` – tracker page (installable web app via `manifest.webmanifest`, `sw.js`, `icons/`); `docs/data/` – model, days and stats (JSON)
- `tests/make_fixture.py` – fake race day for offline testing

## Known limits (check before relying on it)

- **The Veikkaus feed is unofficial and undocumented.** Field names are read defensively, but the first live runs may need a small fix. The raw replies in `raw/` show exactly what came back.
- **Payout scale.** `model.json → rules.toto.payout_base_stake` assumes Veikkaus quotes payouts per €1 unless the feed says otherwise. Check the first winning payout against veikkaus.fi.
- **Tips, trainer form and track conditions** aren't in the feed, so they're held neutral (5/10). Driver strength is used only if the feed provides driver stats (the outsider rule reads the driver's career win share from the feed's driver-stats text).
- **Data terms.** Before selling picks or this software, check the Veikkaus and Hippos terms for commercial use of their data.
