/* Crowd Signal page (owner-only, paper only). Renders only what the API returns: a missing number
   shows "unavailable", never a guess (CLAUDE.md rule 1). */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NA = "unavailable";
  const pct = (v, d = 0) => (v == null || !Number.isFinite(Number(v)) ? NA : `${Number(v).toFixed(d)}%`);
  const money = (v) => (v == null || !Number.isFinite(Number(v)) ? NA : `$${Number(v).toFixed(2)}`);
  const signed = (v) => (v == null || !Number.isFinite(Number(v)) ? NA : `${v > 0 ? "+" : ""}${Number(v).toFixed(1)}%`);
  const STRATEGY = {
    cp_volume_breakout: "Volume breakout", cp_near_52w_high: "Near 52-week high", cp_capitulation: "Capitulation bounce",
    cp_post_earnings_drift: "Post-earnings drift", cp_pre_earnings_runup: "Pre-earnings run-up",
    cp_iv_spread: "Call-vs-put IV spread", cp_put_call_extreme: "Put/call fear extreme",
  };
  const SPECIALIST = { expiry_7_14: "7–14 days", expiry_30_45: "30–45 days" };
  const stratName = (s) => (STRATEGY[s] ? `${STRATEGY[s]} <span class="badge tag" title="Claude-proposed strategy">Claude-proposed</span>` : esc(s || NA));
  const callBadge = (c) => `<span class="badge ${c === "CALL" ? "call" : c === "PUT" ? "put" : "none"}">${esc(c)}</span>`;

  function oddsLine(o) {
    if (!o || !o.n) return `<div class="odds muted">No past cases yet: odds unavailable.</div>`;
    const basis = o.basis === "strategy_direction" ? "this setup, same direction" : o.basis === "strategy" ? "this setup, both directions" : "all setups in this expiry";
    const thin = o.enough ? "" : ` <strong class="loss">Too few cases to pick.</strong>`;
    const f = o.fire || {};
    return `<div class="odds">Clears breakeven <b>${pct(o.breakeven)}</b> · Doubles <b>${pct(o.double)}</b> · Loses most <b>${pct(o.lose_most)}</b><br>
      <span class="muted">Expected after costs ${signed(o.expected_profit_pct)} · from ${o.n} past cases (${esc(basis)})${thin}</span><br>
      <span class="fire">🔥 If you'd held: 2x ${pct(f.x2)} · 3x ${pct(f.x3)} · 5x ${pct(f.x5)} (from ${f.n ?? 0} past cases)</span></div>`;
  }

  function card(t) {
    const c = t.contract || {};
    const k = t.checker || {};
    const p = t.personality || {};
    return `<article class="sig-card">
      <h3>${esc(t.ticker)} ${callBadge(t.call)} ${p.label ? `<span class="badge tag" title="How much it usually moves">${esc(p.label)}</span>` : ""}
        ${t.judge && t.judge.conflict ? `<span class="badge put" title="Another specialist pointed the other way">conflict</span>` : ""}</h3>
      <div class="muted">${esc(t.desk)} desk · ${esc(SPECIALIST[t.specialist] || t.specialist)} · ${stratName(t.strategy)} · signal ${esc(t.signal_date)}</div>
      ${oddsLine(t.odds)}
      <dl class="kv">
        <dt>Contract</dt><dd>${c.strike != null ? `$${esc(c.strike)} ${c.type === "C" ? "call" : "put"}, expires ${esc(c.expiry)} (${esc(c.dte)} days)` : NA}</dd>
        <dt>Quote</dt><dd>bid ${money(c.bid)} / ask ${money(c.ask)} on ${esc(c.quote_date || NA)}</dd>
        <dt>Cost (1 contract)</dt><dd>${money(k.cost_per_contract)} — the most it can lose</dd>
        <dt>Breakeven</dt><dd>${money(k.breakeven_price)} (${signed(k.move_needed_pct)} from ${money(t.underlying_close)})</dd>
        <dt>Sell at</dt><dd>${money(k.target_value)} a share (double) · stop ${money(k.stop_value)}</dd>
        <dt>Premium above intrinsic</dt><dd>${money(k.tax_per_share)} a share (${pct(k.tax_pct_of_premium)} of the price), about ${money(k.tax_per_day)} a day</dd>
        <dt>Spread</dt><dd>${pct(k.spread_pct, 1)}</dd>
      </dl>
      ${t.status !== "open" ? `<p class="muted">Status: ${esc(t.status)}${t.outcome ? ` · ${esc(t.outcome.result)} ${signed(t.outcome.return_pct)}` : ""}</p>` : ""}
    </article>`;
  }

  function shadowTable(rows) {
    if (!rows.length) return `<p class="muted">None.</p>`;
    return `<table class="sig"><thead><tr><th>Date</th><th>Ticker</th><th>Call</th><th>Expiry</th><th>Setup</th><th>Why not picked</th><th>Result</th></tr></thead><tbody>${rows
      .map((t) => `<tr><td>${esc(t.signal_date)}</td><td>${esc(t.ticker)}</td><td>${callBadge(t.call)}${t.judge && t.judge.conflict ? " ⚠" : ""}</td>
        <td>${esc(SPECIALIST[t.specialist] || t.specialist)}</td><td>${stratName(t.strategy)}</td><td>${esc((t.judge && t.judge.reason) || t.no_trade_reason || "")}</td>
        <td>${t.outcome ? (t.outcome.result === "no_trade" ? `stock ${signed(t.outcome.underlying_move_pct)}` : `${esc(t.outcome.result)} ${signed(t.outcome.return_pct)}`) : esc(t.status)}</td></tr>`)
      .join("")}</tbody></table>`;
  }

  function record(groups) {
    const names = Object.keys(groups || {});
    if (!names.length) return `<p class="muted">No closed tickets yet.</p>`;
    return names.map((g) => {
      const r = groups[g];
      const rate = r.trades ? (r.wins / r.trades) * 100 : null;
      const spec = Object.entries(r.bySpecialist || {}).map(([k, v]) => `<tr><td>${esc(SPECIALIST[k] || k)}</td><td>${v.trades}</td><td>${pct(v.trades ? (v.wins / v.trades) * 100 : null)}</td><td>${signed(v.avgReturnPct)}</td></tr>`).join("");
      return `<h3>${g === "backtest" ? "Backtest" : "Live paper"}</h3>
        <dl class="kv"><dt>Picked trades closed</dt><dd>${r.trades} (${r.open} still open)</dd>
        <dt>Win rate</dt><dd>${pct(rate)}</dd><dt>Doubled</dt><dd>${r.doubled}</dd>
        <dt>Average after costs</dt><dd>${signed(r.avgReturnPct)}</dd><dt>Worst</dt><dd>${signed(r.worstReturnPct)}</dd>
        <dt>Shadow trades</dt><dd>${r.shadow.trades} closed, average ${signed(r.shadow.avgReturnPct)}</dd>
        <dt>NO TRADE calls</dt><dd>${r.noTrade}</dd></dl>
        ${spec ? `<table class="sig"><thead><tr><th>Specialist</th><th>Trades</th><th>Win rate</th><th>Average</th></tr></thead><tbody>${spec}</tbody></table>` : ""}`;
    }).join("");
  }

  function calTable(cal) {
    const groups = Object.entries(cal || {});
    if (!groups.length) return "";
    const NAMES = { breakeven: "Clears breakeven", double: "Doubles" };
    return `<h3>Honesty check</h3><p class="muted">When a ticket says X%, it should happen about X% of the time.</p>` +
      groups.map(([g, lines]) => Object.entries(lines).map(([line, rows]) => `<h4>${g === "backtest" ? "Backtest" : "Live paper"} · ${esc(NAMES[line] || line)}</h4>
        <table class="sig"><thead><tr><th>Said</th><th>Cases</th><th>Said on average</th><th>Happened</th></tr></thead><tbody>${rows
          .map((r) => `<tr><td>${esc(r.bin)}%</td><td>${r.n}</td><td>${pct(r.statedAvg, 1)}</td><td>${pct(r.actual, 1)}</td></tr>`).join("")}</tbody></table>`).join("")).join("");
  }

  function list(rows) {
    if (!rows.length) return `<p class="muted">None yet.</p>`;
    return rows.map((t) => `<div class="muted">${esc(t.signal_date)} ${esc(t.ticker)} ${esc(t.call)} · ${esc(t.outcome.result)} <b class="${t.outcome.return_pct > 0 ? "gain" : "loss"}">${signed(t.outcome.return_pct)}</b>${t.note ? ` · “${esc(t.note)}”` : ""}</div>`).join("");
  }

  async function load() {
    const [res, sum] = await Promise.all([fetch("/api/signals", { headers: { Accept: "application/json" } }),
      fetch("/api/signals/summary", { headers: { Accept: "application/json" } })]);
    if (!res.ok) throw new Error(`signals ${res.status}`);
    const data = await res.json();
    const summary = sum.ok ? await sum.json() : { groups: {} };
    const run = data.run;
    const banner = $("banner");
    if (!run) {
      banner.textContent = "No signal runs yet. They appear here after the first push from the research PC.";
    } else {
      const probs = Object.entries((run.health && run.health.data_problems) || {});
      const pause = (run.health && run.health.pause) || null;
      banner.className = `sig-banner${probs.length || (pause && pause.paused) ? " bad" : ""}`;
      banner.innerHTML = `Last run <b>${esc(run.asOf)}</b> · model ${esc(run.modelVersion || NA)} · received ${esc(run.receivedAt)}` +
        (pause && pause.paused ? `<br><b>Auto-paused</b>: ${esc(pause.reasons.join("; "))}. No picks until you review (tickets are still logged as shadow trades).` : "") +
        (probs.length ? `<br><b>Data problem</b> (no signals for these, never a guess): ${probs.map(([k, v]) => `${esc(k)}: ${esc(v.join("; "))}`).join(" · ")}` : "");
    }
    const tickets = data.tickets || [];
    const latest = run ? tickets.filter((t) => t.signal_date === run.asOf) : [];
    const picks = latest.filter((t) => t.judge && t.judge.picked);
    $("picks").innerHTML = picks.length ? picks.map(card).join("") : `<p class="muted">NO TRADE today.</p>`;
    $("shadows").innerHTML = shadowTable(tickets.filter((t) => !(t.judge && t.judge.picked)).slice(0, 100));
    $("record").innerHTML = record(summary.groups) + calTable(summary.calibration);
    const closed = tickets.filter((t) => t.judge && t.judge.picked && t.outcome && Number.isFinite(t.outcome.return_pct));
    $("wins").innerHTML = list(closed.filter((t) => t.outcome.return_pct > 0).slice(0, 30));
    $("losses").innerHTML = list(closed.filter((t) => t.outcome.return_pct <= 0).slice(0, 30));
  }

  load().catch((err) => { $("banner").className = "sig-banner bad"; $("banner").textContent = `Signals are unavailable right now (${err.message}).`; });
})();
