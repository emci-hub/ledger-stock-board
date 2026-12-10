/* "Every stock we watch" on /signals (dial CROWD_SIGNAL_TICKERS; API /api/signals/tickers). Owner-only, paper only.
   Shows only what the API returns: a missing number prints "unknown", never a guess. SAMPLE data is tagged. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("stocks");
  if (!root) return;
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const GL = window.GLOSSARY;
  const T = (k, shown) => GL.term(k, shown);
  const UNK = "unknown";
  const num = (v) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const pct = (v, d = 0) => (num(v) == null ? UNK : `${num(v).toFixed(d)}%`);
  const signed = (v, d = 1) => (num(v) == null ? UNK : `${num(v) > 0 ? "+" : num(v) < 0 ? "−" : ""}${Math.abs(num(v)).toFixed(d)}%`);
  const tone = (v) => (num(v) == null ? "" : num(v) > 0 ? "ui-gain" : num(v) < 0 ? "ui-loss" : "");
  const BUCKET = { dte_7_14: "7–14 days", dte_30_45: "30–45 days" };
  const NAMES = {
    cp_volume_breakout: "Volume breakout", cp_near_52w_high: "Near 52-week high", cp_capitulation: "Panic dip in an uptrend",
    cp_post_earnings_drift: "After-earnings drift", cp_pre_earnings_runup: "Pre-earnings run-up",
    cp_iv_spread: "Option buyers lean (IV spread)", cp_put_call_extreme: "Put/call fear extreme",
    cp_near_52w_low: "Near 52-week low", cp_trend_break: "Long trend break", cp_news_shock: "Shock move + SEC filing",
    em_trend_continuation: "Trend continuation", cp_earnings_vol: "Earnings: big move either way",
  };
  const name = (s) => esc(NAMES[s] || (window.SignalCards && window.SignalCards.stratName(s)) || s);
  const STATUS = {
    signal: ["🎯", "Signal today", "is-call"], sat_out: ["😴", "Sat out", ""], data_problem: ["⚠", "No option data", "is-warn"],
    unknown: ["·", "Not reported", ""], not_checked: ["·", "Not checked", ""],
  };
  const TAG = `<span class="ui-pill is-warn" title="Made-up preview data, not real results">🧪 SAMPLE</span>`;
  const params = new URLSearchParams(location.search);
  const qs = ["sample", "look"].filter((k) => params.has(k)).map((k) => `${k}=${encodeURIComponent(params.get(k))}`).join("&");
  const api = (p) => (qs ? `${p}?${qs}` : p);
  let data = null;
  let filter = "all";
  let open = (location.hash.match(/stock=([A-Z0-9.\-]+)/i) || [])[1] || null;

  function statusPill(r) {
    const [ico, label, cls] = STATUS[r.status] || STATUS.unknown;
    const pick = r.status === "signal" && r.picked ? ` · ${esc(r.picked.call)}` : r.status === "signal" ? " · not picked" : "";
    return `<span class="ui-pill ${cls}">${ico} ${r.status === "signal" && r.picked ? "Pick" : esc(label)}${pick}</span>`;
  }
  function paperText(p) {
    if (!p || !p.picks) return "none yet";
    const closed = p.closed ? ` · ${p.closed} closed <b class="${tone(p.avgReturnPct)}">${signed(p.avgReturnPct)}</b>` : "";
    return `${p.picks} pick${p.picks > 1 ? "s" : ""}${p.open ? ` (${p.open} open)` : ""}${closed}`;
  }

  function filters() {
    const c = data.counts || {};
    const f = [["all", `All ${data.rows.length}`, "is-info"], ["signal", `🎯 Signal today ${c.signal || 0}`, "is-call"],
      ["sat_out", `😴 ${T("satOut", `Sat out ${c.sat_out || 0}`)}`, ""], ["data_problem", `⚠ ${T("noOptionData", `No option data ${c.data_problem || 0}`)}`, "is-warn"]];
    return f.map(([k, label, cls]) => `<button type="button" class="ui-pill ${cls} stk-filter" data-f="${k}" aria-pressed="${filter === k}">${label}</button>`).join("");
  }

  function listHtml() {
    const rows = data.rows.filter((r) => filter === "all" || r.status === filter);
    if (!rows.length) return `<div class="ui-empty"><b>None.</b>No stock in this group on this run.</div>`;
    return `<div class="ui-rows stk-list" role="list">
      <div class="ui-rows-head"><span>Stock</span><span>Today</span><span>${T("pastCases")}</span><span>${T("doubledRate")}</span><span>${T("expected", "Avg after costs")}</span><span>Paper picks</span></div>
      ${rows.map((r) => `<button type="button" role="listitem" class="ui-rows-row stk-row${open === r.ticker ? " is-open" : ""}" data-t="${esc(r.ticker)}" aria-expanded="${open === r.ticker}">
        <b data-label="Stock" class="stk-tk">${esc(r.ticker)}</b>
        <span data-label="Today">${statusPill(r)}</span>
        <span data-label="Past cases">${r.past ? `${esc(r.past.cases)}` : "—"}</span>
        <span data-label="Doubled">${r.past ? pct(r.past.doubledPct) : UNK}</span>
        <span data-label="Avg after costs" class="${r.past ? tone(r.past.avgReturnPct) : ""}">${r.past ? signed(r.past.avgReturnPct) : UNK}</span>
        <span data-label="Paper picks">${paperText(r.paper)}</span></button>
        ${open === r.ticker ? `<div class="stk-detail" id="stk-detail" role="region" aria-label="${esc(r.ticker)} details"><div class="ui-meta">Loading ${esc(r.ticker)}…</div></div>` : ""}`).join("")}
    </div>`;
  }

  function bar(r) {
    const v = num(r.value);
    const k = num(r.trigger);
    if (v == null || k == null) return "";
    let fill;
    if (r.better === "lower") fill = v <= k ? 1 : Math.max(0.03, k / v);
    else fill = k > 0 ? Math.min(1, Math.max(0, v / k)) : v >= k ? 1 : 0;
    return `<div class="ui-bar"><i style="width:${Math.round(fill * 100)}%"></i></div>`;
  }
  function readingRow(s) {
    const r = s.reading;
    const label = `${name(s.setup)}${s.trial ? ` <span class="ui-pill is-purple">${T("onTrial")}</span>` : ""}`;
    if (!r) return `<div class="stk-near-row"><span>${label}</span><span class="ui-pill">not reported today</span></div>`;
    if (r.fired) return `<div class="stk-near-row is-fired"><span>${label}</span><span class="ui-pill is-call">🎯 fired today</span>${bar({ ...r, value: r.trigger, better: "higher" })}</div>`;
    if (r.off) return `<div class="stk-near-row"><span>${label}</span><span class="ui-pill stk-off">off · ${esc(r.off)}</span></div>`;
    if (num(r.value) == null) return `<div class="stk-near-row"><span>${label}</span><span class="ui-pill">${UNK}</span></div>`;
    return `<div class="stk-near-row"><span>${label}<small class="ui-muted"> · ${esc(r.unit || "")}</small></span>
      <b class="ui-mono">${esc(num(r.value).toFixed(2))} <span class="ui-muted">${r.better === "lower" ? "needs ≤" : "needs ≥"} ${esc(num(r.trigger).toFixed(2))}</span></b>${bar(r)}</div>`;
  }

  function backtestRows(d) {
    const rows = [];
    d.setups.forEach((s) => s.backtest.forEach((b) => rows.push({ s, b })));
    if (!rows.length) return `<div class="ui-empty"><b>No past cases.</b>${d.statsUntil ? "No setup has fired on this stock with option prices to check it." : "The research PC hasn't sent per-stock results yet."}</div>`;
    rows.sort((x, y) => (y.b.closed || 0) - (x.b.closed || 0));
    return `<div class="ui-rows stk-setups">
      <div class="ui-rows-head"><span>Setup · ends in</span><span>Cases</span><span>${T("doubledRate")}</span><span>${T("winRate")}</span><span>${T("expected", "Avg after costs")}</span><span>Live paper</span></div>
      ${rows.map(({ s, b }) => `<div class="ui-rows-row">
        <span data-label="Setup">${name(s.setup)} · ${esc(BUCKET[b.bucket] || b.bucket)}${s.trial ? ` <span class="ui-pill is-purple">trial</span>` : ""}</span>
        <span data-label="Cases">${esc(b.closed)} closed of ${esc(b.cases)}${b.enough ? "" : ` <span class="ui-pill is-warn">too few</span>`}</span>
        <span data-label="Doubled">${b.enough ? pct(b.doubledPct) : "too few to say"}</span>
        <span data-label="Made money">${b.enough ? pct(b.winPct) : "—"}</span>
        <span data-label="Avg after costs" class="${b.enough ? tone(b.avgReturnPct) : ""}">${b.enough ? signed(b.avgReturnPct) : "—"}</span>
        <span data-label="Live paper">${s.paper && (s.paper.closed || s.paper.picks) ? paperText(s.paper) : "—"}</span></div>`).join("")}
    </div>`;
  }

  function recentRows(d) {
    if (!d.recent.length) return `<div class="ui-meta">No paper tickets on this stock yet.</div>`;
    return `<div class="stk-recent">${d.recent.map((t) => `<div class="stk-recent-row"><span class="ui-mono">${esc(t.date)}</span>
      <span>${t.call === "CALL" ? "▲" : t.call === "PUT" ? "▼" : "·"} ${esc(t.call)} · ${name(t.strategy)}</span>
      <span>${t.picked ? `<span class="ui-pill is-call">picked</span>` : t.trial ? `<span class="ui-pill is-purple">trial</span>` : `<span class="ui-pill">shadow</span>`}</span>
      <span class="${tone(t.returnPct)}">${t.status === "open" ? "open" : t.returnPct == null ? esc(t.result || UNK) : signed(t.returnPct)}</span></div>`).join("")}</div>`;
  }

  function statusText(d) {
    if (d.status === "sat_out") return `Checked on ${esc(d.asOf)}. The data was fine and none of the setups fired, so there was no bet. That's the rules working: it only bets when a setup shows up.`;
    if (d.status === "signal") return d.picked ? `A setup fired on ${esc(d.asOf)} and the judge picked it: ${esc(d.picked.call)} from ${name(d.picked.strategy)}.`
      : `A setup fired on ${esc(d.asOf)}, but no ticket cleared the bar, so it's a shadow trade only.`;
    if (d.status === "data_problem") return `No option prices for ${esc(d.asOf)} in the free data, so nothing could be checked: ${esc((d.problems || []).join("; "))}. Never a guess.`;
    return "This run didn't report every stock it checked. Turn on the stock list on the research PC to see it.";
  }

  function detailHtml(d) {
    const tag = d.sample ? ` ${TAG}` : "";
    const past = d.past ? `<div class="ui-tiles stk-tiles">
        <div class="ui-tile"><small>${T("pastCases")}</small><b>${esc(d.past.closed)} <span class="ui-muted">of ${esc(d.past.cases)}</span></b></div>
        <div class="ui-tile"><small>${T("doubledRate")}</small><b>${pct(d.past.doubledPct, 1)}</b></div>
        <div class="ui-tile"><small>${T("winRate")}</small><b>${pct(d.past.winPct, 1)}</b></div>
        <div class="ui-tile ${num(d.past.avgReturnPct) > 0 ? "is-good" : num(d.past.avgReturnPct) < 0 ? "is-bad" : ""}"><small>${T("expected", "Avg after costs")}</small><b>${signed(d.past.avgReturnPct, 2)}</b></div></div>
        <div class="ui-meta">Past cases signalled before ${esc(d.statsUntil)} (later years are kept for the final exam). Trial setups are left out of these totals.</div>` : "";
    return `<div class="ui-card stk-card${d.sample ? " is-sample" : ""}">
      <div class="ui-card-head"><h3 class="ui-title">${esc(d.ticker)} ${statusPill(d)}${tag}</h3></div>
      <p class="stk-why">${statusText(d)}</p>
      ${past}
      <h4 class="ui-kicker">${T("closeCall")}</h4>
      <div class="stk-near">${d.setups.filter((s) => s.reading).map(readingRow).join("") || `<div class="ui-meta">Not reported for this run.</div>`}</div>
      <h4 class="ui-kicker">Past cases by setup</h4>
      ${backtestRows(d)}
      <h4 class="ui-kicker">Latest pick</h4>
      <div id="stk-pick">${d.latestPick ? "" : `<div class="ui-meta">No pick on ${esc(d.ticker)} yet. When the judge picks one, its full card shows here.</div>`}</div>
      <details class="ui-details"><summary>Recent paper tickets (${esc(d.recent.length)})</summary><div class="ui-details-body">${recentRows(d)}</div></details>
    </div>`;
  }

  async function loadDetail(tk) {
    const el = $("stk-detail");
    if (!el) return;
    try {
      const res = await fetch(api(`/api/signals/tickers/${encodeURIComponent(tk)}`), { headers: { Accept: "application/json" } });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || res.status);
      el.innerHTML = detailHtml(d);
      if (d.latestPick && window.SignalCards) window.SignalCards.render($("stk-pick"), d.latestPick, d.sample);
    } catch (err) {
      el.innerHTML = `<div class="ui-banner is-bad"><span class="ui-ico">⚠️</span><div class="ui-banner-body">${esc(tk)} is unavailable right now (${esc(err.message)}).</div></div>`;
    }
  }

  function render() {
    $("stocks-count").textContent = data.rows.length;
    $("stocks-tag").innerHTML = data.sample ? TAG : "";
    $("stocks-sub").innerHTML = `Tap a stock to see how its setups did. ${data.asOf ? `Checked on ${esc(data.asOf)}.` : ""} Paper only.
      ${data.hasChecked ? "" : " This run didn't list every stock it checked, so some show as not reported."}`;
    $("stocks-filters").innerHTML = filters();
    $("stocks-list").innerHTML = listHtml();
    if (open) loadDetail(open);
  }

  root.addEventListener("click", (e) => {
    const f = e.target.closest(".stk-filter");
    if (f) { filter = f.dataset.f; render(); return; }
    const row = e.target.closest(".stk-row");
    if (row && !e.target.closest(".ui-tip")) {
      open = open === row.dataset.t ? null : row.dataset.t;
      history.replaceState(null, "", open ? `#stock=${open}` : location.pathname + location.search);
      render();
      if (open) $("stk-detail") && $("stk-detail").scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  });

  fetch(api("/api/signals/tickers"), { headers: { Accept: "application/json" } }).then(async (res) => {
    if (res.status === 404) return;                     // dial off: the section stays hidden
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || res.status);
    data = d;
    root.hidden = false;
    render();
  }).catch((err) => {
    root.hidden = false;
    $("stocks-list").innerHTML = `<div class="ui-banner is-bad"><span class="ui-ico">⚠️</span><div class="ui-banner-body">The stock list is unavailable right now (${esc(err.message)}).</div></div>`;
  });
})();
