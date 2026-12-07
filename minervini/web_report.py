"""Mobile-friendly HTML report for GitHub Pages."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

from minervini.report import StockReport, _is_buy, _is_excluded_buy, classify, classify_sell


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _money(value: float) -> str:
    return f"₹{value:,.2f}"


def load_buy_history(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if isinstance(raw, dict) and isinstance(raw.get("buys"), dict):
        raw = raw["buys"]
    history: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return history
    for symbol, value in raw.items():
        key = str(symbol).upper()
        if isinstance(value, str):
            history[key] = {"first_suggested": value, "last_suggested": value}
        elif isinstance(value, dict) and value.get("first_suggested"):
            history[key] = {
                "first_suggested": str(value["first_suggested"]),
                "last_suggested": str(value.get("last_suggested") or value["first_suggested"]),
            }
    return history


def update_buy_history(
    history: dict[str, dict],
    buy_symbols: list[str],
    as_of: str,
) -> dict[str, dict]:
    updated = {key: dict(value) for key, value in history.items()}
    for symbol in buy_symbols:
        key = symbol.upper()
        if key in updated and updated[key].get("first_suggested"):
            updated[key]["last_suggested"] = as_of
        else:
            updated[key] = {"first_suggested": as_of, "last_suggested": as_of}
    return updated


def save_buy_history(path: Path, history: dict[str, dict], as_of: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_as_of": as_of,
        "buys": {
            symbol: {
                "first_suggested": meta["first_suggested"],
                "last_suggested": meta.get("last_suggested", meta["first_suggested"]),
            }
            for symbol, meta in sorted(history.items())
        },
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _buy_cards(reports: list[StockReport], history: dict[str, dict] | None = None) -> list[dict]:
    history = history or {}
    cards = []
    for report in reports:
        if not _is_buy(report) or report.setup is None:
            continue
        setup = report.setup
        prior = history.get(report.symbol.upper(), {})
        suggested_on = prior.get("first_suggested") or report.as_of
        cards.append(
            {
                "symbol": report.symbol,
                "price": report.price,
                "as_of": report.as_of,
                "suggested_on": suggested_on,
                "primary": setup.primary,
                "footprint": setup.footprint,
                "pivot": setup.pivot,
                "pct_from_pivot": setup.pct_from_pivot,
                "status": setup.status,
                "volume": setup.volume_note,
                "actionable": setup.actionable,
                "trend": report.trend.summary(),
                "rs_rank": report.trend.rs_rank,
                "details": setup.details[:6],
                "fundamentals": report.fundamentals.summary if report.fundamentals else "",
                "sentence": classify(report),
            }
        )
    cards.sort(key=lambda item: (not item["actionable"], item["symbol"]))
    return cards


def _sell_cards(reports: list[StockReport]) -> list[dict]:
    cards = []
    urgency_rank = {"sell": 0, "trim": 1, "tighten": 2}
    for report in reports:
        if report.sell is None or not report.sell.labels:
            continue
        sell = report.sell
        cards.append(
            {
                "symbol": report.symbol,
                "price": report.price,
                "as_of": report.as_of,
                "primary": sell.primary,
                "labels": sell.labels,
                "urgency": sell.urgency,
                "status": sell.status,
                "trend": report.trend.summary(),
                "details": sell.details[:6],
                "sentence": classify_sell(report),
            }
        )
    cards.sort(key=lambda item: (urgency_rank.get(item["urgency"], 9), item["symbol"]))
    return cards


def build_payload(
    reports: list[StockReport],
    note: str,
    history: dict[str, dict] | None = None,
) -> dict:
    as_of = max((r.as_of for r in reports), default="")
    history = history or {}
    buys = _buy_cards(reports, history=history)
    sells = _sell_cards(reports)
    excluded = [r.symbol for r in reports if _is_excluded_buy(r)]
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "as_of": as_of,
        "note": note,
        "counts": {
            "symbols": len(reports),
            "buys": len(buys),
            "sells": len(sells),
            "excluded_buys": len(excluded),
        },
        "buys": buys,
        "sells": sells,
        "excluded_buys": excluded,
    }


def render_html(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=True)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="theme-color" content="#0f1419" />
  <title>Minervini Scanner</title>
  <style>
    :root {{
      --bg: #0f1419;
      --panel: #182029;
      --text: #e7eef5;
      --muted: #93a4b5;
      --line: #2a3745;
      --buy: #1f6f4a;
      --sell: #8f2f2f;
      --trim: #8a5a12;
      --tighten: #245b8a;
      --chip: #243140;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }}
    header {{
      padding: 1.1rem 1rem 0.8rem;
      border-bottom: 1px solid var(--line);
      position: sticky;
      top: 0;
      background: rgba(15,20,25,0.96);
      backdrop-filter: blur(8px);
      z-index: 5;
    }}
    h1 {{ margin: 0; font-size: 1.25rem; font-weight: 650; }}
    .sub {{ color: var(--muted); font-size: 0.86rem; margin-top: 0.25rem; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 0.55rem;
      padding: 0.85rem 1rem 0;
    }}
    .stat {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 0.7rem 0.65rem;
      text-align: center;
    }}
    .stat b {{ display: block; font-size: 1.25rem; }}
    .stat span {{ color: var(--muted); font-size: 0.75rem; }}
    nav {{
      display: flex;
      gap: 0.5rem;
      padding: 0.85rem 1rem;
      position: sticky;
      top: 4.5rem;
      background: var(--bg);
      z-index: 4;
    }}
    nav button {{
      flex: 1;
      border: 1px solid var(--line);
      background: var(--panel);
      color: var(--text);
      border-radius: 999px;
      padding: 0.65rem 0.4rem;
      font-size: 0.92rem;
    }}
    nav button.active {{ background: #24384d; border-color: #3b5873; }}
    main {{ padding: 0 1rem 2.5rem; }}
    section {{ display: none; }}
    section.active {{ display: block; }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 0.9rem;
      margin: 0.7rem 0;
    }}
    .row {{
      display: flex;
      justify-content: space-between;
      gap: 0.75rem;
      align-items: baseline;
    }}
    .sym {{ font-size: 1.08rem; font-weight: 700; letter-spacing: 0.02em; }}
    .sym-wrap {{ display: flex; flex-wrap: wrap; gap: 0.45rem; align-items: center; }}
    .px {{ color: var(--muted); font-variant-numeric: tabular-nums; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.55rem 0; }}
    .chip {{
      background: var(--chip);
      border-radius: 999px;
      padding: 0.2rem 0.55rem;
      font-size: 0.75rem;
      color: var(--muted);
    }}
    .chip.buy {{ background: color-mix(in srgb, var(--buy) 35%, var(--panel)); color: #d7ffe9; }}
    .chip.sell {{ background: color-mix(in srgb, var(--sell) 40%, var(--panel)); color: #ffd6d6; }}
    .chip.trim {{ background: color-mix(in srgb, var(--trim) 40%, var(--panel)); color: #ffe4b8; }}
    .chip.tighten {{ background: color-mix(in srgb, var(--tighten) 40%, var(--panel)); color: #d4ecff; }}
    .chip.date {{
      background: #2b3f55;
      color: #dcefff;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
    }}
    .meta {{ color: var(--muted); font-size: 0.86rem; margin: 0.2rem 0; }}
    .details {{ margin: 0.55rem 0 0; padding-left: 1.05rem; color: var(--muted); font-size: 0.84rem; }}
    .empty {{ color: var(--muted); padding: 1.2rem 0.2rem; }}
    footer {{
      color: var(--muted);
      font-size: 0.78rem;
      padding: 0 1rem 2rem;
    }}
  </style>
</head>
<body>
  <header>
    <h1>Minervini Scanner</h1>
    <div class="sub" id="subtitle">Loading…</div>
  </header>
  <div class="stats" id="stats"></div>
  <nav>
    <button type="button" class="active" data-tab="buys">Buys</button>
    <button type="button" data-tab="sells">Sells</button>
    <button type="button" data-tab="about">About</button>
  </nav>
  <main>
    <section id="buys" class="active"></section>
    <section id="sells"></section>
    <section id="about"></section>
  </main>
  <footer>
    Educational scan of published Minervini entry/exit criteria. Not investment advice.
  </footer>
  <script>
    const DATA = {data};

    function money(v) {{
      return '₹' + Number(v).toLocaleString('en-IN', {{ maximumFractionDigits: 2 }});
    }}

    function pct(v) {{
      const n = Number(v) * 100;
      return (n >= 0 ? '+' : '') + n.toFixed(1) + '%';
    }}

    function formatDate(value) {{
      if (!value) return '';
      const parts = String(value).slice(0, 10).split('-');
      if (parts.length !== 3) return String(value);
      const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
      const month = months[Number(parts[1]) - 1] || parts[1];
      return `${{Number(parts[2])}} ${{month}} ${{parts[0]}}`;
    }}

    function buyCard(item) {{
      const details = (item.details || []).map(d => `<li>${{escapeHtml(d)}}</li>`).join('');
      const suggested = formatDate(item.suggested_on || item.as_of || '');
      return `
        <article class="card">
          <div class="row">
            <div class="sym-wrap">
              <div class="sym">${{escapeHtml(item.symbol)}}</div>
              <span class="chip date">Buy since ${{escapeHtml(suggested)}}</span>
            </div>
            <div class="px">${{money(item.price)}}</div>
          </div>
          <div class="chips">
            <span class="chip buy">${{escapeHtml(item.primary)}}</span>
            <span class="chip">${{escapeHtml(item.footprint || '')}}</span>
            <span class="chip">${{item.actionable ? 'pivot ready' : 'watch'}}</span>
          </div>
          <div class="meta">Pivot ${{money(item.pivot)}} · ${{pct(item.pct_from_pivot)}} · ${{escapeHtml(item.trend)}}</div>
          <div class="meta">${{escapeHtml(item.status || '')}}</div>
          <div class="meta">${{escapeHtml(item.volume || '')}}</div>
          ${{item.fundamentals ? `<div class="meta">${{escapeHtml(item.fundamentals)}}</div>` : ''}}
          ${{details ? `<ul class="details">${{details}}</ul>` : ''}}
        </article>`;
    }}

    function sellCard(item) {{
      const details = (item.details || []).map(d => `<li>${{escapeHtml(d)}}</li>`).join('');
      const urgency = item.urgency || 'sell';
      return `
        <article class="card">
          <div class="row">
            <div class="sym">${{escapeHtml(item.symbol)}}</div>
            <div class="px">${{money(item.price)}}</div>
          </div>
          <div class="chips">
            <span class="chip ${{urgency}}">${{escapeHtml(urgency)}}</span>
            <span class="chip sell">${{escapeHtml(item.primary)}}</span>
          </div>
          <div class="meta">${{escapeHtml((item.labels || []).join(', '))}}</div>
          <div class="meta">${{escapeHtml(item.status || '')}}</div>
          <div class="meta">${{escapeHtml(item.trend || '')}}</div>
          ${{details ? `<ul class="details">${{details}}</ul>` : ''}}
        </article>`;
    }}

    function escapeHtml(s) {{
      return String(s)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;');
    }}

    document.getElementById('subtitle').textContent =
      `As of ${{DATA.as_of || '—'}} · updated ${{DATA.generated_at || ''}}`;

    document.getElementById('stats').innerHTML = `
      <div class="stat"><b>${{DATA.counts.buys}}</b><span>Buys</span></div>
      <div class="stat"><b>${{DATA.counts.sells}}</b><span>Sells</span></div>
      <div class="stat"><b>${{DATA.counts.symbols}}</b><span>Scanned</span></div>`;

    const buys = document.getElementById('buys');
    buys.innerHTML = DATA.buys.length
      ? DATA.buys.map(buyCard).join('')
      : '<div class="empty">No buy setups today.</div>';

    const sells = document.getElementById('sells');
    sells.innerHTML = DATA.sells.length
      ? DATA.sells.map(sellCard).join('')
      : '<div class="empty">No sell setups today.</div>';

    document.getElementById('about').innerHTML = `
      <article class="card">
        <div class="meta">${{escapeHtml(DATA.note || '')}}</div>
        <div class="meta" style="margin-top:0.7rem">
          Buy setups need Stage 2 + a finished pattern. Sell setups cover climax tops,
          failed breakouts, 50-day breaks, fresh Stage 3/4 damage, trailing give-backs,
          and late-stage bases.
        </div>
        <div class="meta">Runs automatically on trading days after the NSE close. Open this page on your phone anytime.</div>
      </article>`;

    document.querySelectorAll('nav button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('main section').forEach(s => s.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).classList.add('active');
      }});
    }});
  </script>
</body>
</html>
"""


def write_site(
    reports: list[StockReport],
    note: str,
    out_dir: str | Path,
    history_path: str | Path | None = None,
) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    hist_file = Path(history_path) if history_path else out / "buy_history.json"
    as_of = max((r.as_of for r in reports), default="")
    history = load_buy_history(hist_file)
    current_buys = [r.symbol for r in reports if _is_buy(r)]
    history = update_buy_history(history, current_buys, as_of or datetime.now().date().isoformat())
    payload = build_payload(reports, note, history=history)
    save_buy_history(hist_file, history, as_of or datetime.now().date().isoformat())
    (out / "data.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (out / "index.html").write_text(render_html(payload), encoding="utf-8")
    return out / "index.html"
