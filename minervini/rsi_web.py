"""Mobile HTML page for the RSI oversold scanner."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from minervini.company_info import load_blurbs
from minervini.dcf import attach_dcf
from minervini.rsi import DAILY_THRESHOLD, WEEKLY_THRESHOLD
from minervini.rsi_scan import RsiReport
from minervini.taxonomy import classify_symbol


def _cards(reports: list[RsiReport]) -> list[dict]:
    cards = []
    for report in reports:
        fund = report.fundamentals
        tags = classify_symbol(report.symbol)
        cards.append(
            {
                "symbol": report.symbol,
                "price": report.price,
                "as_of": report.as_of,
                "rsi_daily": report.rsi.rsi_daily,
                "rsi_weekly": report.rsi.rsi_weekly,
                "daily_oversold": report.rsi.daily_oversold,
                "weekly_oversold": report.rsi.weekly_oversold,
                "status": report.rsi.status,
                "company": tags.get("company") or "",
                "sector": tags["sector"],
                "cap": tags["cap"],
                "trend": report.trend.summary(),
                "trend_passed": report.trend.passed,
                "rs_rank": report.trend.rs_rank,
                "fundamentals": fund.summary if fund else "",
                "earnings_growth": fund.earnings_growth if fund else None,
                "sales_growth": fund.sales_growth if fund else None,
                "leadership": bool(fund.leadership) if fund else False,
                "fund_source": fund.source if fund else "",
            }
        )
    blurbs = load_blurbs([card["symbol"] for card in cards])
    for card in cards:
        card["about"] = blurbs.get(str(card["symbol"]).upper(), "") or ""
    return attach_dcf(cards)


def build_payload(reports: list[RsiReport], note: str) -> dict:
    cards = _cards(reports)
    daily_hits = [c for c in cards if c["daily_oversold"]]
    weekly_hits = [c for c in cards if c["weekly_oversold"]]
    as_of = max((r.as_of for r in reports), default="")
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "as_of": as_of,
        "note": note,
        "thresholds": {
            "daily": DAILY_THRESHOLD,
            "weekly": WEEKLY_THRESHOLD,
        },
        "counts": {
            "daily": len(daily_hits),
            "weekly": len(weekly_hits),
            "sepa_daily": sum(1 for c in daily_hits if c["leadership"]),
            "sepa_weekly": sum(1 for c in weekly_hits if c["leadership"]),
        },
        "hits": cards,
    }


def render_html(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=True)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="theme-color" content="#0f1419" />
  <meta http-equiv="Cache-Control" content="no-cache" />
  <title>RSI Oversold Scanner</title>
  <style>
    :root {{
      --bg: #0f1419;
      --panel: #182029;
      --text: #e7eef5;
      --muted: #93a4b5;
      --line: #2a3745;
      --buy: #1f6f4a;
      --sell: #8f2f2f;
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
      grid-template-columns: repeat(2, 1fr);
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
      padding: 0.85rem 1rem 0.35rem;
    }}
    .filters button {{
      border: 1px solid var(--line);
      background: transparent;
      color: var(--muted);
      border-radius: 999px;
      padding: 0.4rem 0.75rem;
      font-size: 0.8rem;
    }}
    .filters button.active {{
      background: #1d3a2c;
      border-color: #2f6b4d;
      color: #d7ffe9;
    }}
    main {{ padding: 0.2rem 1rem 1.5rem; }}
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
    .chip.rsi {{
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      background: #8f2f2f;
      color: #ffd6d6;
    }}
    .chip.rsi.muted {{
      background: var(--chip);
      color: var(--muted);
      font-weight: 600;
    }}
    .chip.hit {{ background: #1f6f4a; color: #eafff3; font-weight: 700; }}
    .chip.trend-pass {{ background: #1f6f4a; color: #eafff3; }}
    .chip.trend-fail {{ background: var(--chip); color: var(--muted); }}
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
    <h1>RSI Oversold Scanner</h1>
    <div class="sub" id="subtitle">Loading…</div>
  </header>
  <div class="site-nav">
    <a href="./">Minervini</a>
    <a class="active" href="./rsi.html">RSI Oversold</a>
  </div>
  <div class="stats" id="stats"></div>
  <div class="filters" id="filters">
    <button type="button" class="active" data-filter="daily">Daily RSI &lt; 30</button>
    <button type="button" data-filter="weekly">Weekly RSI &lt; 35</button>
  </div>
  <main>
    <section id="hits"></section>
  </main>
  <footer>
    Educational RSI + SEPA + DCF screen. DCF is FCFE value ÷ price for operating companies (about 1.0x is fair on this model; banks and NBFCs show n/a). Lists are separate — daily and weekly are never mixed. Not investment advice.
  </footer>
  <script>
    const DATA = {data};
    const thresholds = DATA.thresholds || {{ daily: 30, weekly: 35 }};

    function money(v) {{
      return '₹' + Number(v).toLocaleString('en-IN', {{ maximumFractionDigits: 2 }});
    }}

    function pct(v) {{
      const n = Number(v) * 100;
      return (n >= 0 ? '+' : '') + n.toFixed(1) + '%';
    }}

    function escapeHtml(s) {{
      return String(s)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;');
    }}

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

    function hitCard(item, filter) {{
      const dailyHot = !!item.daily_oversold;
      const weeklyHot = !!item.weekly_oversold;
      const badge = filter === 'daily'
        ? `<span class="chip hit">Daily &lt; ${{thresholds.daily}}</span>`
        : `<span class="chip hit">Weekly &lt; ${{thresholds.weekly}}</span>`;
      const trendChip = item.trend_passed
        ? '<span class="chip trend-pass">Stage 2 pass</span>'
        : '<span class="chip trend-fail">Stage 2 fail</span>';
      const company = item.company
        ? `<div class="company">${{escapeHtml(item.company)}}</div>`
        : '';
      const about = item.about
        ? `<div class="about">${{escapeHtml(item.about)}}</div>`
        : '';
      return `
        <article class="card">
          <div class="row">
            <div class="sym">${{escapeHtml(item.symbol)}}</div>
            <div class="px">${{money(item.price)}}</div>
          </div>
          ${{company}}
          ${{about}}
          <div class="chips">
            ${{categoryChips(item)}}
            ${{dcfChip(item)}}
            ${{badge}}
            <span class="chip rsi ${{dailyHot ? '' : 'muted'}}">Daily RSI ${{Number(item.rsi_daily).toFixed(1)}}</span>
            <span class="chip rsi ${{weeklyHot ? '' : 'muted'}}">Weekly RSI ${{Number(item.rsi_weekly).toFixed(1)}}</span>
            ${{trendChip}}
          </div>
          <div class="meta">${{escapeHtml(item.status || '')}}</div>
          <div class="meta">${{escapeHtml(item.trend || '')}}</div>
          ${{fundBlock(item)}}
        </article>`;
    }}

    function renderHits(filter) {{
      const all = DATA.hits || [];
      const items = all
        .filter(item => filter === 'daily' ? item.daily_oversold : item.weekly_oversold)
        .sort((a, b) => {{
          const key = filter === 'daily' ? 'rsi_daily' : 'rsi_weekly';
          return Number(a[key]) - Number(b[key]);
        }});
      const root = document.getElementById('hits');
      if (!items.length) {{
        root.innerHTML = filter === 'daily'
          ? `<div class="empty">No names with daily RSI under ${{thresholds.daily}} today.</div>`
          : `<div class="empty">No names with weekly RSI under ${{thresholds.weekly}} today.</div>`;
        return;
      }}
      root.innerHTML = items.map(item => hitCard(item, filter)).join('');
    }}

    document.getElementById('subtitle').textContent =
      `As of ${{DATA.as_of || '—'}} · updated ${{DATA.generated_at || ''}}`;

    const counts = DATA.counts || {{}};
    document.getElementById('stats').innerHTML = `
      <div class="stat"><b>${{counts.daily || 0}}</b><span>Daily RSI &lt; ${{thresholds.daily}}</span></div>
      <div class="stat"><b>${{counts.weekly || 0}}</b><span>Weekly RSI &lt; ${{thresholds.weekly}}</span></div>`;

    let filter = 'daily';
    renderHits(filter);
    document.querySelectorAll('#filters button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('#filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        filter = btn.dataset.filter;
        renderHits(filter);
      }});
    }});
  </script>
</body>
</html>
"""


def write_rsi_site(reports: list[RsiReport], note: str, out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    payload = build_payload(reports, note)
    (out / "rsi_data.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    path = out / "rsi.html"
    path.write_text(render_html(payload), encoding="utf-8")
    return path
