/* Paper desk section on /signals (owner-only, paper only). Renders only what /api/signals/paper-desk returns:
   a missing number shows "unavailable", never a guess. Nothing is computed here. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NA = "unavailable";
  const num = (v) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const money = (v) => (num(v) == null ? NA : `${num(v) < 0 ? "-" : ""}$${Math.abs(num(v)).toFixed(2)}`);
  const pct = (v) => (num(v) == null ? NA : `${(num(v) * 100).toFixed(0)}%`);
  const tone = (v) => (num(v) == null ? "" : num(v) > 0 ? "ui-gain" : num(v) < 0 ? "ui-loss" : "");
  const pill = (c) => `<span class="ui-pill is-lg ${c === "CALL" ? "is-call" : c === "PUT" ? "is-put" : ""}">${c === "CALL" ? "▲ " : c === "PUT" ? "▼ " : ""}${esc(c)}</span>`;
  const SEAT = { live: "Live", shadow: "Challenger", retired: "Retired" };

  function cardRows(card) {
    const live = (card || []).filter((c) => c.seat === "live");
    if (!live.length) return `<div class="ui-empty"><b>No card yet.</b>It appears after the research PC runs the daily paper desk.</div>`;
    return `<div class="ui-stack">` + live.map((c) => (c.call === "NO TRADE"
      ? `<div class="ui-card"><div class="ui-card-head"><b>${esc(c.ticker)}</b> ${pill(c.call)}</div><div>${esc((c.why || []).join("; ") || "No reason recorded")}</div></div>`
      : `<div class="ui-card"><div class="ui-card-head"><b>${esc(c.ticker)}</b> ${pill(c.call)}</div>
          <div>Strike <b>${money(c.strike)}</b> · ends <b>${esc(c.expiry || NA)}</b> · entry (the ask) <b>${money(c.entry)}</b> · ${esc(c.contracts == null ? NA : c.contracts)} contract(s) · fees <b>${money(c.costs)}</b></div>
          <div>Exit: ${esc(c.exit || NA)}</div></div>`)).join("") + `</div>`;
  }

  function boardRows(rows) {
    if (!(rows || []).length) return `<div class="ui-empty"><b>No models yet.</b></div>`;
    return `<div class="ui-stack">` + rows.map((r) => `<div class="ui-card"><div class="ui-card-head"><b>${esc(r.model_id)}</b>
        <span class="ui-pill ${r.status === "retired" ? "is-bad" : r.seat === "live" ? "is-ok" : ""}">${esc(r.status === "retired" ? SEAT.retired : SEAT[r.seat] || r.seat)}</span></div>
        <div>Profit after fees <b class="${tone(r.pnl)}">${money(r.pnl)}</b> · win rate <b>${pct(r.win_rate)}</b> · finished bets <b>${esc(r.closed_trades)}</b> · open <b>${esc(r.open_trades)}</b></div>
        <div>Cash <b>${money(r.cash)}</b> · total <b>${money(r.equity)}</b></div>
        <div>Calibration (Brier, lower is better) <b>${num(r.brier) == null ? NA : num(r.brier).toFixed(3)}</b> on ${esc(r.graded_predictions)} checked calls ·
          skipped days checked: ${esc(r.no_trade_graded)}${r.no_trade_missed == null ? "" : `, ${esc(r.no_trade_missed)} were big moves we missed`}</div></div>`).join("") + `</div>`;
  }

  fetch("/api/signals/paper-desk", { headers: { Accept: "application/json" } }).then(async (res) => {
    if (res.status === 404) return;                 // nothing pushed yet: the section stays hidden
    if (!res.ok) throw new Error(String(res.status));
    const d = await res.json();
    $("paper-desk").hidden = false;
    $("desk-asof").textContent = d.as_of || "";
    $("desk-card").innerHTML = cardRows(d.card);
    $("desk-board").innerHTML = boardRows(d.scoreboard);
  }).catch(() => { /* the rest of /signals still works */ });
})();
