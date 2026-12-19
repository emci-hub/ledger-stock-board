/* Direction BETA card. Plain words first: what the number means, where it comes from, how the live record is doing. Display only, no arrow, no colour for up/down.
   Browser (window.Belief) and Node (require). All text goes in with textContent. */
(function (root) {
  "use strict";
  var pc = function (x) { return Math.round(x * 100) + "%"; };
  function node(doc, tag, cls, text) { var n = doc.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }

  /* the plain sentences, pure so tests can read them */
  function words(b, t) {
    var v = b && b.by_ticker && b.by_ticker[t]; if (!v) return null;
    var up = pc(v.p_up), base = pc(v.base_rate), edge = Math.round((v.p_up - v.base_rate) * 100);
    return {
      big: "Up " + up,
      range: "likely range " + pc(v.lo) + " to " + pc(v.hi),
      means: "What " + up + " means: of every 100 five-day stretches like this, about " + Math.round(v.p_up * 100) + " ended with the stock closing higher than where it closes today. It is a chance, not a call.",
      where: "Where it comes from: how often " + t + " closed higher 5 sessions later over about the last 2 years (" + pc(v.own_rate) + "), pulled toward the rate for all the AI stocks together (" + base + "). That is the base rate: in a rising market, stocks close higher more often than a coin flip.",
      model: "What the model adds: " + (Math.abs(edge) < 1 ? "0 points" : (edge > 0 ? "+" : "\u2212") + Math.abs(edge) + (Math.abs(edge) === 1 ? " point" : " points") + " over the all-stock rate (from this stock\u2019s own history, not from the model)") + ". In our blind test on 2025\u201326 the direction model scored AUC " + (b.blind_auc != null ? b.blind_auc : "0.498") + ", which is a coin flip, so it is not allowed to move the number yet.",
      beta: "Beta \u00B7 unproven. It stays Beta until the live record below beats the base rate on a bar we wrote down first. Capped at 40\u201360%. Research only, not advice."
    };
  }
  function recordLines(sc) {
    if (!sc || !sc.graded) return ["Live record: 0 graded so far. Every guess is stored when made and graded 5 sessions later. We need " + ((sc && sc.bar && sc.bar.independent_needed) || 100) + " separate ones before the Beta tag can come off."];
    var L = ["Live record: " + sc.graded + " graded (" + sc.independent + " separate stock-weeks of the " + sc.bar.independent_needed + " needed).",
      "Said up 50%+ and was right " + pc(sc.hit_rate) + " of the time (" + pc(sc.hit_ci[0]) + " to " + pc(sc.hit_ci[1]) + "). Just saying \u201Cup\u201D every time would have been right " + pc(sc.always_up_rate) + ".",
      "Score against the base-rate guess: " + (sc.skill_vs_base == null ? "n/a" : (sc.skill_vs_base * 100).toFixed(1) + "% (above 0 means better than the base rate)") + "."];
    (sc.calibration || []).forEach(function (c) { L.push("When it said " + c.said + ": " + pc(c.went_up) + " went up (" + c.n + " guesses)."); });
    return L;
  }
  function card(doc, b, t) {
    var w = words(b, t), box = node(doc, "div", "bl-card");
    var head = node(doc, "div", "bl-head"); head.appendChild(node(doc, "b", null, "Chance it closes higher in 5 trading days")); head.appendChild(node(doc, "span", "bl-beta", "BETA \u00B7 unproven")); box.appendChild(head);
    if (!w) { box.appendChild(node(doc, "p", "ev-thin", "No belief stored for " + t + " yet (not enough price history).")); return box; }
    var big = node(doc, "div", "bl-big", w.big); big.appendChild(node(doc, "small", null, " " + w.range)); box.appendChild(big);
    [w.means, w.where, w.model].forEach(function (s) { box.appendChild(node(doc, "p", "bl-p", s)); });
    var rec = node(doc, "div", "bl-rec"); recordLines(b.scoreboard).forEach(function (s) { rec.appendChild(node(doc, "p", "bl-p", s)); }); box.appendChild(rec);
    box.appendChild(node(doc, "p", "an-note", w.beta));
    return box;
  }
  /* one short block for the landing page and Today: the live record only */
  function board(doc, b) {
    var box = node(doc, "div", "bl-card"), head = node(doc, "div", "bl-head");
    head.appendChild(node(doc, "b", null, "Direction record")); head.appendChild(node(doc, "span", "bl-beta", "BETA \u00B7 unproven")); box.appendChild(head);
    box.appendChild(node(doc, "p", "bl-p", "Each stock page shows the chance it closes higher 5 trading days from now. It is mostly the base rate, because our direction model found nothing yet."));
    recordLines(b && b.scoreboard).forEach(function (s) { box.appendChild(node(doc, "p", "bl-p", s)); });
    return box;
  }
  var api = { words: words, recordLines: recordLines, card: card, board: board };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.Belief = api;
}(typeof window !== "undefined" ? window : globalThis));
