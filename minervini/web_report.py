"""Mobile-friendly HTML report for GitHub Pages."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

from minervini.company_info import load_blurbs
from minervini.dcf import attach_dcf
from minervini.report import StockReport, _is_buy, _is_excluded_buy, classify, classify_sell
from minervini.taxonomy import classify_symbol


def _attach_about(cards: list[dict]) -> list[dict]:
    if not cards:
        return cards
    blurbs = load_blurbs([card["symbol"] for card in cards])
    for card in cards:
        card["about"] = blurbs.get(str(card["symbol"]).upper(), "") or ""
    return cards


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


def _buy_signal(pct_from_pivot: float, status: str, actionable: bool) -> str:
    """Classify how close the name is to a Minervini pivot buy."""
    text = (status or "").lower()
    if pct_from_pivot > 0.05:
        return "extended"
    if pct_from_pivot > 0:
        if "volume is expanding" in text or "buy zone" in text:
            return "breakout"
        return "through"
    if actionable and pct_from_pivot >= -0.08:
        return "setup"
    return "watch"


_SIGNAL_RANK = {"breakout": 0, "through": 1, "setup": 2, "watch": 3, "extended": 4}


def _buy_cards(reports: list[StockReport], history: dict[str, dict] | None = None) -> list[dict]:
    history = history or {}
    cards = []
    for report in reports:
        if not _is_buy(report) or report.setup is None:
            continue
        setup = report.setup
        prior = history.get(report.symbol.upper(), {})
        suggested_on = prior.get("first_suggested") or report.as_of
        signal = _buy_signal(setup.pct_from_pivot, setup.status, setup.actionable)
        tags = classify_symbol(report.symbol)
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
                "signal": signal,
                "company": tags.get("company") or "",
                "sector": tags["sector"],
                "cap": tags["cap"],
                "trend": report.trend.summary(),
                "rs_rank": report.trend.rs_rank,
                "details": setup.details[:6],
                "fundamentals": report.fundamentals.summary if report.fundamentals else "",
                "earnings_growth": report.fundamentals.earnings_growth if report.fundamentals else None,
                "sales_growth": report.fundamentals.sales_growth if report.fundamentals else None,
                "leadership": bool(report.fundamentals.leadership) if report.fundamentals else False,
                "fund_source": report.fundamentals.source if report.fundamentals else "",
                "sentence": classify(report),
            }
        )
    cards.sort(key=lambda item: (_SIGNAL_RANK.get(item["signal"], 9), item["symbol"]))
    return cards


def _sell_cards(reports: list[StockReport]) -> list[dict]:
    cards = []
    urgency_rank = {"sell": 0, "trim": 1, "tighten": 2}
    for report in reports:
        if report.sell is None or not report.sell.labels:
            continue
        sell = report.sell
        fund = report.fundamentals
        tags = classify_symbol(report.symbol)
        cards.append(
            {
                "symbol": report.symbol,
                "price": report.price,
                "as_of": report.as_of,
                "primary": sell.primary,
                "labels": sell.labels,
                "urgency": sell.urgency,
                "status": sell.status,
                "company": tags.get("company") or "",
                "sector": tags["sector"],
                "cap": tags["cap"],
                "trend": report.trend.summary(),
                "details": sell.details[:6],
                "fundamentals": fund.summary if fund else "",
                "earnings_growth": fund.earnings_growth if fund else None,
                "sales_growth": fund.sales_growth if fund else None,
                "leadership": bool(fund.leadership) if fund else False,
                "fund_source": fund.source if fund else "",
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
    buys = attach_dcf(_attach_about(_buy_cards(reports, history=history)))
    sells = attach_dcf(_attach_about(_sell_cards(reports)))
    excluded = [r.symbol for r in reports if _is_excluded_buy(r)]
    breakouts = sum(1 for b in buys if b["signal"] == "breakout")
    setups = sum(1 for b in buys if b["signal"] == "setup")
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "as_of": as_of,
        "note": note,
        "counts": {
            "symbols": len(reports),
            "buys": len(buys),
            "breakouts": breakouts,
            "setups": setups,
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
    .site-nav {{
      display: flex;
      gap: 0.45rem;
      padding: 0.65rem 1rem 0;
      flex-wrap: wrap;
    }}
    .site-nav a {{
      text-decoration: none;
      border: 1px solid var(--line);
      color: var(--muted);
      border-radius: 999px;
      padding: 0.35rem 0.75rem;
      font-size: 0.8rem;
    }}
    .site-nav a.active {{
      background: #1d3a2c;
      border-color: #2f6b4d;
      color: #d7ffe9;
    }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 0.55rem;
      padding: 0.85rem 1rem 0;
    }}
    .stat {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 0.7rem 0.45rem;
      text-align: center;
    }}
    .stat b {{ display: block; font-size: 1.15rem; }}
    .stat span {{ color: var(--muted); font-size: 0.7rem; }}
    .filters {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      padding: 0 1rem 0.35rem;
    }}
    .filters button {{
      border: 1px solid var(--line);
      background: transparent;
      color: var(--muted);
      border-radius: 999px;
      padding: 0.35rem 0.7rem;
      font-size: 0.78rem;
    }}
    .filters button.active {{
      background: #1d3a2c;
      border-color: #2f6b4d;
      color: #d7ffe9;
    }}
    .section-label {{
      color: var(--muted);
      font-size: 0.78rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin: 0.85rem 0 0.25rem;
    }}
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
    .company {{
      color: var(--text);
      font-size: 0.86rem;
      margin: 0.25rem 0 0.1rem;
      font-weight: 560;
    }}
    .about {{
      color: var(--muted);
      font-size: 0.82rem;
      margin: 0 0 0.35rem;
      line-height: 1.35;
    }}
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
    .chip.breakout {{ background: #1f6f4a; color: #eafff3; font-weight: 700; }}
    .chip.through {{ background: #3d5a2e; color: #e5ffcf; }}
    .chip.setup {{ background: #2b3f55; color: #dcefff; }}
    .chip.extended {{ background: #5a3a12; color: #ffe4b8; }}
    .chip.watch {{ background: var(--chip); color: var(--muted); }}
    .chip.date {{
      background: #2b3f55;
      color: #dcefff;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
    }}
    .chip.eps, .chip.sales {{
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      font-size: 0.8rem;
    }}
    .chip.eps.up, .chip.sales.up {{ background: #1f6f4a; color: #eafff3; }}
    .chip.eps.down, .chip.sales.down {{ background: #8f2f2f; color: #ffd6d6; }}
    .chip.eps.na, .chip.sales.na {{ background: var(--chip); color: var(--muted); }}
    .chip.sepa-pass {{ background: #1f6f4a; color: #eafff3; font-weight: 700; }}
    .chip.sepa-fail {{ background: #5a3a12; color: #ffe4b8; font-weight: 700; }}
    .chip.dcf-rich {{ background: #1f6f4a; color: #eafff3; font-weight: 700; }}
    .chip.dcf-fair {{ background: #2b3f55; color: #dcefff; font-weight: 700; }}
    .chip.dcf-poor {{ background: #8f2f2f; color: #ffd6d6; font-weight: 700; }}
    .chip.dcf-na {{ background: var(--chip); color: var(--muted); }}
    .chip.sector {{ background: #2b3f55; color: #dcefff; font-weight: 600; }}
    .chip.cap-large {{ background: #245b8a; color: #d4ecff; font-weight: 700; }}
    .chip.cap-mid {{ background: #3d5a2e; color: #e5ffcf; font-weight: 700; }}
    .chip.cap-small {{ background: #5a3a12; color: #ffe4b8; font-weight: 700; }}
    .chip.cap-micro {{ background: #4a2f55; color: #f0d9ff; font-weight: 700; }}
    .chip.cap-other {{ background: var(--chip); color: var(--muted); font-weight: 600; }}
    .fund-box {{
      margin-top: 0.55rem;
      padding: 0.55rem 0.65rem;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: #141c24;
    }}
    .fund-box .fund-title {{
      font-size: 0.72rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 0.35rem;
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
  <div class="site-nav">
    <a class="active" href="./">Minervini</a>
    <a href="./rsi.html">RSI Oversold</a>
  </div>
  <div class="stats" id="stats"></div>
  <nav>
    <button type="button" class="active" data-tab="buys">Buys</button>
    <button type="button" data-tab="sells">Sells</button>
    <button type="button" data-tab="about">About</button>
  </nav>
  <div class="filters" id="buy-filters" hidden>
    <button type="button" class="active" data-filter="breakout">Through pivot + vol</button>
    <button type="button" data-filter="setup">Under pivot</button>
    <button type="button" data-filter="all">All buys</button>
  </div>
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

    const SIGNAL_LABEL = {{
      breakout: 'breakout + vol',
      through: 'through pivot',
      setup: 'under pivot',
      extended: 'extended',
      watch: 'watch',
    }};

    function growthChip(label, value, kind) {{
      if (value === null || value === undefined || value === '') {{
        return `<span class="chip ${{kind}} na">${{label}} n/a</span>`;
      }}
      const n = Number(value);
      const cls = n >= 0 ? 'up' : 'down';
      return `<span class="chip ${{kind}} ${{cls}}">${{label}} ${{pct(n)}}</span>`;
    }}

    function capClass(cap) {{
      const value = String(cap || '').toLowerCase();
      if (value.includes('large')) return 'cap-large';
      if (value.includes('mid')) return 'cap-mid';
      if (value.includes('small')) return 'cap-small';
      if (value.includes('micro')) return 'cap-micro';
      return 'cap-other';
    }}

    function categoryChips(item) {{
      const sector = item.sector ? `<span class="chip sector">${{escapeHtml(item.sector)}}</span>` : '';
      const cap = item.cap
        ? `<span class="chip ${{capClass(item.cap)}}">${{escapeHtml(item.cap)}}</span>`
        : '';
      return sector + cap;
    }}

    function dcfChip(item) {{
      if (item.dcf_multiple == null || item.dcf_multiple === '') {{
        return '<span class="chip dcf-na">DCF n/a</span>';
      }}
      const n = Number(item.dcf_multiple);
      const cls = n >= 1.3 ? 'dcf-rich' : (n >= 0.9 ? 'dcf-fair' : 'dcf-poor');
      const label = item.dcf_label || (n >= 10 ? n.toFixed(0) + 'x' : n.toFixed(1) + 'x');
      return `<span class="chip ${{cls}}">DCF ${{escapeHtml(label)}}</span>`;
    }}

    function dcfLine(item) {{
      if (item.dcf_multiple == null) {{
        return item.dcf_note ? `<div class="meta">${{escapeHtml(item.dcf_note)}}</div>` : '';
      }}
      const iv = item.dcf_intrinsic != null ? money(item.dcf_intrinsic) : 'n/a';
      return `<div class="meta">DCF intrinsic ${{iv}} vs price ${{money(item.price)}}. ${{escapeHtml(item.dcf_note || '')}}</div>`;
    }}

    function fundBlock(item) {{
      const hasAny = item.fundamentals || item.earnings_growth != null || item.sales_growth != null || item.dcf_multiple != null || item.dcf_note;
      if (!hasAny) return '';
      const sepa = item.leadership
        ? '<span class="chip sepa-pass">SEPA pass</span>'
        : '<span class="chip sepa-fail">SEPA weak</span>';
      const source = item.fund_source ? `<span class="chip">${{escapeHtml(item.fund_source)}}</span>` : '';
      return `
        <div class="fund-box">
          <div class="fund-title">SEPA + DCF</div>
          <div class="chips">
            ${{growthChip('EPS', item.earnings_growth, 'eps')}}
            ${{growthChip('Sales', item.sales_growth, 'sales')}}
            ${{sepa}}
            ${{dcfChip(item)}}
            ${{source}}
          </div>
          ${{dcfLine(item)}}
          ${{item.fundamentals ? `<div class="meta" style="margin-top:0.4rem">${{escapeHtml(item.fundamentals)}}</div>` : ''}}
        </div>`;
    }}

    function companyLine(item) {{
      const name = item.company
        ? `<div class="company">${{escapeHtml(item.company)}}</div>`
        : '';
      const about = item.about
        ? `<div class="about">${{escapeHtml(item.about)}}</div>`
        : '';
      return name + about;
    }}

    function buyCard(item) {{
      const details = (item.details || []).map(d => `<li>${{escapeHtml(d)}}</li>`).join('');
      const suggested = formatDate(item.suggested_on || item.as_of || '');
      const signal = item.signal || (item.actionable ? 'setup' : 'watch');
      return `
        <article class="card">
          <div class="row">
            <div class="sym-wrap">
              <div class="sym">${{escapeHtml(item.symbol)}}</div>
              <span class="chip date">Buy since ${{escapeHtml(suggested)}}</span>
            </div>
            <div class="px">${{money(item.price)}}</div>
          </div>
          ${{companyLine(item)}}
          <div class="chips">
            ${{categoryChips(item)}}
            ${{dcfChip(item)}}
            <span class="chip ${{signal}}">${{SIGNAL_LABEL[signal] || signal}}</span>
            <span class="chip buy">${{escapeHtml(item.primary)}}</span>
            <span class="chip">${{escapeHtml(item.footprint || '')}}</span>
          </div>
          <div class="meta">Pivot ${{money(item.pivot)}} · ${{pct(item.pct_from_pivot)}} · ${{escapeHtml(item.trend)}}</div>
          <div class="meta">${{escapeHtml(item.status || '')}}</div>
          <div class="meta">${{escapeHtml(item.volume || '')}}</div>
          ${{fundBlock(item)}}
          ${{details ? `<ul class="details">${{details}}</ul>` : ''}}
        </article>`;
    }}

    function matchesBuyFilter(item, filter) {{
      const signal = item.signal || (item.actionable ? 'setup' : 'watch');
      if (filter === 'all') return true;
      if (filter === 'breakout') return signal === 'breakout' || signal === 'through';
      if (filter === 'setup') return signal === 'setup';
      return signal === filter;
    }}

    function renderBuys(filter) {{
      const buys = document.getElementById('buys');
      const items = (DATA.buys || []).filter(item => matchesBuyFilter(item, filter));
      if (!items.length) {{
        const empty = filter === 'breakout'
          ? 'No names through the pivot with volume today. Check Under pivot for setups waiting on the break.'
          : 'No buy setups in this filter today.';
        buys.innerHTML = `<div class="empty">${{empty}}</div>`;
        return;
      }}
      const breakouts = items.filter(i => (i.signal || '') === 'breakout' || (i.signal || '') === 'through');
      const setups = items.filter(i => (i.signal || '') === 'setup');
      const other = items.filter(i => !['breakout', 'through', 'setup'].includes(i.signal || ''));
      let html = '';
      if (filter === 'all' || filter === 'breakout') {{
        if (breakouts.length) {{
          html += `<div class="section-label">Through the pivot</div>`;
          html += breakouts.map(buyCard).join('');
        }}
      }}
      if (filter === 'all' || filter === 'setup') {{
        if (setups.length) {{
          html += `<div class="section-label">Under the pivot (waiting on break)</div>`;
          html += setups.map(buyCard).join('');
        }}
      }}
      if (filter === 'all' && other.length) {{
        html += `<div class="section-label">Extended / watch</div>`;
        html += other.map(buyCard).join('');
      }}
      if (!html) html = items.map(buyCard).join('');
      buys.innerHTML = html;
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
          ${{companyLine(item)}}
          <div class="chips">
            ${{categoryChips(item)}}
            ${{dcfChip(item)}}
            <span class="chip ${{urgency}}">${{escapeHtml(urgency)}}</span>
            <span class="chip sell">${{escapeHtml(item.primary)}}</span>
          </div>
          <div class="meta">${{escapeHtml((item.labels || []).join(', '))}}</div>
          <div class="meta">${{escapeHtml(item.status || '')}}</div>
          <div class="meta">${{escapeHtml(item.trend || '')}}</div>
          ${{fundBlock(item)}}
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

    const counts = DATA.counts || {{}};
    document.getElementById('stats').innerHTML = `
      <div class="stat"><b>${{counts.breakouts || 0}}</b><span>Breakouts</span></div>
      <div class="stat"><b>${{counts.setups || 0}}</b><span>Under pivot</span></div>
      <div class="stat"><b>${{counts.sells || 0}}</b><span>Sells</span></div>
      <div class="stat"><b>${{counts.symbols || 0}}</b><span>Scanned</span></div>`;

    const buyFilters = document.getElementById('buy-filters');
    let buyFilter = 'breakout';
    buyFilters.hidden = false;
    renderBuys(buyFilter);

    buyFilters.querySelectorAll('button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        buyFilters.querySelectorAll('button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        buyFilter = btn.dataset.filter;
        renderBuys(buyFilter);
      }});
    }});

    const sells = document.getElementById('sells');
    sells.innerHTML = DATA.sells.length
      ? DATA.sells.map(sellCard).join('')
      : '<div class="empty">No sell setups today.</div>';

    document.getElementById('about').innerHTML = `
      <article class="card">
        <div class="meta">${{escapeHtml(DATA.note || '')}}</div>
        <div class="meta" style="margin-top:0.7rem">
          <b>Breakout + vol</b> means price cleared the pivot with expanding volume — that is the Minervini buy zone.
          <b>Under pivot</b> means the pattern is ready; wait for the break.
          India fundamentals use NSE Integrated Filing XBRL for quarterly earnings and sales YoY
          (SEPA looks for roughly 25%+ earnings with 20%+ sales confirming).
          DCF is an FCFE model for operating companies: 3-year average free cash flow, growth capped at 15%,
          12% cost of equity, cash added, debt not subtracted because cash flow is already after interest.
          Banks, NBFCs, and insurers show DCF n/a. The chip is model value ÷ price — about 1.0x is fair on
          this model, 2.0x is twice the market price, 0.7x is 70% of it. Educational only.
          Sell setups cover climax tops, failed breakouts, 50-day breaks, fresh Stage 3/4 damage,
          trailing give-backs, and late-stage bases.
        </div>
        <div class="meta">Runs automatically on trading days after the NSE close. Open this page on your phone anytime.</div>
      </article>`;

    document.querySelectorAll('nav button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('main section').forEach(s => s.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).classList.add('active');
        buyFilters.hidden = btn.dataset.tab !== 'buys';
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
