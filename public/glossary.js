/**
 * The one shared glossary (CLAUDE.md rule 2: plain English first, jargon behind tap-to-reveal).
 * Each entry: `plain` = the words the page shows, `tip` = what the tap / hover bubble says, `tech` = the trader's term.
 * Works in the browser (window.GLOSSARY + window.glossTerm) and in Node (require) so the server builds the same words.
 * Words only: no numbers that change a calculation live here. `bands` only choose a describing word for a score.
 */
(function (root) {
  "use strict";
  var G = {
    terms: {
      paper: { plain: "Pretend money", tech: "Paper trading", tip: "Paper trading: every bet is tracked as if it were real, but no money is ever spent." },
      call: { plain: "Bet it goes up", tech: "Call option", tip: "Call option: pays off if the stock rises past the strike price before it expires." },
      put: { plain: "Bet it goes down", tech: "Put option", tip: "Put option: pays off if the stock falls below the strike price before it expires." },
      expiry: { plain: "Days until it ends", tech: "Days to expiry (DTE)", tip: "Every option has an end date. After it, the option is worth only what it's in profit, often nothing." },
      strike: { plain: "Target price", tech: "Strike", tip: "Strike: the stock price the option is built around. A call needs the stock above it, a put below it." },
      breakeven: { plain: "Makes any profit", tech: "Breakeven", tip: "Breakeven: the stock price where you get back exactly what you paid. Past it you're in profit." },
      double: { plain: "Doubles (+100%)", tech: "2x target", tip: "The plan sells as soon as the option is worth twice what it cost." },
      loseMost: { plain: "Loses half or more", tech: "Loses most (exit at or below the stop)", tip: "The plan cuts the bet when the option has lost about half its value." },
      expected: { plain: "Average result after fees", tech: "Expected value / expectancy", tip: "Expected value: what one bet made on average across all past look-alike cases, after trading fees." },
      contract: { plain: "1 contract = 100 shares", tech: "Option contract", tip: "One option contract covers 100 shares, so the price per share is multiplied by 100." },
      target: { plain: "Take profit at", tech: "Target (2x)", tip: "Option price per share where the plan sells for the win." },
      stop: { plain: "Cut the loss at", tech: "Stop", tip: "Option price per share where the plan sells to stop the loss growing." },
      spread: { plain: "Buy/sell price gap", tech: "Bid-ask spread", tip: "Bid-ask spread: the gap between what buyers pay and sellers get. A big gap costs you on the way in and out." },
      timeValue: { plain: "Melts away over time", tech: "Extrinsic value (time value, theta)", tip: "The part of the price that is pure time. It shrinks a little every day until expiry." },
      ivRank: { plain: "How pricey options are", tech: "IV rank", tip: "IV rank: where today's option prices sit versus the past year. High = options are expensive right now." },
      fire: { plain: "If you'd kept holding", tech: "Max multiple if held", tip: "How often past cases would have reached 2x, 3x or 5x if nobody sold. Shown only to see the upside; the plan still sells at its target." },
      cases: { plain: "past look-alike cases", tech: "Sample size (n)", tip: "How many past trades with the same setup the chances are counted from. More cases = more trustworthy." },
      shadow: { plain: "Tracked but not bought", tech: "Shadow trade", tip: "Shadow trade: a signal that wasn't picked is still followed on paper, to check whether skipping it was right." },
      backtest: { plain: "Practice years", tech: "Backtest / test years", tip: "Backtest: the rules replayed on past years the model never trained on." },
      holdout: { plain: "locked final-exam years", tech: "Holdout", tip: "Holdout: years kept sealed away so there is one fair last check nobody has peeked at." },
      winRate: { plain: "How often it won", tech: "Win rate", tip: "Share of finished bets that made money after fees." },
      perTrade: { plain: "Per bet, on average", tech: "Expectancy per trade", tip: "Average profit or loss of one bet after fees. Above 0 means it makes money over time." },
      calibration: { plain: "Are its chances honest?", tech: "Expected calibration error (ECE)", tip: "ECE: the average gap between the chance it says (\"30%\") and how often it really happened. Smaller is better." },
      auc: { plain: "Can it tell good from bad?", tech: "AUC (ranking skill)", tip: "AUC: 0.50 is a coin flip, 1.00 is perfect at telling winners from losers." },
      brier: { plain: "Odds accuracy score", tech: "Brier score", tip: "Brier score: how far its chances were from what happened. Lower is better; always saying 50/50 scores 0.25." },
      luck: { plain: "Luck check", tech: "t-score with a multiple-testing bar (Bonferroni)", tip: "Checks the result is big and steady enough that luck is an unlikely explanation, adjusted because many tiers are tested at once." },
      drawdown: { plain: "Deepest drop", tech: "Max drawdown", tip: "The biggest fall from a high point before it recovered, measured in bet sizes." },
      streak: { plain: "Worst losing streak", tech: "Max consecutive losses", tip: "The most losing bets in a row." },
      wipeout: { plain: "Lost 90% or more", tech: "Near-total loss rate", tip: "Share of bets where the option lost 90% or more of what it cost." },
      control: { plain: "Throws darts", tech: "Control group", tip: "Control group: YOLO bets on every signal with no filter. A smart tier has to beat it to prove the filter helps." },
      riskTier: { plain: "Risk level", tech: "Risk tier", tip: "Tiers split picks by how often past look-alikes doubled: Low risk doubled most often, High risk least." },
      mover: { plain: "Big daily swings", tech: "Realized volatility ≥ the Mover cut", tip: "Moves a lot day to day, so options on it cost more." },
      calm: { plain: "Small daily swings", tech: "Realized volatility below the Mover cut", tip: "Moves little day to day, so options on it are cheaper." },
      conflict: { plain: "Mixed signals", tech: "Specialist conflict", tip: "Another specialist pointed the other way on the same stock today." },
      claude: { plain: "Claude-suggested setup", tech: "Claude-proposed strategy", tip: "A setup Claude picked from published research, then tested like the rest." },
      engine: { plain: "How it works out chances", tech: "Odds engine", tip: "The method that turns past cases into the chances you see." },
      sample: { plain: "Made-up preview", tech: "Sample data", tip: "Invented numbers to show the layout. Not real results." },
      delta: { plain: "Moves like this many shares", tech: "Delta", tip: "Delta: how much the option moves when the stock moves $1. 0.50 means about 50 cents a share, so one contract acts like 50 shares. It's also a rough chance of finishing in profit at expiry." },
      theta: { plain: "Costs you each day", tech: "Theta (time decay)", tip: "Theta: how much one contract loses each day if the stock doesn't move. It gets faster near the end date." },
      vega: { plain: "If option prices cool off", tech: "Vega", tip: "Vega: what one contract gains or loses if option prices (IV) move 1 point. After earnings, IV often drops fast, and this is the hit." },
      expectedMove: { plain: "Move the market expects", tech: "Expected move (1 standard deviation from IV)", tip: "The swing that today's option prices bake in by the end date: about 2 in 3 odds the stock finishes inside this range. If your breakeven is outside it, you need a bigger-than-expected move." },
      openInterest: { plain: "Open bets on it", tech: "Open interest (OI)", tip: "Open interest: how many of these contracts are open right now. More = easier to get in and out at a fair price." },
      volume: { plain: "Traded today", tech: "Option volume", tip: "How many of these contracts changed hands on the quote day." },
      spreadBadge: { plain: "Easy to trade?", tech: "Bid-ask spread as % of mid", tip: "Green: gap under 5%, cheap to get in and out. Amber: 5-10%, it costs you. Red: over 10%, you start in a hole." }
    },
    engines: {
      counted: { plain: "Counting past look-alikes", tech: "Counted frequencies" },
      counted_shrunk: { plain: "Counting past look-alikes, steadied when few", tech: "Counted, shrunk toward the group average" },
      logistic: { plain: "A simple scoring formula", tech: "Logistic regression" },
      boosting: { plain: "A small learning model", tech: "Gradient-boosted trees (small)" }
    },
    setups: {
      cp_volume_breakout: "Options trading jumped far above normal as the stock broke out",
      cp_near_52w_high: "The stock is pushing near its highest price of the year",
      cp_capitulation: "A sharp sell-off in a strong stock, which often bounces",
      cp_post_earnings_drift: "A big move after earnings tends to keep going",
      cp_pre_earnings_runup: "Stocks often drift up in the days before earnings",
      cp_iv_spread: "Calls and puts are priced unusually far apart",
      cp_put_call_extreme: "The crowd bought protection at an extreme rate, which often snaps back",
      cp_near_52w_low: "The stock is sinking near its lowest price of the year",
      cp_trend_break: "The stock just fell below its long-term average after months above it",
      cp_news_shock: "A huge one-day move with an SEC filing behind it, which tends to keep going",
      em_trend_continuation: "A trend paused, then picked up again in the same direction",
      cp_earnings_vol: "Before earnings, options price in a smaller move than this stock usually makes"
    },
    verdicts: {
      "passes luck check": "Beat luck in practice years",
      "positive, could be luck": "Up, but could be luck",
      "not paying": "Not making money",
      "still learning": "Still learning"
    },
    /* describing word for a score: first band whose `max` is above the value */
    bands: {
      auc: [{ max: 0.52, word: "about a coin flip" }, { max: 0.56, word: "a little better than a coin flip" }, { max: 0.65, word: "better than a coin flip" }, { max: 1.01, word: "clearly better than a coin flip" }],
      calibration: [{ max: 2, word: "very honest" }, { max: 5, word: "mostly honest" }, { max: 10, word: "a bit off" }, { max: 101, word: "off" }]
    }
  };

  /* Stock list on /signals ("Every stock we watch"). Added beside, not inside, the terms block above. */
  var more = {
    satOut: { plain: "Sat out", tech: "No setup fired", tip: "The data was fine, but none of the setups' rules were met today, so the bot made no bet. That is the rules working, not a fault." },
    noOptionData: { plain: "No option data", tech: "Data problem (no option quotes)", tip: "The free data had no option prices for this stock on the run day, so nothing could be checked. Never a guess." },
    pastCases: { plain: "Past cases", tech: "Backtest (labelled signals)", tip: "Every time a setup fired on this stock in past years, priced with real option quotes after fees. Years kept for the final exam are left out." },
    closeCall: { plain: "How close each setup came", tech: "Rule reading vs trigger", tip: "Each setup's own number today next to the level that makes it fire. A full bar means it fired." },
    onTrial: { plain: "On trial", tech: "Trial setup (never picked)", tip: "A new setup being tested. Its bets are tracked as shadow trades but never picked until its past cases beat the luck check." },
    doubledRate: { plain: "Doubled", tech: "Hit rate (sold at 2x)", tip: "How often a past case reached the 2x target and was sold there." },
    winRate: { plain: "Made money", tech: "Win rate", tip: "How often a past case ended with any profit after fees." }
  };
  for (var mk in more) if (!G.terms[mk]) G.terms[mk] = more[mk];

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  /** Plain label + a small ⓘ button; tap or hover shows the bubble. `shown` overrides the plain words. */
  function term(key, shown) {
    var t = G.terms[key];
    if (!t) return esc(shown || key);
    return '<span class="ui-term">' + (shown == null ? esc(t.plain) : shown) +
      '<button type="button" class="ui-tip" data-tip="' + esc(t.tip) + '" data-tech="' + esc(t.tech) + '" aria-label="What is ' + esc(t.plain) + '?">ⓘ</button></span>';
  }
  /** Bubble with free text (e.g. a pushed technical description). */
  function tip(text, tech) {
    return '<button type="button" class="ui-tip" data-tip="' + esc(text) + '"' + (tech ? ' data-tech="' + esc(tech) + '"' : "") + ' aria-label="More detail">ⓘ</button>';
  }
  function band(kind, v) {
    var b = G.bands[kind] || [];
    for (var i = 0; i < b.length; i++) if (v < b[i].max) return b[i].word;
    return "";
  }
  G.term = term; G.tip = tip; G.band = band;

  if (typeof module !== "undefined" && module.exports) { module.exports = G; return; }
  root.GLOSSARY = G;

  /* one bubble for the whole page: hover on desktop, tap on phone, Esc or tap elsewhere closes */
  var bubble = null, owner = null, pinned = false;
  function close() { if (bubble) bubble.remove(); bubble = null; if (owner) owner.setAttribute("aria-expanded", "false"); owner = null; pinned = false; }
  function open(btn) {
    close();
    owner = btn; btn.setAttribute("aria-expanded", "true");
    bubble = document.createElement("div");
    bubble.className = "ui-tip-bubble"; bubble.setAttribute("role", "tooltip");
    bubble.innerHTML = (btn.dataset.tech ? "<b>" + esc(btn.dataset.tech) + "</b>" : "") + "<span>" + esc(btn.dataset.tip) + "</span>";
    document.body.appendChild(bubble);
    var r = btn.getBoundingClientRect(), w = Math.min(300, window.innerWidth - 16);
    bubble.style.width = w + "px";
    var left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    var top = r.bottom + 8 + window.scrollY;
    bubble.style.left = left + "px"; bubble.style.top = top + "px";
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest(".ui-tip");
    if (b) { e.preventDefault(); e.stopPropagation(); if (owner === b && pinned) close(); else { if (owner !== b) open(b); pinned = true; } return; }
    if (!(e.target.closest && e.target.closest(".ui-tip-bubble"))) close();
  }, true);
  document.addEventListener("mouseover", function (e) { var b = e.target.closest && e.target.closest(".ui-tip"); if (b && window.matchMedia("(hover: hover)").matches && owner !== b) open(b); });
  document.addEventListener("mouseout", function (e) { var b = e.target.closest && e.target.closest(".ui-tip"); if (b && owner === b && !pinned && window.matchMedia("(hover: hover)").matches) close(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
  window.addEventListener("resize", close);
  root.glossTerm = term;
})(typeof window !== "undefined" ? window : this);
