# Mark Minervini Strategies Scanner

Educational scanner for published Minervini **buy** and **sell** setups on Nifty 1000 (Angel One daily candles; includes mid/small/micro caps) and US lists (Yahoo). Also includes a separate RSI oversold page.

Not investment advice.

## Local run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scan.py --file nifty1000.txt --source angel --only-setups
python publish_site.py --file nifty1000.txt --source angel
```

Angel login can come from:

- GitHub Actions Secrets, or
- `/Users/.../OI with stocks/.env`, or
- a project-local `.env`

Required keys: `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET`.

## Mobile web page (GitHub Pages)

A GitHub Action runs **Mon–Fri at 3:45 pm IST**, scans Nifty 1000, and publishes a phone-friendly page.

1. Add the four Angel secrets in the repo settings.
2. Enable **Settings → Pages → Deploy from a branch → `main` / `docs`**.
3. Open the Pages URL on your phone (add to Home Screen).
4. Optional: **Actions → Daily Minervini scan → Run workflow** for a manual refresh.

The Action writes `docs/index.html`, `docs/data.json`, and `docs/latest.csv`, then commits them to `main`. That is enough for branch-based Pages; no `pages:write` deploy step is required.

Candle history is cached between runs so Angel rate limits are less painful.
