/* Interactive price chart for one stock (from /api/events doc.charts[ticker]). Display only; nothing here is a model.
   One finger dragged sideways scrubs a crosshair (a readout bar shows date, close, day move, fear and any event); two fingers
   pinch to zoom; double-tap resets; pills pick 1W to All. Dots on dashed lines = dated anchors (Earnings, Macro, OPEX, Speaker, Filing,
   Policy), hollow when still ahead; every marker is a finger-sized button (opts.onAnchor), hover titles are a bonus.
   Right of the last close sits the future zone: a symmetric 5-session swing band from the stock's own recent volatility, scaled by
   how often past bands really held (coneCheck), plus dashed lines at the guess's own big-move size. No up/down arrow, direction stays 50/50.
   Layer chips (Market Fear, vs SMH/SPY, Volume) only appear when the snapshot carries that series. Date axis: a tick per month.
   Text is set with textContent / SVG attributes only. */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var FRAMES = [["1W", 5], ["2W", 10], ["1M", 21], ["3M", 63], ["6M", 126], ["1Y", 252], ["All", 0]];
  var HORIZON = 5, VOLWIN = 60, TARGET = 0.68;                         // one-sigma band should hold about 68% of the time
  var FEAR_BANDS = [[0, 15, "#1c3a2c", "Calm"], [15, 25, "#2a3050", "Normal"], [25, 30, "#3a3220", "Elevated"], [30, 99, "#3a2222", "High"]];

  function sv(tag, attrs, parent) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }
  function h(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  /* one marker shape per date type (same as the tag shapes): Earnings circle, Macro diamond, OPEX triangle, Speaker star, Filing square, Policy hexagon */
  function markerPath(kind, x, y, r) {
    var i, p = [];
    if (kind === "macro") return "M" + x + " " + (y - r - 2) + " L" + (x + r + 2) + " " + y + " L" + x + " " + (y + r + 2) + " L" + (x - r - 2) + " " + y + "Z";
    if (kind === "opex") return "M" + x + " " + (y - r - 1) + " L" + (x + r + 2) + " " + (y + r) + " L" + (x - r - 2) + " " + (y + r) + "Z";
    if (kind === "speaker") { for (i = 0; i < 10; i++) { var rr = i % 2 ? r * 0.55 : r + 3, an = -Math.PI / 2 + i * Math.PI / 5; p.push((i ? "L" : "M") + (x + rr * Math.cos(an)).toFixed(1) + " " + (y + rr * Math.sin(an)).toFixed(1)); } return p.join(" ") + "Z"; }
    if (kind === "policy") { for (i = 0; i < 6; i++) { var a2 = i * Math.PI / 3; p.push((i ? "L" : "M") + (x + (r + 2) * Math.cos(a2)).toFixed(1) + " " + (y + (r + 2) * Math.sin(a2)).toFixed(1)); } return p.join(" ") + "Z"; }
    if (kind === "news") return "M" + (x - 2) + " " + (y - r - 2) + " h4 v" + (2 * r + 4) + " h-4Z";
    if (kind === "filing" || kind === "other") return "M" + (x - r) + " " + (y - r) + " h" + 2 * r + " v" + 2 * r + " h-" + 2 * r + "Z";
    return null;                                                                       // earnings: a circle
  }
  function kindColor(kind) { var K = window.Anchors && window.Anchors.KINDS; return (K && K[kind] ? K[kind].color : "#8a96b0"); }
  function dayDiff(a, b) { return Math.round((new Date(b + "T12:00:00Z") - new Date(a + "T12:00:00Z")) / 86400000); }
  /* round price ticks: about `want` of them, on 1, 2, 2.5, 5 x 10^n steps */
  function niceTicks(lo, hi, want) {
    var raw = (hi - lo) / want, mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), step = mag, c = [1, 2, 2.5, 5, 10], j;
    for (j = 0; j < c.length; j++) { step = c[j] * mag; if (step >= raw) break; }
    var out = [], v = Math.ceil(lo / step) * step;
    for (; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
    return out;
  }
  function pctRank(arr, v) { var n = 0, m = 0; arr.forEach(function (x) { if (x != null) { m++; if (x < v) n++; } }); return m ? Math.round(n / m * 100) : 0; }
  function usd(v) { return "$" + (v >= 100 ? v.toFixed(0) : v.toFixed(2)); }
  function sgn(x, d) { return (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(d == null ? 1 : d) + "%"; }

  /* ---------- the swing band and its honesty check (pure, tested) ---------- */
  function sigmaAt(close, t) {                                          // stdev of the last VOLWIN daily log returns before index t
    var r = [], j;
    for (j = t - VOLWIN; j < t; j++) r.push(Math.log(close[j + 1] / close[j]));
    var m = r.reduce(function (p, q) { return p + q; }, 0) / r.length;
    return Math.sqrt(r.reduce(function (p, q) { return p + (q - m) * (q - m); }, 0) / (r.length - 1));
  }
  /* coneCheck(close, thr): walks every past day t with enough history, asks whether the next HORIZON-session move ended inside
     +/- one sigma of the volatility known at t. Calibration factor k is the TARGET-quantile of |move| / sigma, learned on the first
     70% of windows only; coverage is then reported on the LAST 30% (out of sample), so it is not marked on its own homework.
     Windows overlap, so the independent count is about n / HORIZON; the page says so. */
  function coneCheck(close, thr) {
    var z = [], mv = [], t, N = close.length;   /* mv = 5-session |move| in units of the stock's normal daily move, the same units as the guess's big-move line */
    for (t = VOLWIN; t + HORIZON < N; t++) {
      if (close.slice(t - VOLWIN, t + HORIZON + 1).some(function (x) { return x == null || !(x > 0); })) continue;
      var s = sigmaAt(close, t) * Math.sqrt(HORIZON), m = Math.abs(Math.log(close[t + HORIZON] / close[t]));
      if (!(s > 0)) continue;
      z.push(m / s); mv.push(m / (s / Math.sqrt(HORIZON)));
    }
    var n = z.length;
    if (n < 30) return { n: n, enough: false };
    var cut = Math.floor(n * 0.7), train = z.slice(0, cut).sort(function (a, b) { return a - b; });
    var k = Math.max(1, train[Math.min(train.length - 1, Math.floor(TARGET * train.length))]);
    var kIn = Math.max(0.3, train[Math.min(train.length - 1, Math.floor(0.5 * train.length))]);     // inner band: the same method at 50%
    var test = z.slice(cut), raw = 0, cal = 0, big = null, i;
    for (i = 0; i < test.length; i++) { if (test[i] <= 1) raw++; if (test[i] <= k) cal++; }
    if (thr != null) { big = 0; for (i = cut; i < n; i++) if (mv[i] > thr) big++; big = big / test.length; }
    return { enough: true, n: n, nTest: test.length, indep: Math.round(n / HORIZON), k: k, kIn: kIn, rawCoverage: raw / test.length, calCoverage: cal / test.length, bigShare: big, target: TARGET };
  }

  /* ---------- better band: three volatility estimates, an earnings-week stretch, picked on held-out history (pure, tested) ---------- */
  var LAMBDA = 0.94, ALPHA = 0.32, SWITCH_GAIN = 0.02;                   // EWMA decay (RiskMetrics daily); the 68% band misses 32% of the time; a new method must beat the plain band by 2% before it is used
  function logRets(close) { var r = [], j; for (j = 1; j < close.length; j++) r.push(close[j] > 0 && close[j - 1] > 0 ? Math.log(close[j] / close[j - 1]) : 0); return r; }
  function ewmaSeries(r) {                                               // sig2[t] = the EWMA variance known after return t (index into r), seeded with the first 30 returns
    var out = [], v = 0, j;
    for (j = 0; j < 30 && j < r.length; j++) v += r[j] * r[j]; v = v / Math.max(1, Math.min(30, r.length));
    for (j = 0; j < r.length; j++) { v = LAMBDA * v + (1 - LAMBDA) * r[j] * r[j]; out.push(v); }
    return out;
  }
  function median(a) { var b = a.slice().sort(function (x, y) { return x - y; }); return b.length ? b[Math.floor(b.length / 2)] : null; }
  function quant(sorted, p) { return sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))]; }
  function intervalScore(m, a) { return 2 * a + (2 / ALPHA) * Math.max(0, Math.abs(m) - a); }   // Gneiting-Raftery interval score of a symmetric band +/-a: width plus a penalty for every miss, lower is better
  /* bandEval(close, dates, earnDates): earnDates = past earnings anchor dates (ISO). Returns the chosen method and its calibration, or {enough:false}. */
  function bandEval(close, dates, earnDates) {
    var N = close.length, r = logRets(close), ew = ewmaSeries(r), t, rows = [];
    var isEarn = {}; (earnDates || []).forEach(function (d) { isEarn[d] = 1; });
    for (t = VOLWIN; t + HORIZON < N; t++) {
      if (close.slice(t - VOLWIN, t + HORIZON + 1).some(function (x) { return x == null || !(x > 0); })) continue;
      var flat = sigmaAt(close, t), ewv = Math.sqrt(ew[t - 1]), m = Math.log(close[t + HORIZON] / close[t]), ev = false, ed = null, q;
      for (q = 1; q <= HORIZON; q++) if (isEarn[dates[t + q]]) { ev = true; ed = dates[t + q]; }
      if (!(flat > 0) || !(ewv > 0)) continue;
      rows.push({ m: m, ev: ev, ed: ed, s: { flat60: flat, ewma: ewv, blend: (flat + ewv) / 2 } });
    }
    var n = rows.length; if (n < 100) return { enough: false, n: n };
    var c1 = Math.floor(n * 0.5), c2 = Math.floor(n * 0.7), names = ["flat60", "ewma", "blend"], out = { enough: true, n: n, nTest: n - c2, indep: Math.round(n / HORIZON), cmp: {} };
    /* earnings-week stretch: how much bigger the typical move runs in a window with earnings, learned on the first 70% (train + choose), only if >= 8 such windows */
    function stretch(upto, nm) {
      var e = [], q2 = [], seen = {}, nd = 0; rows.slice(0, upto).forEach(function (x) { var z = Math.abs(x.m) / (x.s[nm] * Math.sqrt(HORIZON)); (x.ev ? e : q2).push(z); if (x.ed && !seen[x.ed]) { seen[x.ed] = 1; nd++; } });
      if (nd < 8 || q2.length < 20) return { mult: 1, nEv: nd };      /* needs 8 different past earnings dates, not 8 overlapping windows */
      return { mult: Math.min(2.5, Math.max(1, median(e) / median(q2))), nEv: nd };
    }
    function fit(nm, upto) {                                             // k at 68% and 50%, from windows [0, upto), with the earnings stretch removed from event windows
      var st = stretch(upto, nm), z = rows.slice(0, upto).map(function (x) { return Math.abs(x.m) / (x.s[nm] * Math.sqrt(HORIZON) * (x.ev ? st.mult : 1)); }).sort(function (a, b) { return a - b; });
      return { k: Math.max(1, quant(z, TARGET)), kIn: Math.max(0.3, quant(z, 0.5)), mult: st.mult, nEv: st.nEv };
    }
    function score(nm, f, from, to) {
      var tot = 0, hit = 0, i, c = 0;
      for (i = from; i < to; i++) { var x = rows[i], a = f.k * x.s[nm] * Math.sqrt(HORIZON) * (x.ev ? f.mult : 1); tot += intervalScore(x.m, a); if (Math.abs(x.m) <= a) hit++; c++; }
      return { is: tot / c, cover: hit / c };
    }
    var valid = {}; names.forEach(function (nm) { var f = fit(nm, c1); valid[nm] = score(nm, f, c1, c2); });
    var best = "flat60";
    names.forEach(function (nm) { if (nm !== "flat60" && valid[nm].is < valid[best].is * (best === "flat60" ? 1 - SWITCH_GAIN : 1)) best = nm; });
    names.forEach(function (nm) { var f = fit(nm, c2), sc = score(nm, f, c2, n); out.cmp[nm] = { is: sc.is, cover: sc.cover, k: f.k }; });
    var fb = fit(best, c2); out.method = best; out.k = fb.k; out.kIn = fb.kIn; out.mult = fb.mult; out.nEv = fb.nEv;
    out.test = out.cmp[best]; out.base = out.cmp.flat60; out.gain = 1 - out.test.is / out.base.is;   // positive = tighter-and-safer than the plain 60-day band on the last 30% (never used to choose)
    out.meanZ = rows.slice(0, c2).reduce(function (p, x) { return p + Math.abs(x.m) / (x.s[best] * Math.sqrt(HORIZON) * (x.ev ? fb.mult : 1)); }, 0) / c2;   // typical |move| in sigma units, for the options comparison
    var last = N - 1; out.sigma = { flat60: sigmaAt(close, last), ewma: Math.sqrt(ewmaSeries(r)[r.length - 1]) }; out.sigma.blend = (out.sigma.flat60 + out.sigma.ewma) / 2;
    out.sig = out.sigma[best];
    return out;
  }
  function sessionsBetween(d0, d1) { var d = new Date(d0 + "T12:00:00Z"), e = new Date(d1 + "T12:00:00Z"), n = 0; while (d < e) { d = new Date(d.getTime() + 86400000); if (d.getUTCDay() % 6) n++; } return n; }

  /* the q-th weekday after a date (exchange holidays are not known here, so it is a weekday estimate) */
  function weekdayAfter(date, q) { var d = new Date(date + "T12:00:00Z"), n = 0; while (n < q) { d = new Date(d.getTime() + 86400000); if (d.getUTCDay() % 6) n++; } return d.toISOString().slice(0, 10); }
  /* rangeFor(ch, earnNext): the same 5-session 68% band the Stock chart draws, as one line for a card. ch = {dates, close, anchors}. earnNext = ISO date of the next earnings, if any. Returns null without 62+ closes. */
  /* what the options market's one-sigma move is over the next 5 sessions (7 calendar days): price x IV x sqrt(days/365). Display only. */
  function optionsMove(iv) { return iv && iv.atm_iv > 0 ? iv.atm_iv * Math.sqrt(7 / 365) * 100 : null; }
  function rangeFor(ch, earnNext) {
    var N = ch && ch.close ? ch.close.length : 0; if (N < VOLWIN + 2) return null;
    var last = ch.close[N - 1]; if (!(last > 0)) return null;
    var earnPast = (ch.anchors || []).filter(function (a) { return a.kind === "earnings" && a.date <= ch.dates[N - 1]; }).map(function (a) { return a.date; });
    var BE = N > VOLWIN + HORIZON + 100 ? bandEval(ch.close, ch.dates, earnPast) : { enough: false };
    var sig = sigmaAt(ch.close, N - 1), k = 1, cal = false;
    if (BE.enough) { sig = BE.sig; k = BE.k; cal = true; var sb = earnNext ? sessionsBetween(ch.dates[N - 1], earnNext) : 0; if (sb >= 1 && sb <= HORIZON) sig *= BE.mult; }
    else { var c0 = N > VOLWIN + HORIZON + 30 ? coneCheck(ch.close, null) : { enough: false }; if (c0.enough) { k = c0.k; cal = true; } }
    if (!(sig > 0)) return null;
    var w = sig * Math.sqrt(HORIZON) * k;
    return { lo: last * Math.exp(-w), hi: last * Math.exp(w), pct: (Math.exp(w) - 1) * 100, to: weekdayAfter(ch.dates[N - 1], HORIZON), calibrated: cal, last: last, lastDate: ch.dates[N - 1] };
  }

  /** mount(host, ch, opts): ch = doc.charts[ticker]. opts: ticker, narrow, anchors, onAnchor(a), thr, today (ISO), fear {dates, close}, bench {SPY|SMH: {dates, close}}. */
  function mount(host, ch, opts) {
    opts = opts || {};
    host.textContent = "";
    var N = ch.close.length;
    if (N < 3) return false;
    var S = { k: Math.min(63, N), layers: {}, scrub: null, sel: null };
    var cone = N > VOLWIN + HORIZON + 30 ? coneCheck(ch.close, opts.thr) : { enough: false, n: 0 };
    var earnPast = [], earnNext = null;
    (opts.anchors || []).forEach(function (a) { if (a.kind === "earnings") { if (a.upcoming) { if (!earnNext || a.date < earnNext) earnNext = a.date; } else earnPast.push(a.date); } });
    var BE = N > VOLWIN + HORIZON + 100 ? bandEval(ch.close, ch.dates, earnPast) : { enough: false };
    if (BE.enough) cone = Object.assign({}, cone, { k: BE.k, kIn: BE.kIn, calCoverage: BE.test.cover, nTest: BE.nTest, n: BE.n });
    var earnSoon = BE.enough && earnNext && sessionsBetween(ch.dates[N - 1], earnNext) >= 1 && sessionsBetween(ch.dates[N - 1], earnNext) <= HORIZON;
    var SIG = N > VOLWIN + 1 ? sigmaAt(ch.close, N - 1) : null, LASTC = ch.close[N - 1];
    var BSIG = SIG && BE.enough ? BE.sig * (earnSoon ? BE.mult : 1) : SIG;
    /* the swing band q sessions after the last close (q = 1..HORIZON): 68% and, when the check passed, the 50% core */
    function bandAt(q) {
      if (!SIG || !(LASTC > 0)) return null;
      var w = BSIG * Math.sqrt(q), k68 = cone.enough ? cone.k : 1;
      return { lo: LASTC * Math.exp(-w * k68), hi: LASTC * Math.exp(w * k68), lo50: cone.enough ? LASTC * Math.exp(-w * cone.kIn) : null, hi50: cone.enough ? LASTC * Math.exp(w * cone.kIn) : null };
    }
    /* the q-th weekday after the last close (exchange holidays are not known here, so a future date is a weekday estimate) */
    function futDate(q) {
      var d = new Date(ch.dates[N - 1] + "T12:00:00Z"), n = 0;
      while (n < q) { d = new Date(d.getTime() + 86400000); if (d.getUTCDay() % 6) n++; }
      return d.toISOString().slice(0, 10);
    }
    /* one plain paragraph: which volatility estimate the band uses and how it did on held-out history, the earnings stretch, and our typical move next to the options market's */
    function methodNote(lastC) {
      if (!BE.enough) return "";
      var NM = { flat60: "the plain 60-day average", ewma: "a recent-days-weigh-more average (EWMA)", blend: "a mix of the 60-day and recent-days averages" }, t = " Band method: " + NM[BE.method] + ", chosen on older data and scored on newer data";
      t += BE.method === "flat60" ? " (the newer methods did not beat it by 2%)" : ", " + (BE.gain >= 0 ? Math.round(BE.gain * 100) + "% better" : Math.round(-BE.gain * 100) + "% worse") + " than the plain band on the last " + BE.nTest + " windows";
      t += ". Held out, it contained " + Math.round(BE.test.cover * 100) + "% of moves (aim 68%).";
      if (BE.mult > 1) t += " Weeks with earnings ran " + BE.mult.toFixed(1) + "\u00d7 normal in this stock\u2019s history (" + BE.nEv + " weeks)" + (earnSoon ? ", so the band is stretched by that for the earnings on " + earnNext + "." : ".");
      var om = optionsMove(opts.iv);
      if (om != null) t += " Model \u00b1" + ((Math.exp(BSIG * Math.sqrt(HORIZON) * cone.k) - 1) * 100).toFixed(1) + "% vs options \u00b1" + om.toFixed(1) + "% (IV " + (opts.iv.atm_iv * 100).toFixed(0) + "% for the " + opts.iv.expiry + " expiry, scaled to 5 sessions; Yahoo, mid-day " + opts.iv.asof + ").";
      var im = opts.implied;
      if (im && im.pct != null && im.to) {
        var m = Math.max(1, Math.min(20, sessionsBetween(ch.dates[N - 1], im.to))), ours = BE.meanZ * BSIG * Math.sqrt(m) * 100;   // our typical absolute move to the same date, same kind of number as an options straddle
        t += " Typical move to " + im.to + ": ours about \u00b1" + ours.toFixed(1) + "%, the options market about \u00b1" + im.pct.toFixed(1) + "%. We have no history of past option prices, so we cannot say which is right yet.";
      }
      return t;
    }
    var narrow = !!opts.narrow, VW = narrow ? 520 : 900;
    var layerDefs = [];
    if (opts.fear && opts.fear.close && opts.fear.close.length) layerDefs.push(["fear", "VIX", "Fear index"]);
    if (opts.vxn && opts.vxn.close && opts.vxn.close.length) layerDefs.push(["vxn", "VXN", "Tech fear index"]);
    var bk = Object.keys(opts.bench || {});
    if (bk.length) layerDefs.push(["bench", "vs " + (opts.bench.SMH ? "SMH" : bk[0]), opts.bench.SMH ? "Chip stocks fund" : "S&P 500 fund"]);
    if ((ch.volume_flags || []).length || (ch.vol || []).some(function (v) { return v != null; })) layerDefs.push(["vol", "Volume", "Busy days"]);
    if (opts.insiders && opts.insiders.length) layerDefs.push(["ins", "Insiders", "Form 4 buys, sales"]);

    var pills = h("div", "ec-pills");
    var ro = h("div", "ec-readout"); ro.setAttribute("aria-live", "polite");
    var wrap = h("div", "ec-wrap");
    var chips = h("div", "ec-chips");
    var insNote = h("p", "ec-hint", "▲ buy · ▼ sale · hollow = not a fresh choice: a pre-scheduled 10b5-1 sale, a sale to cover tax on vested shares, or a staff share-plan buy. SEC Form 4."); insNote.hidden = true;
    var bandNote = h("p", "ec-hint ec-band");
    var asof = h("p", "ec-hint ec-asof");
    var hint = h("p", "ec-hint", "Drag to read · pinch to zoom · double-tap resets");
    host.appendChild(pills); host.appendChild(ro); host.appendChild(wrap);
    if (layerDefs.length) host.appendChild(chips);
    host.appendChild(insNote); host.appendChild(bandNote); host.appendChild(asof); host.appendChild(hint);
    /* tap a term for its one-sentence plain definition (shared glossary bubble) */
    var AS0 = window.AiStack;
    if (AS0 && AS0.termBtn) {
      var tl = [];
      if (opts.vxn && opts.vxn.close && opts.vxn.close.length) tl.push(["VXN", "vxn"]);
      if (opts.fear && opts.fear.close && opts.fear.close.length) tl.push(["VIX", "vix"]);
      if (opts.insiders && opts.insiders.length) tl.push(["Form 4", "form4"]);
      if (optionsMove(opts.iv) != null) { tl.push(["IV", "iv"]); tl.push(["Expected move", "expectedMove"]); }
      if (tl.length) {
        var tp = h("p", "ec-hint ec-terms", "Tap a word: ");
        tl.forEach(function (x, i) { if (i) tp.appendChild(document.createTextNode(" \u00B7 ")); tp.appendChild(AS0.termBtn(x[0], x[1])); });
        host.appendChild(tp);
      }
    }

    FRAMES.forEach(function (f) {
      var b = h("button", "ec-pill", f[0]); b.type = "button";
      b.dataset.k = String(f[1] || N);
      b.addEventListener("click", function () { S.k = Math.min(N, f[1] || N); S.scrub = null; draw(); });
      pills.appendChild(b);
    });
    layerDefs.forEach(function (L) {
      var b = h("button", "ec-pill ec-layer"); b.type = "button"; b.setAttribute("aria-pressed", "false");
      var lw = h("span", "an-term"); lw.appendChild(h("b", null, L[1])); if (L[2]) lw.appendChild(h("small", null, L[2])); b.appendChild(lw);
      b.addEventListener("click", function () { S.layers[L[0]] = !S.layers[L[0]]; insNote.hidden = !S.layers.ins; b.setAttribute("aria-pressed", S.layers[L[0]] ? "true" : "false"); draw(); });
      chips.appendChild(b);
    });

    function fearAt(date, series) {
      var f = series || opts.fear; if (!f) return null;
      var i = f.dates.indexOf(date);
      if (i < 0) { for (var q = f.dates.length - 1; q >= 0; q--) if (f.dates[q] <= date) { i = q; break; } }
      return i >= 0 ? f.close[i] : null;
    }
    function band(v) { for (var q = 0; q < FEAR_BANDS.length; q++) if (v < FEAR_BANDS[q][1]) return FEAR_BANDS[q][3]; return "High"; }

    function readout(i) {
      ro.textContent = "";
      if (i >= N) {                                   // scrubbing into the future zone: the band for that session, no price, no direction
        var q = i - (N - 1), bb = bandAt(q), fd = futDate(q);
        ro.appendChild(h("span", "ec-ro-d", window.Anchors ? window.Anchors.full(fd) : fd));
        ro.appendChild(h("b", "ec-ro-p", bb ? usd(bb.lo) + " to " + usd(bb.hi) : "n/a"));
        ro.appendChild(h("span", "ec-ro-t", "68% band, " + q + (q === 1 ? " session" : " sessions") + " out" + (bb && bb.lo50 != null ? " · core 50%: " + usd(bb.lo50) + " to " + usd(bb.hi50) : "") + " · direction 50/50"));
        var fe = (opts.anchors || []).filter(function (a) { return a.date === fd; })[0];
        if (fe) ro.appendChild(h("span", "ec-ro-e", fe.title));
        return;
      }
      var d = ch.dates[i], p = ch.close[i], pv = i > 0 ? ch.close[i - 1] : null;
      ro.appendChild(h("span", "ec-ro-d", window.Anchors ? window.Anchors.full(d) : d));
      ro.appendChild(h("b", "ec-ro-p", p == null ? "n/a" : "$" + p.toFixed(2)));
      if (p != null && pv != null) { var c = (p / pv - 1) * 100; ro.appendChild(h("span", "ec-ro-c " + (c >= 0 ? "up" : "dn"), sgn(c))); }
      if (S.layers.fear) { var fv = fearAt(d); if (fv != null) ro.appendChild(h("span", "ec-ro-t", "VIX " + fv.toFixed(1) + " · " + band(fv))); }
      if (S.layers.vxn) { var xv = fearAt(d, opts.vxn); if (xv != null) ro.appendChild(h("span", "ec-ro-t", "VXN " + xv.toFixed(1) + " · higher than " + pctRank(opts.vxn.close, xv) + "% of the past 2 years")); }
      var ev = (opts.anchors || []).filter(function (a) { return a.date === d; })[0];
      if (ev) ro.appendChild(h("span", "ec-ro-e", ev.title));
    }

    function draw() {
      wrap.textContent = "";
      var k = Math.min(S.k, N), a0 = N - k, FUT = k <= 10 ? 10 : 15, e0 = N - 1 + FUT;
      Array.prototype.forEach.call(pills.children, function (b) { b.setAttribute("aria-pressed", String(+b.dataset.k === k || (b.textContent === "All" && k === N)) ); });
      var shortD = function (d) { return window.Anchors ? window.Anchors.short(d) : d; }, lastOf = function (arr) { return arr && arr.length ? arr[arr.length - 1] : null; };
      var parts = ["Price " + shortD(ch.dates[N - 1])];
      if (S.layers.fear && opts.fear) parts.push("VIX " + shortD(lastOf(opts.fear.dates)) + " (FRED)");
      if (S.layers.vxn && opts.vxn) parts.push("VXN " + shortD(lastOf(opts.vxn.dates)) + " (FRED, source CBOE)");
      if (S.layers.bench && bk.length) parts.push("vs " + (opts.bench.SMH ? "SMH" : bk[0]) + " " + shortD(lastOf((opts.bench.SMH || opts.bench[bk[0]]).dates)));
      if (S.layers.vol) parts.push("Volume " + shortD(ch.dates[N - 1]));
      if (S.layers.ins && opts.insiders && opts.insiders.length) parts.push("Insiders through " + shortD(opts.insiders[opts.insiders.length - 1].date) + " (SEC Form 4)");
      asof.textContent = "Data as of: " + parts.join(" · "); bandNote.textContent = "";
      var strips = [];
      if (S.layers.fear) strips.push("fear");
      if (S.layers.vxn) strips.push("vxn");
      var SH = 50, PH = 250, VOLH = S.layers.vol ? 26 : 0, AX = 30, T0 = 8, L = narrow ? 46 : 52, R = 10;
      var H = 10 + PH + VOLH + strips.length * (SH + 8) + AX;
      var X = function (i) { return L + (i - a0) / (e0 - a0) * (VW - L - R); };
      var svg = sv("svg", { viewBox: "0 0 " + VW + " " + H, width: "100%", role: "img", "aria-label": (opts.ticker || "") + " price chart with dated events and a 5-session swing band", style: "touch-action:pan-y;user-select:none;-webkit-user-select:none" }, wrap);
      var lastC = ch.close[N - 1];
      var sig = N > VOLWIN + 1 ? sigmaAt(ch.close, N - 1) : null, bsig = sig ? BSIG : null;   // sig = the stock's normal day (guess units); bsig = the swing band's own volatility
      var kmul = cone.enough ? cone.k : 1;
      var vis = [], i;
      for (i = a0; i < N; i++) if (ch.close[i] != null) vis.push(ch.close[i]);
      var lo = Math.min.apply(0, vis), hi = Math.max.apply(0, vis);
      var thr = opts.thr, tf = thr != null && sig ? thr * sig : null;   // thr is in 'times a normal day' (guess units), so as a price fraction it is thr x daily volatility
      if (tf != null && !(tf > 0 && tf < 1)) tf = null;              // never let a bad number stretch the axis
      if (sig) { var w5 = bsig * Math.sqrt(HORIZON) * kmul; lo = Math.min(lo, lastC * Math.exp(-w5)); hi = Math.max(hi, lastC * Math.exp(w5)); if (tf != null) { lo = Math.min(lo, lastC * Math.exp(-tf)); hi = Math.max(hi, lastC * Math.exp(tf)); } }
      var pad = (hi - lo) * 0.06 || 1; lo = Math.max(0, lo - pad); hi += pad;   // a price can never be below $0
      var EV = 24;                                                              // a thin strip at the top holds the date markers, so they never sit on the price line
      var Y = function (v) { return T0 + EV + (hi - v) / (hi - lo) * (PH - T0 - EV); };
      var text = function (x, y, s, anchor, fill) { var t = sv("text", { x: x, y: y, fill: fill || "#8a96b0", "font-size": 12, "text-anchor": anchor || "start" }, svg); t.textContent = s; return t; };
      niceTicks(lo, hi, 4).forEach(function (v) { sv("line", { x1: L, x2: VW - R, y1: Y(v), y2: Y(v), stroke: "#1c2542" }, svg); text(L - 6, Y(v) + 4, "$" + (v >= 100 || v % 1 === 0 ? v.toFixed(0) : v.toFixed(2)), "end"); });

      /* future zone */
      var xl = X(N - 1), xr = VW - R;
      sv("rect", { x: xl, y: T0, width: xr - xl, height: PH - T0, fill: "#ffffff", opacity: 0.035 }, svg);
      if (sig) {
        var up = [], dn = [], q;
        for (q = 0; q <= HORIZON; q++) { var sw = bsig * Math.sqrt(q) * kmul; up.push(X(N - 1 + q) + "," + Y(lastC * Math.exp(sw))); dn.unshift(X(N - 1 + q) + "," + Y(lastC * Math.exp(-sw))); }
        sv("polygon", { points: up.concat(dn).join(" "), fill: "#6aa7ff", opacity: 0.16 }, svg);
        if (cone.enough) {                                                       // inner band, darker: where half of the past moves ended (fan-chart style)
          var iu = [], idn = [], qq;
          for (qq = 0; qq <= HORIZON; qq++) { var sw3 = bsig * Math.sqrt(qq) * cone.kIn; iu.push(X(N - 1 + qq) + "," + Y(lastC * Math.exp(sw3))); idn.unshift(X(N - 1 + qq) + "," + Y(lastC * Math.exp(-sw3))); }
          sv("polygon", { points: iu.concat(idn).join(" "), fill: "#6aa7ff", opacity: 0.22 }, svg);
        }
        var x5 = X(N - 1 + HORIZON), room = VW - R - x5;
        sv("line", { x1: xl, x2: x5, y1: Y(lastC), y2: Y(lastC), stroke: "#9aa6c0", "stroke-dasharray": "2 3" }, svg);
        if (tf != null) [1, -1].forEach(function (s) { var pv = lastC * Math.exp(s * tf), yy = Y(pv); sv("line", { x1: xl, x2: VW - R, y1: yy, y2: yy, stroke: "#e8b84f", "stroke-dasharray": "5 4", opacity: 0.8 }, svg); if (room >= 120) text(VW - R - 2, yy - 4, "big move " + (s > 0 ? "+" : "−") + ((Math.exp(tf) - 1) * 100).toFixed(0) + "% " + usd(pv), "end", "#e8b84f"); });
        if (room >= 56) {                                                          // dollar labels at the fan's right edge: 68% high / low, and the 50% core when it is checked
          var be = bandAt(HORIZON);
          [[be.hi, "#cfe0ff"], [be.lo, "#cfe0ff"]].forEach(function (b) { text(x5 + 5, Y(b[0]) + 4, usd(b[0]), "start", b[1]); });
          if (be.lo50 != null && Math.abs(Y(be.hi50) - Y(be.hi)) > 13) [be.hi50, be.lo50].forEach(function (v) { text(x5 + 5, Y(v) + 4, usd(v), "start", "#8fa8d4"); });
          text(x5 + 5, Y(lastC) + 4, usd(lastC), "start", "#9aa6c0");
        }
        var lowB = lastC * Math.exp(-bsig * Math.sqrt(HORIZON) * kmul), highB = lastC * Math.exp(bsig * Math.sqrt(HORIZON) * kmul), lowI = cone.enough ? lastC * Math.exp(-bsig * Math.sqrt(HORIZON) * cone.kIn) : null, highI = cone.enough ? lastC * Math.exp(bsig * Math.sqrt(HORIZON) * cone.kIn) : null;
        bandNote.textContent = "Next 5 sessions: the 68% swing band is " + usd(lowB) + " to " + usd(highB) + (lowI != null ? " (dark core, 50%: " + usd(lowI) + " to " + usd(highI) + ")" : "") + (tf != null ? ". Dashed lines: the guess\u2019s big-move size, " + ((Math.exp(tf) - 1) * 100).toFixed(0) + "% from the last close." : ".") + methodNote(lastC);
        svg.setAttribute("aria-label", (opts.ticker || "") + " price chart. Last close $" + lastC.toFixed(2) + ". Over the next 5 sessions the 68% swing band runs about $" + lowB.toFixed(0) + " to $" + highB.toFixed(0) + ". Direction is 50/50.");
      }
      /* benchmark ghost line: both series rebased to 100 at the left edge of the view */
      if (S.layers.bench) {
        var key = opts.bench.SMH ? "SMH" : bk[0], b = opts.bench[key], pts = [], base = null, pb = null;
        for (i = Math.max(0, a0); i < N; i++) {
          var bi = b.dates.indexOf(ch.dates[i]); if (bi < 0 || ch.close[i] == null) continue;
          if (base == null) { base = b.close[bi]; pb = ch.close[i]; }
          pts.push(X(i) + "," + Y(pb * (b.close[bi] / base)));
        }
        if (pts.length > 1) sv("polyline", { points: pts.join(" "), fill: "none", stroke: "#e8b84f", "stroke-width": 1.5, "stroke-dasharray": "4 3", opacity: 0.85 }, svg);
      }
      /* price */
      var pp = []; for (i = a0; i < N; i++) if (ch.close[i] != null) pp.push(X(i) + "," + Y(ch.close[i]));
      sv("polyline", { points: pp.join(" "), fill: "none", stroke: "#dbe3f3", "stroke-width": narrow ? 2.3 : 1.9, "stroke-linejoin": "round" }, svg);
      sv("line", { x1: xl, x2: xl, y1: T0, y2: PH, stroke: "#ffffff", opacity: 0.25 }, svg);
      text(xl - 4, PH - 6, "last close", "end");

      /* anchors: finger-sized buttons */
      var stack = {};
      (opts.anchors || []).forEach(function (a) {
        var x, y, idx = -1, j;
        if (a.date <= ch.dates[N - 1]) { if (a.date < ch.dates[a0]) return; for (j = a0; j < N; j++) if (ch.dates[j] >= a.date) { idx = j; break; } if (idx < 0) return; x = X(idx); y = T0 + 12; }   // dates older than the view are simply not drawn (they used to pile up on its first day)
        else { var ah = Math.round(dayDiff(ch.dates[N - 1], a.date) * 5 / 7); if (ah > FUT) return; x = X(N - 1 + Math.max(1, ah)); y = T0 + 12; }
        var col = kindColor(a.kind), n = stack[Math.round(x)] = (stack[Math.round(x)] || 0) + 1; x += (n - 1) * 20;   // same day: side by side in the strip
        var r = a.size || (narrow ? 8 : 7);
        var g = sv("g", { "data-key": a.key, style: "cursor:pointer", tabindex: "0", role: "button", "aria-label": (a.title || a.kind) + ", " + a.date + (a.upcoming ? ", upcoming" : "") }, svg);
        sv("line", { x1: x, x2: x, y1: T0, y2: PH, stroke: col, "stroke-width": a.upcoming ? 1.6 : 1.1, "stroke-dasharray": a.upcoming ? "5 4" : "2 4", opacity: a.upcoming ? 0.95 : 0.45 }, g);
        sv("circle", { cx: x, cy: y, r: Math.max(20, r + 10), fill: "transparent" }, g);
        sv("circle", { class: "ring", cx: x, cy: y, r: r + 5, fill: "none", stroke: "#fff", "stroke-width": 2, opacity: S.sel === a.key ? 1 : 0 }, g);
        var mp = markerPath(a.kind, x, y, r), look = { class: "dot", fill: a.upcoming ? "#0b1020" : col, stroke: col, "stroke-width": a.upcoming ? 3 : 2 };
        var dot = mp ? sv("path", Object.assign({ d: mp }, look), g) : sv("circle", Object.assign({ cx: x, cy: y, r: r }, look), g);
        sv("title", {}, dot).textContent = (a.title || a.kind) + " · " + a.date;
        var fire = function () { S.sel = a.key; if (opts.onAnchor) opts.onAnchor(a); };
        g.addEventListener("click", fire);
        g.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fire(); } });
      });

      /* insiders: open-market buys (green up), sales (red down), pre-scheduled 10b5-1 sales (hollow grey down) */
      if (S.layers.ins) {
        (opts.insiders || []).forEach(function (r) {
          var ix = -1, j2; for (j2 = a0; j2 < N; j2++) if (ch.dates[j2] >= r.date) { ix = j2; break; }
          if (ix < 0 || ch.close[ix] == null) return;
          var bx = X(ix), by = Y(ch.close[ix]) + (r.kind === "buy" ? 16 : 16), col = r.kind === "buy" ? "#5fbf8f" : r.kind === "sale" ? "#e0645c" : "#8a96b0";
          var up = r.kind === "buy" || r.kind === "plan_buy", tri = sv("path", { d: up ? "M" + bx + " " + (by - 7) + " l6 12 h-12 z" : "M" + bx + " " + (by + 5) + " l6 -12 h-12 z", fill: (r.kind === "plan_sale" || r.kind === "tax_sale" || r.kind === "plan_buy") ? "none" : col, stroke: col, "stroke-width": 1.5 }, svg);
          sv("title", {}, tri).textContent = ({ buy: "Open-market buy", sale: "Open-market sale", plan_sale: "Pre-scheduled sale (10b5-1)", tax_sale: "Sale to cover tax on vested shares", plan_buy: "Staff share-plan purchase" }[r.kind] || "Insider trade") + (r.n > 1 ? " \u00b7 " + r.n + " filings" : "") + " · " + r.who + " · " + r.shares.toLocaleString() + " shares · " + r.date;
        });
      }
      /* volume spikes under the price */
      var yb = PH + 2;
      if (S.layers.vol) {
        if (ch.vol) {                                                       /* every day's volume as a multiple of this stock's normal (1 = normal), capped at 3x for the bar height; busy days are drawn on top in colour */
          var bw = Math.max(1, Math.min(4, (VW - L - R) / Math.max(1, e0 - a0) * 0.6));
          for (i = Math.max(1, a0); i < N; i++) { var vx = ch.vol[i]; if (vx == null || !isFinite(vx)) continue; var bh = Math.max(1, Math.min(3, vx) / 3 * 20); sv("rect", { x: X(i) - bw / 2, y: yb + 22 - bh, width: bw, height: bh, fill: "#8a96b0", opacity: 0.45 }, svg); }
          sv("line", { x1: L, x2: VW - R, y1: yb + 22 - 20 / 3, y2: yb + 22 - 20 / 3, stroke: "#8a96b0", "stroke-dasharray": "2 3", opacity: 0.5 }, svg);   // the 1x (normal) line
        }
        (ch.volume_flags || []).forEach(function (vi) { if (vi < a0 || vi >= N || vi < 1) return; var upd = ch.close[vi] >= ch.close[vi - 1]; sv("rect", { x: X(vi) - 2, y: yb + 2, width: 4, height: 20, fill: upd ? "#5fbf8f" : "#e0645c", opacity: 0.85 }, svg); });
        text(L - 6, yb + 16, "Volume", "end"); yb += VOLH;
      }
      /* fear strip: its own panel so the price axis is never distorted */
      strips.forEach(function (id) {
        if (id === "vxn") {                                                 /* VXN has no agreed Calm/High cut-offs, so no invented bands: the line is scaled to its own range and the label says where today sits in it */
          var xs = opts.vxn, y1 = yb + 6, vals = xs.close.filter(function (v) { return v != null; }), vl = Math.min.apply(null, vals), vh = Math.max.apply(null, vals), px = [];
          sv("rect", { x: L, y: y1, width: VW - L - R, height: SH, fill: "#222a44" }, svg);
          for (i = Math.max(0, a0); i < N; i++) { var xv2 = fearAt(ch.dates[i], xs); if (xv2 != null) px.push(X(i) + "," + (y1 + SH - (xv2 - vl) / (vh - vl || 1) * SH)); }
          if (px.length > 1) sv("polyline", { points: px.join(" "), fill: "none", stroke: "#b48cf2", "stroke-width": 1.6 }, svg);
          text(L - 6, y1 + 14, "VXN", "end");
          var lx = fearAt(ch.dates[N - 1], xs); if (lx != null) text(VW - R - 4, y1 + 12, "VXN " + lx.toFixed(1) + " · higher than " + pctRank(xs.close, lx) + "% of the past 2 years", "end", "#b48cf2");
          yb += SH + 8; return;
        }
        var y0 = yb + 6, f = opts.fear, lo2 = 10, hi2 = 40, pts2 = [];
        FEAR_BANDS.forEach(function (bd) { var ya = y0 + SH - (Math.min(bd[1], hi2) - lo2) / (hi2 - lo2) * SH, yz = y0 + SH - (Math.max(bd[0], lo2) - lo2) / (hi2 - lo2) * SH; if (ya < yz) sv("rect", { x: L, y: ya, width: VW - L - R, height: yz - ya, fill: bd[2] }, svg); });
        for (i = Math.max(0, a0); i < N; i++) { var fv = fearAt(ch.dates[i]); if (fv != null) pts2.push(X(i) + "," + (y0 + SH - (Math.min(hi2, Math.max(lo2, fv)) - lo2) / (hi2 - lo2) * SH)); }
        if (pts2.length > 1) sv("polyline", { points: pts2.join(" "), fill: "none", stroke: "#e8b84f", "stroke-width": 1.6 }, svg);
        text(L - 6, y0 + 14, "VIX", "end");
        var last = fearAt(ch.dates[N - 1]); if (last != null) text(VW - R - 4, y0 + 12, "VIX " + last.toFixed(1) + " · " + band(last), "end", "#e8b84f");
        yb += SH + 8;
      });
      /* date axis: a tick at the first session of every month (every few days when zoomed in), year on January */
      var ay = yb + 18, lastX = -999, lastM = "";
      for (i = a0; i < N; i++) {
        var d = ch.dates[i], mk = d.slice(0, 7), show = false;
        if (k <= 30) show = (i - a0) % Math.max(1, Math.round(k / 5)) === 0 || i === N - 1;
        else if (mk !== lastM) { show = true; lastM = mk; }
        if (!show) continue;
        var tx = X(i); sv("line", { x1: tx, x2: tx, y1: PH, y2: PH + 4, stroke: "#44507a" }, svg);
        if (tx - lastX < (narrow ? 52 : 60)) continue; lastX = tx;
        var m = +d.slice(5, 7) - 1, label = k <= 30 ? MON[m] + " " + (+d.slice(8)) : MON[m] + (m === 0 || i === a0 ? " " + (narrow ? "'" + d.slice(2, 4) : d.slice(0, 4)) : "");
        text(tx, ay, label, "middle");
      }
      if (SIG) {                                                                    // the next 5 sessions get date ticks too (weekday estimate)
        var fl = X(N - 1);
        for (var fq = 1; fq <= HORIZON; fq++) {
          var fxx = X(N - 1 + fq), fd2 = futDate(fq), fm = +fd2.slice(5, 7) - 1;
          if (fxx - fl < (narrow ? 52 : 60) && fq !== HORIZON) continue;
          if (fxx - fl < (narrow ? 52 : 60)) break;
          fl = fxx; sv("line", { x1: fxx, x2: fxx, y1: PH, y2: PH + 4, stroke: "#44507a" }, svg);
          text(fxx, ay, MON[fm] + " " + (+fd2.slice(8)), "middle", "#9fb4d8");
        }
      }
      /* crosshair */
      var xh = sv("g", { id: "ec-xh" }, svg);
      function cross(idx) {
        xh.textContent = ""; if (idx == null) return;
        if (idx >= N) {
          var bq = bandAt(idx - (N - 1)), fx = X(idx); if (!bq) return;
          sv("line", { x1: fx, x2: fx, y1: T0, y2: PH, stroke: "#fff", opacity: 0.6 }, xh);
          [bq.hi, bq.lo].forEach(function (v) { sv("circle", { cx: fx, cy: Y(v), r: 4, fill: "#fff", stroke: "#0b1020", "stroke-width": 2 }, xh); });
          return;
        }
        if (ch.close[idx] == null) return;
        var cx = X(idx); sv("line", { x1: cx, x2: cx, y1: T0, y2: PH, stroke: "#fff", opacity: 0.6 }, xh); sv("circle", { cx: cx, cy: Y(ch.close[idx]), r: 5, fill: "#fff", stroke: "#0b1020", "stroke-width": 2 }, xh);
      }
      var idxAt = function (ev) { var r = svg.getBoundingClientRect(), vx = (ev.clientX - r.left) / r.width * VW; return Math.max(a0, Math.min(N - 1 + (SIG ? HORIZON : 0), Math.round(a0 + (vx - L) / (VW - L - R) * (e0 - a0)))); };
      var ptrs = {}, d0 = null, lastTap = 0;
      svg.addEventListener("pointerdown", function (ev) {
        ptrs[ev.pointerId] = ev.clientX; var ids = Object.keys(ptrs);
        if (ids.length === 2) d0 = { d: Math.abs(ptrs[ids[0]] - ptrs[ids[1]]), k: S.k };
        var now = Date.now(); if (now - lastTap < 300 && ids.length === 1) { S.k = Math.min(63, N); S.scrub = null; draw(); return; } lastTap = now;
      });
      svg.addEventListener("pointermove", function (ev) {
        if (ptrs[ev.pointerId] != null) ptrs[ev.pointerId] = ev.clientX;
        var ids = Object.keys(ptrs);
        if (ids.length === 2 && d0) { var dd = Math.abs(ptrs[ids[0]] - ptrs[ids[1]]); S.k = Math.max(5, Math.min(N, Math.round(d0.k * d0.d / Math.max(20, dd)))); draw(); return; }
        if (ev.pointerType === "touch" && ids.length === 0) return;
        S.scrub = idxAt(ev); readout(S.scrub); cross(S.scrub);
      });
      var up2 = function (ev) { delete ptrs[ev.pointerId]; d0 = null; };
      svg.addEventListener("pointerup", up2); svg.addEventListener("pointercancel", up2);
      svg.addEventListener("wheel", function (ev) { if (!ev.ctrlKey) return; ev.preventDefault(); S.k = Math.max(5, Math.min(N, Math.round(S.k * (ev.deltaY > 0 ? 1.15 : 0.87)))); draw(); }, { passive: false });
      var ri = S.scrub != null ? S.scrub : N - 1; readout(ri); cross(S.scrub);
    }
    host.__cone = cone;
    draw();
    return true;
  }

  /** highlight(host, key): ring one marker, clear the others. Returns true when that anchor is on the chart. */
  function highlight(host, key) {
    var found = false;
    Array.prototype.forEach.call(host.querySelectorAll("g[data-key]"), function (g) {
      var on = g.getAttribute("data-key") === key;
      if (on) found = true;
      g.querySelector(".ring").setAttribute("opacity", on ? "1" : "0");
    });
    return found;
  }

  window.EventChart = { mount: mount, highlight: highlight, coneCheck: coneCheck, bandEval: bandEval, rangeFor: rangeFor, optionsMove: optionsMove, weekdayAfter: weekdayAfter, sessionsBetween: sessionsBetween, niceTicks: niceTicks };
}());
