/* Crowd Signal page (owner-only, paper only). Renders only what the API returns: a missing number
   shows "unavailable", never a guess (CLAUDE.md rule 1). Layout pieces come from /ui-kit.css.
   Preview: with CROWD_SIGNAL_SHOW_SAMPLES on, the API may answer with sample: true; the page then shows
   a SAMPLE banner and marks every card. ?look=paused previews the auto-paused day, ?sample=1 forces samples. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NA = "unavailable";
  const GL = window.GLOSSARY;
  const T = (k, shown) => GL.term(k, shown);
  const TIER_ICON = { Low: "🛡", Medium: "⚖️", High: "🎲", YOLO: "🚀" };
  const num = (v) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const pct = (v, d = 0) => (num(v) == null ? NA : `${num(v).toFixed(d)}%`);
  const money = (v) => (num(v) == null ? NA : `$${num(v).toFixed(2)}`);
  const signed = (v, d = 1) => (num(v) == null ? NA : `${num(v) > 0 ? "+" : ""}${num(v).toFixed(d)}%`);
  const tone = (v) => (num(v) == null ? "" : num(v) > 0 ? "ui-gain" : "ui-loss");
  const STRATEGY = {
    cp_volume_breakout: "Volume breakout", cp_near_52w_high: "Near 52-week high", cp_capitulation: "Capitulation bounce",
    cp_post_earnings_drift: "Post-earnings drift", cp_pre_earnings_runup: "Pre-earnings run-up",
    cp_iv_spread: "Call-vs-put IV spread", cp_put_call_extreme: "Put/call fear extreme",
  };
  const SPECIALIST = { expiry_7_14: "7–14 days", expiry_30_45: "30–45 days" };
  const RESULT = { target: "Doubled 🎯", stop: "Stopped out", timeout: "Timed out", no_trade: "No trade", no_entry_quote: "No entry quote" };
  const stratName = (s) => esc(STRATEGY[s] || s || NA);
  const claudeTag = (s) => (STRATEGY[s] ? `<span class="ui-pill is-purple">${T("claude")}</span>` : "");
  const setupLine = (s, tech) => (GL.setups[s] ? `${esc(GL.setups[s])}${tech ? GL.tip(tech, "The exact rule") : ""}` : esc(tech || ""));
  const specName = (s) => esc(SPECIALIST[s] || s || NA);
  /* emci 2026-12-17: direction has not earned a lean (blind test: no edge), so a CALL/PUT is never shown as a call.
     A ticket that carries one reads "Big move likely, 50/50"; the stored ticket itself is untouched (paper record). */
  const callPill = (c) => (c === "CALL" || c === "PUT")
    ? `<span class="ui-pill is-lg" title="Big move likely. Up or down is 50/50: no direction lean has been earned yet.">◆ Big move likely · 50/50</span>`
    : `<span class="ui-pill is-lg" title="No bet today">${esc(c)}</span>`;
  const callWords = (c) => ((c === "CALL" || c === "PUT") ? "Big move likely, up or down 50/50" : "");
  /* emci 2026-12-22: any options structure we show carries its plain TFSA label (a bought call or put is the only structure here). */
  const tfsaWords = (c) => ((c === "CALL" || c === "PUT") ? " · TFSA OK: long call/put" : "");
  /* One row per (ticker, day, specialist, strategy, origin): duplicates from repeated syncs are shown once. */
  const dedupeTickets = (rows) => {
    const seen = new Set();
    return (rows || []).filter((t) => {
      const k = [t.ticker, t.signal_date, t.specialist, t.strategy, t.origin || "paper"].join("|");
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  };
  const day = (d) => {
    if (!d) return NA;
    const t = new Date(`${d}T12:00:00Z`);
    return Number.isNaN(t.getTime()) ? esc(d) : t.toLocaleDateString("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric", year: "numeric" });
  };
  const resultText = (o) => {
    if (!o) return "";
    if (o.result === "no_trade") return `stock ${signed(o.underlying_move_pct)}`;
    return `${esc(RESULT[o.result] || o.result)} <b class="${tone(o.return_pct)}">${signed(o.return_pct)}</b>`;
  };

  /* query pass-through so ?sample=1 / ?look=paused reach the API */
  const params = new URLSearchParams(location.search);
  const apiQs = ["sample", "look"].filter((k) => params.has(k)).map((k) => `${k}=${encodeURIComponent(params.get(k))}`).join("&");
  const withQs = (u) => (apiQs ? `${u}?${apiQs}` : u);

  /* SAMPLE tags: every section, card and row built from preview data says so. Real data stays untagged. */
  let ticketsSample = false;
  const TAG = `<span class="ui-pill is-warn sig-sample" title="Made-up preview data, not real results">🧪 SAMPLE</span>`;
  const tagIf = (on) => (on ? ` ${TAG}` : "");
  function headTag(id, on) {
    const h = document.getElementById(id);
    if (!h) return;
    h.querySelectorAll(".sig-sample").forEach((x) => x.remove());
    if (on) h.insertAdjacentHTML("beforeend", TAG);
    const sec = h.closest("section");
    if (sec) sec.classList.toggle("sig-is-sample", Boolean(on));
  }

  function meter(label, v, cls, gloss) {
    const n = num(v);
    return `<div class="ui-meter ${cls}${n == null ? " is-na" : ""}"><div class="ui-meter-top"><span>${gloss ? T(gloss, esc(label)) : esc(label)}</span><b>${pct(n)}</b></div>
      <div class="ui-bar"><i style="--v:${n == null ? 0 : Math.max(0, Math.min(100, n))}"></i></div></div>`;
  }

  function ring(v, label, sub) {
    const n = num(v);
    return `<div class="ui-score"><div class="ui-ring${n == null ? " is-na" : ""}" style="--v:${n == null ? 0 : Math.max(0, Math.min(100, n))}"><span>${n == null ? NA : `${Math.round(n)}%`}</span></div>
      <div class="ui-score-text"><span class="ui-score-label">${esc(label)}</span><span class="ui-score-value">${sub}</span></div></div>`;
  }

  function heat(f) {
    f = f || {};
    const step = (m) => {
      const n = num(f[`x${m}`]);
      return `<div class="ui-heat-step" style="--h:${n == null ? 0 : n}"><small>${m}x 🔥</small><b>${pct(n)}</b></div>`;
    };
    return `<div class="ui-stack" style="gap:6px"><span class="ui-score-label">🔥 ${T("fire", "If you'd kept holding instead of selling")} <span class="ui-muted">(from ${num(f.n) ?? 0} cases)</span></span>
      <div class="ui-heat">${step(2)}${step(3)}${step(5)}</div></div>`;
  }

  function basisText(o) {
    return o.basis === "strategy_direction" ? "same setup, same direction" : o.basis === "strategy" ? "same setup, up or down" : o.basis === "bucket" ? "every setup with this end date" : "no history";
  }

  /* Pick chart (dial CROWD_SIGNAL_CHART): the server sends t.view; without it the card is unchanged. */
  const SCEN = { good: ["Good · doubles 🎯", "#22c55e"], messy: ["Messy · small win or loss", "#eab308"], bad: ["Bad · loses most", "#ef4444"] };
  const TAGCLS = { REAL: "real", COUNTED: "counted", MARKET: "market", DATA: "flag" };
  const VERDICT_PILL = { "passes luck check": ["is-ok", "✅ Beat luck in practice years"], "positive, could be luck": ["is-warn", "🎲 Up, but could be luck"], "not paying": ["is-bad", "🧊 Not making money"] };
  function verdictPill(v) {
    const p = VERDICT_PILL[v] || ["is-warn", "📝 Pretend money · NOT PROVEN YET"];
    return `<span class="ui-pill ${p[0]}">${T("luck", p[1])}</span>`;
  }
  function scenarioWhere(key, z) {
    if (!z) return "";
    const call = z.side === "call";
    if (key === "good") return `${call ? "above" : "below"} ${money(z.doubles)} by expiry, or sold at 2x sooner`;
    if (key === "messy") return `roughly ${money(Math.min(z.strike, z.doubles))}–${money(Math.max(z.strike, z.doubles))}`;
    return `${call ? "below" : "above"} ${money(z.strike)} (the option ends worthless)`;
  }
  function chartBlock(t) {
    const v = t.view;
    if (!v) return "";
    const n = (t.odds && t.odds.n) || 0;
    const legend = v.scenarios ? `<div class="sc-legend">${v.scenarios.map((b) => `<div class="sc-leg"><i style="background:${SCEN[b.key][1]}"></i>
        <span><b>${SCEN[b.key][0]}</b><br><span class="ui-muted">${esc(scenarioWhere(b.key, v.zones))}</span></span><b>${pct(b.chance)}</b></div>`).join("")}</div>`
      : `<div class="ui-meta">No past cases yet, so no good / messy / bad chances.</div>`;
    const mods = (v.modifiers || []).map((m) => `<div class="sc-mod"><span class="sg ${m.sign === "+" ? "ui-gain" : m.sign === "−" ? "ui-loss" : "ui-muted"}">${esc(m.sign)}</span>
        <span><b>${m.title === "setup" ? stratName(m.strategy) : esc(m.title)}</b> <span class="sc-tag ${TAGCLS[m.tag] || ""}">${esc(m.tag)}</span> ${esc(m.text)}</span></div>`).join("");
    const li = (r) => `<li><span>${esc(r.icon)}</span><span>${esc(r.text)}</span></li>`;
    return `<h4 class="sc-h">Where ${esc(t.ticker)} has to go, and how past cases ended</h4>
      <div class="sc-wrap" data-ticket="${esc(t.id)}"></div>
      ${v.closes && v.closes.length ? "" : `<div class="ui-meta">No price history sent with this pick yet, so only today's price is drawn.</div>`}
      ${legend}
      <div class="sc-note">Chances are counted from ${esc(n)} ${T("cases")} of this setup, not a forecast. The lines show where the stock must be on the end date for each result.${v.cone ? " Grey wedge: the move the options market prices in (about 2 times in 3)." : ""} Paths show which zone, not a price target.</div>
      ${mods ? `<h4 class="sc-h">What moved this pick</h4><div class="sc-mods">${mods}</div>` : ""}
      <h4 class="sc-h">Pros and cons</h4>
      <div class="sc-pc"><div class="ui-card sc-pc-box"><h4 class="ui-gain">👍 Pros</h4><ul>${(v.pros || []).map(li).join("") || "<li><span></span><span class='ui-muted'>None from the numbers.</span></li>"}</ul></div>
        <div class="ui-card sc-pc-box"><h4 class="ui-loss">👎 Cons</h4><ul>${(v.cons || []).map(li).join("")}</ul></div></div>`;
  }
  const viewById = new Map();
  function drawCharts() {
    if (typeof window.drawSignalChart !== "function") return;
    document.querySelectorAll(".sc-wrap[data-ticket]").forEach((w) => {
      const v = viewById.get(w.dataset.ticket);
      w.innerHTML = "";
      const svg = v && window.drawSignalChart(v, w.clientWidth);
      if (svg) w.appendChild(svg);
    });
  }
  let resizeTimer = null;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(drawCharts, 120); });

  function card(t, sample) {
    const c = t.contract || {};
    const k = t.checker || {};
    const p = t.personality || {};
    const o = t.odds || {};
    const exp = num(o.expected_profit_pct);
    const odds = !o.n
      ? `<div class="ui-banner is-warn"><span class="ui-ico">🫥</span><div class="ui-banner-body">No past cases yet: odds unavailable.</div></div>`
      : `${ring(o.double, "Chance it doubles", `${T("expected", "Average result after fees")} <span class="${tone(exp)}">${signed(exp)}</span>`)}
        <div class="ui-meters">${meter("Makes any profit", o.breakeven, "is-good", "breakeven")}${meter("Doubles (+100%)", o.double, "", "double")}${meter("Loses half or more", o.lose_most, "is-bad", "loseMost")}</div>
        <div class="ui-meta">From <b>${esc(o.n)}</b> ${T("cases")} (${esc(basisText(o))})${o.enough ? "" : ` · <strong class="ui-loss">too few cases to pick</strong>`}</div>
        ${heat(o.fire)}`;
    return `<article class="ui-card is-hot${sample ? " is-sample" : ""}">
      <div class="ui-card-head">
        <div class="ui-stack" style="gap:6px">
          <div class="ui-ticker">${esc(t.ticker)} ${callPill(t.call)}</div>
          <div class="ui-row-wrap">
            <span class="ui-pill is-info">⏱ ${T("expiry", `ends in ${specName(t.specialist)}`)}</span>
            ${p.label ? `<span class="ui-pill">${p.label === "Mover" ? "⚡" : "🌊"} ${T(p.label === "Mover" ? "mover" : "calm", esc(p.label))}</span>` : ""}
            ${t.judge && t.judge.conflict ? `<span class="ui-pill is-warn">⚠ ${T("conflict")}</span>` : ""}
            ${t.risk_tier ? `<span class="ui-pill">${TIER_ICON[t.risk_tier] || ""} ${T("riskTier", `${esc(t.risk_tier)} risk`)}</span>` : ""}
            ${t.view ? verdictPill(t.view.verdict) : ""}
          </div>
        </div>
      </div>
      <div class="ui-meta"><b>${callWords(t.call)}</b>${tfsaWords(t.call)} · ${stratName(t.strategy)} ${claudeTag(t.strategy)} · signal ${esc(t.signal_date)}</div>
      ${GL.setups[t.strategy] && !t.view ? `<div class="ui-meta">Why: ${esc(GL.setups[t.strategy])}</div>` : ""}
      ${chartBlock(t)}
      ${t.view ? `<hr class="ui-divider">` : ""}
      ${odds}
      <hr class="ui-divider">
      <div class="sig-contract">${c.strike != null
        ? `<b>$${esc(c.strike)} ${c.type === "C" ? "call" : "put"}</b><span class="ui-muted">${T("strike", `target price $${esc(c.strike)}`)} · ends ${esc(c.expiry)} (${esc(c.dte)} days)</span>`
        : `<span class="ui-muted">Contract ${NA}</span>`}</div>
      <div class="ui-tiles is-compact">
        <div class="ui-tile"><small>${T("contract", "Cost of one bet")}</small><b>${money(k.cost_per_contract)}</b><span>the most it can lose</span></div>
        <div class="ui-tile"><small>${T("breakeven", "Stock must reach")}</small><b>${money(k.breakeven_price)}</b><span>${signed(k.move_needed_pct)} from ${money(t.underlying_close)} to break even</span></div>
        <div class="ui-tile is-good"><small>${T("target")}</small><b>${money(k.target_value)}</b><span>option price a share (2x)</span></div>
        <div class="ui-tile is-bad"><small>${T("stop")}</small><b>${money(k.stop_value)}</b><span>option price a share</span></div>
      </div>
      ${traderBlock(k.trader, k, t)}
      <details class="ui-details"><summary>Price quote and fine print</summary><div class="ui-details-body"><dl class="ui-kv">
        <dt>Price quote</dt><dd>buyers ${money(c.bid)} / sellers ${money(c.ask)} on ${esc(c.quote_date || NA)}</dd>
        <dt>${T("spread")}</dt><dd>${pct(k.spread_pct, 1)}</dd>
        <dt>${T("timeValue")}</dt><dd>${money(k.tax_per_share)} a share (${pct(k.tax_pct_of_premium)} of the price), about ${money(k.tax_per_day)} a day</dd>
        <dt>How it moves</dt><dd>${p.label ? `${esc(p.label)} · usual daily range ${pct(p.daily_range_pct, 1)} · ${T("ivRank")} ${pct(p.iv_rank_pct)}` : NA}</dd>
        <dt>Made by</dt><dd>${esc(t.desk || NA)} · model ${esc(t.model_version || NA)}</dd>
      </dl></div></details>
      ${t.status !== "open" ? `<div class="ui-meta">Status: ${esc(t.status)} ${resultText(t.outcome)}</div>` : ""}
    </article>`;
  }

  /** Trader's view (dial signals.trader_ticket on the PC): only drawn when the ticket carries the block. */
  function traderBlock(v, k, t) {
    if (!v) return "";
    const BADGE = { green: ["is-good", "🟢 Easy"], amber: ["is-warn", "🟠 Costly"], red: ["is-bad", "🔴 Hard"] };
    const b = BADGE[v.spread_badge];
    const shares = num(v.delta) == null ? NA : `${Math.abs(num(v.delta) * 100).toFixed(0)} shares`;
    const be = num(k.breakeven_price), lo = num(v.expected_low), hi = num(v.expected_high);
    const reach = be == null || lo == null || hi == null ? ""
      : (be >= lo && be <= hi ? "breakeven is inside the expected range" : "breakeven needs a bigger move than expected");
    const count = (x) => (num(x) == null ? NA : Math.round(num(x)).toLocaleString());
    return `<div class="ui-meta"><b>Trader's view</b></div>
      <div class="ui-tiles is-compact">
        <div class="ui-tile"><small>${T("expectedMove")}</small><b>±${money(v.expected_move)}</b><span>${pct(v.expected_move_pct, 1)} · ${money(v.expected_low)} to ${money(v.expected_high)}${reach ? ` · ${reach}` : ""}</span></div>
        <div class="ui-tile"><small>${T("delta")}</small><b>${shares}</b><span>delta ${num(v.delta) == null ? NA : num(v.delta).toFixed(2)}</span></div>
        <div class="ui-tile is-bad"><small>${T("theta")}</small><b>${money(num(v.theta_per_day) == null ? null : Math.abs(num(v.theta_per_day)))}</b><span>a day per contract if the stock sits still</span></div>
        <div class="ui-tile"><small>${T("vega")}</small><b>${money(v.vega_per_point)}</b><span>per contract for each 1-point IV move</span></div>
        <div class="ui-tile"><small>${T("openInterest")}</small><b>${count(v.open_interest)}</b><span>${T("volume", "traded")}: ${count(v.volume)}</span></div>
        <div class="ui-tile"><small>${T("spreadBadge")}</small><b>${b ? `<span class="ui-pill ${b[0]}">${b[1]}</span>` : NA}</b><span>gap ${pct(k.spread_pct, 1)}</span></div>
      </div>`;
  }

  function othersRows(rows) {
    if (!rows.length) return `<div class="ui-empty"><b>Nothing else today.</b>Every signal made the cut, or none fired.</div>`;
    const cols = "--cols:minmax(70px,.6fr) minmax(90px,.7fr) minmax(90px,.7fr) minmax(150px,1.2fr) minmax(90px,.6fr) minmax(200px,2fr)";
    return `<div class="ui-rows" style="${cols}">
      <div class="ui-rows-head"><span>Stock</span><span>Bet</span><span>Ends in</span><span>Setup</span><span>Doubles</span><span>Why not picked</span></div>
      ${rows.map((t) => `<div class="ui-rows-row">
        <strong data-label="Ticker" style="font-size:var(--ui-fs-md)">${esc(t.ticker)}${tagIf(ticketsSample)}</strong>
        <span data-label="Call">${callPill(t.call)}${t.judge && t.judge.conflict ? ` <span title="conflict">⚠</span>` : ""}${t.risk_tier ? ` <span title="${esc(t.risk_tier)} risk tier">${TIER_ICON[t.risk_tier] || ""}</span>` : ""}</span>
        <span data-label="Expiry">${specName(t.specialist)}</span>
        <span data-label="Setup">${stratName(t.strategy)}</span>
        <span data-label="Doubles" class="ui-mono">${pct(t.odds && t.odds.double)}<span class="ui-muted"> · ${esc((t.odds && t.odds.n) ?? 0)} cases</span></span>
        <span data-label="Why not picked" class="is-wide sig-why">${esc((t.judge && t.judge.reason) || t.no_trade_reason || "")}</span>
      </div>`).join("")}</div>`;
  }

  let origin = null;
  let summaryCache = { groups: {}, calibration: {} };
  let ticketsCache = [];

  function originSeg(groups) {
    const names = Object.keys(groups || {});
    const seg = $("origin-seg");
    if (!names.length) { seg.hidden = true; return; }
    seg.hidden = false;
    if (!origin || !names.includes(origin)) origin = names.includes("paper") ? "paper" : names[0];
    seg.innerHTML = names.map((g) => `<button type="button" data-origin="${esc(g)}" aria-pressed="${g === origin}">${g === "backtest" ? "📚 Backtest" : "📝 Live paper"}</button>`).join("");
    seg.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { origin = b.dataset.origin; renderRecord(); }));
  }

  function record(r) {
    if (!r) return `<div class="ui-empty"><b>No closed tickets yet.</b>The record fills in as tickets close.</div>`;
    const rate = r.trades ? (r.wins / r.trades) * 100 : null;
    const spec = Object.entries(r.bySpecialist || {});
    return `<div class="ui-card${ticketsSample ? " is-sample" : ""}">
      <div class="ui-tiles">
        <div class="ui-tile"><small>${T("winRate")}</small><b>${pct(rate)}</b><span>${r.wins} of ${r.trades} picks</span></div>
        <div class="ui-tile ${num(r.avgReturnPct) > 0 ? "is-good" : num(r.avgReturnPct) < 0 ? "is-bad" : ""}"><small>${T("perTrade", "Average per pick")}</small><b>${signed(r.avgReturnPct)}</b><span>after fees, finished picks</span></div>
        <div class="ui-tile is-good"><small>Doubled 🎯</small><b>${r.doubled}</b><span>hit the 2x target</span></div>
        <div class="ui-tile"><small>Best</small><b class="ui-gain">${signed(r.bestReturnPct)}</b><span>single pick</span></div>
        <div class="ui-tile is-bad"><small>Worst</small><b>${signed(r.worstReturnPct)}</b><span>single pick</span></div>
        <div class="ui-tile"><small>Still open</small><b>${r.open}</b><span>${r.noTrade} days it sat out</span></div>
        <div class="ui-tile"><small>${T("shadow")}</small><b>${r.shadow.trades}</b><span>avg ${signed(r.shadow.avgReturnPct)}</span></div>
      </div>
      ${meter("How often it won", rate, "is-good", "winRate")}
      ${spec.length ? `<div class="sig-spec">${spec.map(([k, v]) => `<div class="ui-tile"><small>⏱ ${specName(k)}</small>
        <b>${pct(v.trades ? (v.wins / v.trades) * 100 : null)}</b><span>${v.trades} trades · avg <span class="${tone(v.avgReturnPct)}">${signed(v.avgReturnPct)}</span></span></div>`).join("")}</div>` : ""}
    </div>`;
  }

  function honesty(lines) {
    const NAMES = { breakeven: "Makes any profit", double: "Doubles" };
    const entries = Object.entries(lines || {});
    if (!entries.length) return `<div class="ui-empty"><b>Not enough closed tickets yet.</b>This fills in once stated chances can be checked.</div>`;
    return entries.map(([line, rows]) => `<div class="ui-card${ticketsSample ? " is-sample" : ""}">
      <h3>${esc(NAMES[line] || line)}</h3>
      <div class="ui-compare-legend"><span><i style="background:rgba(197,208,224,.55)"></i>Chance it said</span><span><i style="background:var(--accent)"></i>What really happened</span></div>
      <div class="ui-compare">${rows.map((r) => `<div class="ui-compare-row">
        <span class="ui-mono ui-muted">${esc(r.bin)}%<br><small>${esc(r.n)} cases</small></span>
        <div class="ui-compare-bars">
          <div class="ui-meter-top ui-small"><span>said ${pct(r.statedAvg, 1)}</span><b>happened ${pct(r.actual, 1)}</b></div>
          <div class="ui-bar is-said"><i style="--v:${num(r.statedAvg) ?? 0}"></i></div>
          <div class="ui-bar"><i style="--v:${num(r.actual) ?? 0}"></i></div>
        </div></div>`).join("")}</div></div>`).join("");
  }

  function feed(rows) {
    if (!rows.length) return `<div class="ui-empty">None yet.</div>`;
    const shown = rows.slice(0, 6);
    const rest = rows.slice(6, 30);
    const item = (t) => `<div class="sig-feed-item"><div><strong>${esc(t.ticker)}</strong> ${callPill(t.call)}${tagIf(ticketsSample)} <span class="ui-muted">· ${esc(t.signal_date)} · ${specName(t.specialist)}</span>
      ${t.note ? `<q>${esc(t.note)}</q>` : ""}</div><span class="sig-result">${resultText(t.outcome)}</span></div>`;
    return shown.map(item).join("") + (rest.length ? `<details class="ui-details"><summary>${rest.length} more</summary><div class="ui-details-body">${rest.map(item).join("")}</div></details>` : "");
  }

  /* Model scoreboard: pushed from the PC (test years) + live paper record from closed tickets. Never mixed. */
  const engineName = (e) => (GL.engines[e] || {}).plain || e || NA;
  const engineTech = (e) => (GL.engines[e] || {}).tech || e || "";
  function badge(test, minTrades) {
    const n = num(test && test.n) || 0;
    if (n < (num(minTrades) || 0)) return `<span class="ui-pill is-warn" title="Fewer than ${esc(minTrades)} practice-year trades">🌱 Still learning · ${n} trades</span>`;
    return num(test.expectancy_pct) > 0 ? `<span class="ui-pill is-ok">🔥 Earning its keep</span>` : `<span class="ui-pill is-bad">🧊 Not paying yet</span>`;
  }
  function testTiles(t) {
    return `<div class="ui-tiles">
      <div class="ui-tile"><small>${T("winRate")}</small><b>${pct(num(t.win_rate) == null ? null : t.win_rate * 100)}</b><span>of ${esc(t.n ?? 0)} practice-year trades</span></div>
      <div class="ui-tile is-good"><small>Average win</small><b>${signed(t.avg_win_pct)}</b><span>after fees</span></div>
      <div class="ui-tile is-bad"><small>Average loss</small><b>${signed(t.avg_loss_pct)}</b><span>after fees</span></div>
      <div class="ui-tile ${num(t.expectancy_pct) > 0 ? "is-good" : num(t.expectancy_pct) < 0 ? "is-bad" : ""}"><small>${T("perTrade")}</small><b>${signed(t.expectancy_pct)}</b><span>after fees</span></div>
    </div>`;
  }
  /* Risk tiers (paper forever): test-year backtest beside the live paper record per tier. Never mixed. */
  const TIER_VERDICT = { "passes luck check": "is-ok", "positive, could be luck": "is-warn", "not paying": "is-bad", "still learning": "" };
  function scoreboardHtml(board, live, liveTiers) {
    if (!board || !Array.isArray(board.specialists)) {
      return `<div class="ui-empty"><b>No scoreboard yet.</b>It appears after <code>train.py</code> and <code>push_signals.py --scoreboard</code> on the research PC.</div>`;
    }
    const min = board.min_trades;
    return board.specialists.map((sp) => {
      const t = sp.test || {};
      const e = sp.odds_engine || {};
      const sc = e.scores || null;
      const lv = (live || {})[sp.name];
      const strategies = sp.strategies || [];
      return `<div class="ui-card${board.sample ? " is-sample" : ""}">
        <div class="ui-row-wrap"><h3>⏱ Options that end in ${specName(sp.name)}</h3>${badge(t, min)}<span class="ui-pill is-info">${T("engine", "Chances from")}: ${esc(engineName(e.name))}${GL.tip(e.why || "", engineTech(e.name))}</span></div>
        <p class="ui-muted">${esc(sp.job || "")}</p>
        ${testTiles(t)}
        ${sc ? `<div class="sig-grades">
          <div class="sig-grade"><small>${T("calibration")}</small><b>${num(sc.ece_pct) == null ? NA : esc(GL.band("calibration", num(sc.ece_pct)))}</b><span>its chances were off by ${pct(sc.ece_pct, 1)} on average</span></div>
          <div class="sig-grade"><small>${T("auc")}</small><b>${num(sc.auc) == null ? NA : esc(GL.band("auc", num(sc.auc)))}</b><span>${num(sc.auc) == null ? NA : `${Math.round(num(sc.auc) * 100)} out of 100 (a coin flip is 50)`}</span></div>
          <div class="sig-grade"><small>${T("brier")}</small><b>${num(sc.brier) == null ? NA : num(sc.brier).toFixed(2)}</b><span>lower is better · always saying 50/50 scores 0.25</span></div>
        </div>` : ""}
        <div class="ui-row-wrap ui-small"><span class="ui-pill is-ok">📝 ${T("paper", "Pretend-money results")}: ${lv ? `won ${pct(lv.trades ? (lv.wins / lv.trades) * 100 : null)} of ${esc(lv.trades)} · avg ${signed(lv.avgReturnPct)}` : "no finished picks yet"}</span>
          <span class="ui-pill">Covers ${esc((sp.tickers || []).length)} stocks</span></div>
        ${(sp.risk_tiers || []).length ? `<a class="ui-small" href="#h-arena">🏟 Its risk levels race each other in the arena ↑</a>` : ""}
        <details class="ui-details"><summary>Setups it trades (${strategies.length}) and stocks it covers</summary><div class="ui-details-body">
          ${strategies.map((x) => `<div class="sig-feed-item"><div><strong>${stratName(x.strategy)}</strong> ${badge(x.test, min)}
            <div class="ui-muted ui-small">${setupLine(x.strategy, x.job)}</div></div>
            <span class="ui-mono">${esc((x.test && x.test.n) ?? 0)} trades · won ${pct(num(x.test && x.test.win_rate) == null ? null : x.test.win_rate * 100)} · <b class="${tone(x.test && x.test.expectancy_pct)}">${signed(x.test && x.test.expectancy_pct)}</b> a bet</span></div>`).join("")}
          <p class="ui-muted ui-small">${(sp.tickers || []).map(esc).join(" · ") || "No stocks yet."}</p>
        </div></details>
      </div>`;
    }).join("") + `<p class="ui-muted ui-small">${T("backtest")}: ${esc((board.test_period || {}).from || NA)} to ${esc((board.test_period || {}).to || NA)}. The ${T("holdout")} are never used here. Settings version ${esc(board.settings_id || NA)}.</p>`;
  }

  /* ---- Risk tier arena: Low / Medium / High vs the YOLO control group. Test years and live paper never mixed. ---- */
  const YOLO = "YOLO";
  let arenaMode = null;
  let arenaSpec = null;
  const MEDAL = ["🥇", "🥈", "🥉"];
  let arenaSample = false;

  function arenaRows(mode, spec, board, liveTiers) {
    if (mode === "test") {
      const sp = ((board && board.specialists) || []).find((x) => x.name === spec) || {};
      return (sp.risk_tiers || []).map((r) => ({ tier: r.tier, n: num(r.n) ?? 0, winPct: num(r.win_rate) == null ? null : r.win_rate * 100,
        per: num(r.expectancy_pct), verdict: r.verdict || null, streak: num(r.worst_losing_streak), dd: num(r.max_drawdown_pct),
        wipe: num(r.lose_all_pct), t: r.t }));
    }
    return Object.entries((liveTiers || {})[spec] || {}).map(([tier, r]) => ({ tier, n: num(r.trades) ?? 0,
      winPct: r.trades ? (r.wins / r.trades) * 100 : null, per: num(r.avgReturnPct), doubled: num(r.doubled), verdict: null }));
  }

  function arenaControls(modes, specs) {
    const seg = (key, items, cur) => `<div class="ui-seg" role="group">${items.map(([v, label]) =>
      `<button type="button" data-${key}="${esc(v)}" aria-pressed="${v === cur}">${label}</button>`).join("")}</div>`;
    $("arena-controls").innerHTML = seg("mode", modes.map((m) => [m, m === "test" ? "📚 Practice years" : "📝 Pretend money, live"]), arenaMode) +
      (specs.length > 1 ? seg("spec", specs.map((x) => [x, `⏱ ${specName(x)}`]), arenaSpec) : "");
    $("arena-controls").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.mode) arenaMode = b.dataset.mode;
      if (b.dataset.spec) arenaSpec = b.dataset.spec;
      renderArena();
    }));
  }

  function vsSide(r, kind, winner, min) {
    if (!r) return `<div class="arena-side"><div class="arena-emoji">${kind === "brain" ? "🧠" : "🚀"}</div><div class="ui-muted">${kind === "brain" ? "No filtered tier yet" : "No YOLO bets in this record yet"}</div></div>`;
    return `<div class="arena-side is-${kind}${winner ? " is-winner" : ""}">
      <div class="arena-emoji">${kind === "brain" ? "🧠" : "🎯🚀"}</div>
      <div class="arena-who">${kind === "brain" ? `The brain · best risk level: ${TIER_ICON[r.tier] || ""} ${esc(r.tier)}` : "The darts · 🚀 YOLO bets on everything"}</div>
      <div class="arena-big ${tone(r.per)}">${signed(r.per)}</div>
      <div class="ui-muted ui-small">average per bet, after fees · ${esc(r.n)} bets${num(min) != null && r.n < min ? " · 🌱 still learning" : ""}</div>
      ${winner ? `<div><span class="ui-pill is-warn">🏆 Winning</span></div>` : ""}
    </div>`;
  }

  function arenaVs(rows, mode, min) {
    const brain = rows.filter((r) => r.tier !== YOLO && r.per != null).sort((a, b) => b.per - a.per)[0] || null;
    const darts = rows.find((r) => r.tier === YOLO) || null;
    let call = "";
    let brainWins = false;
    let dartsWin = false;
    if (brain && darts && darts.per != null) {
      const gap = Math.round((brain.per - darts.per) * 10) / 10;
      const early = num(min) != null && (brain.n < min || darts.n < min);
      brainWins = !early && gap > 0;
      dartsWin = !early && gap <= 0;
      call = early ? `🌱 Too early to call: one side has fewer than ${esc(min)} bets.`
        : gap > 0 ? `🧠 The brain beats the darts by <b class="ui-gain">${gap.toFixed(1)}%</b> a bet. ${mode === "test"
          ? (brain.verdict === "passes luck check" ? `<span class="ui-pill is-ok">✅ ${T("luck", "beat luck")}</span>` : `<span class="ui-pill is-warn">🎲 ${T("luck", "could still be luck")}</span>`)
          : `<span class="ui-pill">${T("luck", "no luck check yet")}</span>`}`
        : `🚀 The darts are winning by <b class="ui-loss">${Math.abs(gap).toFixed(1)}%</b> a bet. Picking carefully isn't paying off yet.`;
    } else if (!darts) {
      call = "YOLO isn't in this record yet, so there's nothing to race.";
    }
    return `<div class="ui-card${arenaSample ? " is-sample" : ""}"><div class="arena-vs">${vsSide(brain, "brain", brainWins, min)}<div class="arena-mid">VS</div>${vsSide(darts, "darts", dartsWin, min)}</div>
      ${call ? `<div class="arena-call">${call}</div>` : ""}</div>`;
  }

  function arenaBoard(rows, mode, min) {
    const ranked = rows.slice().sort((a, b) => (b.per ?? -Infinity) - (a.per ?? -Infinity));
    const scored = ranked.filter((r) => r.per != null);
    const pick = (fn, better) => scored.reduce((best, r) => (fn(r) == null ? best : best == null || better(fn(r), fn(best)) ? r : best), null);
    const steadiest = mode === "test" ? pick((r) => r.dd, (a, b) => a > b) : null;           // drawdown is negative: closest to 0
    const wipeouts = mode === "test" ? pick((r) => r.wipe, (a, b) => a > b) : null;
    const doubles = mode === "live" ? pick((r) => r.doubled, (a, b) => a > b) : null;
    const maxStreak = Math.max(1, ...rows.map((r) => r.streak || 0));
    const maxDd = Math.max(1, ...rows.map((r) => Math.abs(r.dd || 0)));
    const riskMeter = (label, value, v) => `<div class="ui-meter is-risk${v == null ? " is-na" : ""}"><div class="ui-meter-top"><span>${label}</span><b>${value}</b></div>
      <div class="ui-bar"><i style="--v:${v == null ? 0 : Math.max(0, Math.min(100, v))}"></i></div></div>`;
    return `<div class="arena-board">${ranked.map((r, i) => {
      const yolo = r.tier === YOLO;
      const badges = [
        i === 0 && r.per != null ? `<span class="ui-pill is-warn">👑 Top of the table</span>` : "",
        yolo ? `<span class="ui-pill is-bad">🎯 ${T("control")}</span>` : "",
        steadiest === r ? `<span class="ui-pill is-info">🧊 Steadiest</span>` : "",
        wipeouts === r && r.wipe > 0 ? `<span class="ui-pill is-bad">💀 Most wipeouts</span>` : "",
        doubles === r && r.doubled > 0 ? `<span class="ui-pill is-ok">🎯 Most doubles</span>` : "",
        num(min) != null && r.n < min ? `<span class="ui-pill is-warn">🌱 Still learning</span>` : "",
        r.verdict && r.verdict !== "still learning" ? `<span class="ui-pill ${TIER_VERDICT[r.verdict] || ""}">${T("luck", esc(GL.verdicts[r.verdict] || r.verdict))}</span>` : "",
      ].join("");
      return `<article class="ui-card arena-card${arenaSample ? " is-sample" : ""}${yolo ? " is-yolo" : ""}${i === 0 && r.per != null ? " is-hot" : ""}">
        <div class="ui-card-head"><div class="ui-row-wrap"><span class="arena-medal">${MEDAL[i] || `#${i + 1}`}</span>
          <span class="arena-name">${TIER_ICON[r.tier] || ""} ${esc(r.tier)}</span></div></div>
        <div><div class="arena-per ${tone(r.per)}">${signed(r.per)}</div><div class="ui-muted ui-small">average per bet, after fees · ${esc(r.n)} bets</div></div>
        <div class="arena-badges">${badges}</div>
        ${meter("How often it won", r.winPct, "is-good", "winRate")}
        ${mode === "test"
          ? riskMeter(`😖 ${T("streak")}`, r.streak == null ? NA : `${r.streak} in a row`, r.streak == null ? null : (r.streak / maxStreak) * 100) +
            riskMeter(`📉 ${T("drawdown")}`, r.dd == null ? NA : `down ${(Math.abs(r.dd) / 100).toFixed(1)} bets' worth`, r.dd == null ? null : (Math.abs(r.dd) / maxDd) * 100) +
            riskMeter(`💀 ${T("wipeout")}`, pct(r.wipe, 1), r.wipe)
          : `<div class="ui-tiles is-compact"><div class="ui-tile"><small>Doubled 🎯</small><b>${num(r.doubled) ?? NA}</b></div>
             <div class="ui-tile"><small>Wins</small><b>${r.winPct == null ? NA : Math.round((r.winPct / 100) * r.n)}</b><span>of ${esc(r.n)}</span></div></div>`}
      </article>`;
    }).join("")}</div>`;
  }

  function renderArena() {
    const board = summaryCache.scoreboard;
    const liveTiers = ((summaryCache.groups || {}).paper || {}).byTier || {};
    const testSpecs = ((board && board.specialists) || []).filter((x) => (x.risk_tiers || []).length).map((x) => x.name);
    const liveSpecs = Object.keys(liveTiers).filter((k) => Object.keys(liveTiers[k] || {}).length);
    const modes = [testSpecs.length ? "test" : null, liveSpecs.length ? "live" : null].filter(Boolean);
    if (!modes.length) {
      $("arena-controls").innerHTML = "";
      headTag("h-arena", false);
      $("arena").innerHTML = `<div class="ui-empty"><b>No tier bets yet.</b>The arena fills in once the research PC pushes a scoreboard with risk tiers, or tiered paper bets close.</div>`;
      return;
    }
    if (!modes.includes(arenaMode)) arenaMode = modes[0];
    const specs = arenaMode === "test" ? testSpecs : liveSpecs;
    if (!specs.includes(arenaSpec)) arenaSpec = specs[0];
    arenaControls(modes, specs);
    const luck = (board && board.risk_tier_luck) || null;
    const min = num(luck && luck.min_trades) ?? num(board && board.min_trades);
    const rows = arenaRows(arenaMode, arenaSpec, board, liveTiers);
    arenaSample = arenaMode === "test" ? Boolean(board && board.sample) : ticketsSample;
    headTag("h-arena", arenaSample);
    const label = arenaMode === "test"
      ? `<span class="ui-pill">📚 Practice years ${esc(((board && board.test_period) || {}).from || NA)} to ${esc(((board && board.test_period) || {}).to || NA)}</span>`
      : `<span class="ui-pill is-ok">📝 Pretend money, finished bets only</span>`;
    $("arena").innerHTML = `<div class="ui-row-wrap">${label}<span class="ui-pill is-info">⏱ ${specName(arenaSpec)}</span>${arenaSample ? TAG : ""}</div>
      ${arenaVs(rows, arenaMode, min)}
      ${arenaBoard(rows, arenaMode, min)}
      <p class="ui-muted ui-small">Ranked by average profit per bet after fees. Same-size pretend bets, never real money. ${arenaMode === "test" && luck
        ? `${T("luck")}: a risk level only counts as more than luck if it clears a high bar (t-score ${esc(luck.t_bar)}, because ${esc(luck.rows)} groups are tested at once). Risk bars compare each level to the worst one.`
        : "Live risk levels get a luck check once enough bets finish."} Practice years and live results are never mixed.</p>`;
  }

  function renderRecord() {
    originSeg(summaryCache.groups);
    $("record").innerHTML = record((summaryCache.groups || {})[origin]);
    $("honesty").innerHTML = honesty((summaryCache.calibration || {})[origin]);
    $("scoreboard").innerHTML = scoreboardHtml(summaryCache.scoreboard, ((summaryCache.groups || {}).paper || {}).bySpecialist,
      ((summaryCache.groups || {}).paper || {}).byTier);
    renderArena();
    const closed = ticketsCache.filter((t) => (t.origin || "paper") === origin && t.judge && t.judge.picked && t.outcome && num(t.outcome.return_pct) != null)
      .sort((a, b) => String(b.signal_date).localeCompare(String(a.signal_date)));
    $("wins").innerHTML = feed(closed.filter((t) => t.outcome.return_pct > 0));
    $("losses").innerHTML = feed(closed.filter((t) => t.outcome.return_pct <= 0));
  }

  function banners(data, run) {
    const out = [];
    if (data.sample) {
      const look = data.look || "normal";
      const link = (l, label) => {
        const q = new URLSearchParams(location.search);
        q.set("look", l);
        return `<a href="?${esc(q.toString())}" aria-current="${l === look}">${label}</a>`;
      };
      const back = data.hasRealRun ? ` <a href="/signals">Back to real data</a>.` : "";
      out.push(`<div class="ui-banner is-sample"><span class="ui-ico">🧪</span><div class="ui-banner-body">
        <div><strong>SAMPLE PREVIEW.</strong> These tickets are made up to show the layout. They are not real data, not advice, and never stored.${back}</div>
        <div class="ui-seg" role="group" aria-label="Preview look">${link("normal", "Normal day")}${link("paused", "Auto-paused day")}</div></div></div>`);
    } else if (data.samplesAvailable) {
      out.push(`<div class="ui-banner"><span class="ui-ico">🧪</span><div class="ui-banner-body">Want to see the layout with sample tickets? <a href="?sample=1">Open the preview</a>.</div></div>`);
    }
    if (!run) {
      out.push(`<div class="ui-banner"><span class="ui-ico">📭</span><div class="ui-banner-body"><b>No signal runs yet.</b> They appear here after the first push from the research PC.</div></div>`);
      return out.join("");
    }
    const h = run.health || {};
    const failed = h.run_failed || null;
    if (failed) {
      out.push(`<div class="ui-banner is-bad"><span class="ui-ico">🛑</span><div class="ui-banner-body"><b>Daily run failed at ${esc(failed.step || NA)}</b> (${day(run.asOf)}): ${esc(failed.reason || NA)}.
        No new signals from this run. Details are in <code>${esc(failed.log || "the daily log")}</code> on the research PC.</div></div>`);
    }
    const pause = h.pause || null;
    if (pause && pause.paused) {
      out.push(`<div class="ui-banner is-bad"><span class="ui-ico">⏸️</span><div class="ui-banner-body"><b>Auto-paused: ${esc((pause.reasons || []).join("; "))}.</b>
        No picks until you review. Tickets are still logged as shadow trades.${pause.resume_after ? ` Resume after ${esc(pause.resume_after)}.` : ""}</div></div>`);
    } else if (pause && num(pause.losing_streak) > 0) {
      out.push(`<div class="ui-banner is-ok"><span class="ui-ico">🟢</span><div class="ui-banner-body">Picks are live. Losing streak: <b>${esc(pause.losing_streak)}</b> (auto-pause kicks in at the configured limit).</div></div>`);
    }
    const probs = Object.entries(h.data_problems || {});
    if (probs.length) {
      out.push(`<div class="ui-banner is-warn"><span class="ui-ico">🧩</span><div class="ui-banner-body"><b>Data problem</b>: no signals for these, never a guess.
        <div>${probs.map(([k, v]) => `<span class="ui-pill is-warn">${esc(k)}</span> ${esc([].concat(v).join("; "))}`).join("<br>")}</div></div></div>`);
    }
    return out.join("");
  }

  async function load() {
    const [res, sum] = await Promise.all([fetch(withQs("/api/signals"), { headers: { Accept: "application/json" } }),
      fetch(withQs("/api/signals/summary"), { headers: { Accept: "application/json" } })]);
    if (!res.ok) throw new Error(`signals ${res.status}`);
    const data = await res.json();
    summaryCache = sum.ok ? await sum.json() : { groups: {}, calibration: {} };
    const run = data.run;
    $("banners").innerHTML = banners(data, run);
    /* Freshness guard (Phase 2 hygiene): weekdays between the run's as-of date and today in Calgary. More than one behind = STALE badge. Holidays are not known here, so it errs toward the badge, never hides it. */
    const weekdaysBehind = (asOf) => {
      const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date());
      let d = new Date(`${asOf}T12:00:00Z`), end = new Date(`${today}T12:00:00Z`), n = 0;
      if (isNaN(d) || isNaN(end)) return null;
      while (d < end) { d = new Date(d.getTime() + 86400000); const w = d.getUTCDay(); if (w !== 0 && w !== 6) n += 1; }
      return n;
    };
    const behind = run && run.asOf ? weekdaysBehind(run.asOf) : null;
    const staleBadge = behind != null && behind > 1 ? `<span class="ui-pill is-warn">⚠ STALE: run is ${behind} sessions old (Calgary date)</span>` : "";
    $("run-pills").innerHTML = run
      ? `<span class="ui-pill is-ok">📝 ${T("paper", "Pretend money only")}</span><span class="ui-pill is-info">📅 ${day(run.asOf)}</span>${staleBadge}
         <span class="ui-pill">model ${esc(run.modelVersion || NA)}</span>${run.health && num(run.health.tickers_checked) != null ? `<span class="ui-pill">${esc(run.health.tickers_checked)} stocks checked</span>` : ""}
         ${data.sample ? `<span class="ui-pill is-warn">🧪 SAMPLE</span>` : ""}`
      : `<span class="ui-pill is-ok">📝 ${T("paper", "Pretend money only")}</span>`;
    const tickets = dedupeTickets(data.tickets);
    ticketsCache = tickets;
    ticketsSample = Boolean(data.sample);
    ["h-picks", "h-others", "h-record", "h-honest", "h-results"].forEach((id) => headTag(id, ticketsSample));
    headTag("h-board", Boolean(summaryCache.scoreboard && summaryCache.scoreboard.sample));
    const latest = run ? tickets.filter((t) => t.signal_date === run.asOf && (t.origin || "paper") === (run.origin || "paper")) : [];
    const picks = latest.filter((t) => t.judge && t.judge.picked);
    const others = latest.filter((t) => !(t.judge && t.judge.picked));
    $("picks-count").textContent = run ? picks.length : "";
    $("others-count").textContent = run ? others.length : "";
    $("picks").innerHTML = picks.length ? picks.map((t) => card(t, data.sample)).join("")
      : `<div class="ui-empty"><b>NO TRADE ${run ? "today" : "yet"}.</b>${run && run.health && run.health.pause && run.health.pause.paused ? "Picks are paused; see the banner above." : "Nothing cleared the bar."}</div>`;
    $("others").innerHTML = othersRows(others);
    viewById.clear();
    picks.forEach((t) => { if (t.view) viewById.set(t.id, t.view); });
    drawCharts();
    renderRecord();
  }

  load().catch((err) => {
    $("banners").innerHTML = `<div class="ui-banner is-bad"><span class="ui-ico">⚠️</span><div class="ui-banner-body">Signals are unavailable right now (${esc(err.message)}).</div></div>`;
  });

  /* Shared with the stock list (public/signal-tickers.js): the same pick card, chart included. */
  window.SignalCards = {
    render(el, t, sample) {
      el.innerHTML = card(t, sample);
      if (t.view) { viewById.set(t.id, t.view); drawCharts(); }
    },
    stratName: (s) => STRATEGY[s] || s,
  };
})();
