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
      form4: { plain: "Insider trade report", tech: "Form 4", tip: "Form 4: the filing company insiders (executives and big owners) must send the SEC within 2 business days of buying or selling their own company's stock." },
      ivCrush: { plain: "Option prices drop after earnings", tech: "IV crush", tip: "Option prices usually fall after earnings, even when the stock moves as expected, because the uncertainty is over. That drop is called IV crush." },
      band68: { plain: "Usual range", tech: "68% band", tip: "The range the stock should end inside about 2 times out of 3, from how much it has recently swung. Landing outside it is not an error, just a bigger move than usual." },
      vix: { plain: "Fear index", tech: "VIX", tip: "VIX: how big a swing in the S&P 500 option prices expect over the next 30 days. Higher = more fear." },
      vxn: { plain: "Tech fear index", tech: "VXN", tip: "VXN: the same idea as VIX, for the Nasdaq-100 (tech-heavy)." },
      iv: { plain: "Priced-in swing", tech: "IV", tip: "Implied volatility: the size of move option prices expect for this stock." },
      opex: { plain: "Options expiry day", tech: "OPEX", tip: "Monthly options expiry, the third Friday. Many options settle that day, so trading can be busier." },
      putCall: { plain: "Puts vs calls", tech: "P/C", tip: "Put/call ratio: open puts per open call. A tilt in activity, not who is buying or selling." },
      smh: { plain: "Chip stocks fund", tech: "SMH", tip: "SMH: a fund of the biggest chip companies, used as the sector yardstick." },
      ivRank: { plain: "How pricey options are", tech: "IV rank", tip: "IV Rank: where today's option prices sit between the past year's cheapest and priciest, 0 to 100. Under 30 = cheap, over 50 = expensive. (IV Percentile is a different count: the share of past days that were cheaper.)" },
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

  /* Older pages (Overview, Watchlist, Strategy Lab, Accounts, face card). Words only, no thresholds:
     any rule number a page needs is printed from the snapshot or record, never from here. */
  var pages = {
    benchmark: { plain: "What we compare against", tech: "Benchmark", tip: "A simple fund an account has to beat. If an account can't beat just holding the fund, its strategy isn't adding anything." },
    spyFund: { plain: "The whole US market", tech: "SPY (S&P 500 fund)", tip: "SPY holds the 500 biggest US companies. It's the usual yardstick for \"the market\"." },
    qqqFund: { plain: "Big tech companies", tech: "QQQ (Nasdaq-100 fund)", tip: "QQQ holds the 100 biggest Nasdaq companies, heavy on technology." },
    baseline: { plain: "Just buy the best and wait", tech: "Baseline (buy and hold)", tip: "Buy the top-graded names once and hold. A clever strategy has to beat this lazy one to be worth it." },
    returnSince: { plain: "Up or down since the start", tech: "Return %", tip: "How much the pretend money grew or shrank since the account began, as a percent." },
    points: { plain: "Ahead or behind by", tech: "Percentage points (pts)", tip: "The gap between two returns. +2 pts means this account is up 2% more than the thing it's compared with." },
    accountValue: { plain: "Worth right now", tech: "Account value (marked to market)", tip: "Cash plus what the pretend stocks would sell for at the latest price." },
    cash: { plain: "Not invested yet", tech: "Cash", tip: "Pretend money sitting on the side, not in any stock." },
    closedTrades: { plain: "Finished trades", tech: "Closed trades", tip: "A trade counts once the stock has been sold, so the win or loss is final." },
    judging: { plain: "When we can judge it", tech: "Evaluation window", tip: "Short runs are mostly luck. An account is only judged once it has both enough time and enough finished trades." },
    signalLog: { plain: "Every time a rule fired", tech: "Signal log", tip: "Each row is a moment a buy or sell rule triggered, and whether the account actually acted on it." },
    grade: { plain: "Report-card letter", tech: "Checklist grade (A-F)", tip: "A means it passed the checklist, F means it failed. It grades the company, not whether today's price is good." },
    score: { plain: "Overall points", tech: "Composite score", tip: "One number rolled up from all the checks. Higher is a stronger company. It is not a price target." },
    entry: { plain: "Buy around", tech: "Entry price", tip: "The stock price the plan wants to buy near." },
    stockStop: { plain: "Sell if it falls to", tech: "Stop-loss", tip: "A safety line. If the stock drops to this price, the plan sells to keep the loss small." },
    stockTarget: { plain: "Take profit at", tech: "Price target", tip: "The stock price where the plan sells for the win." },
    confidence: { plain: "How sure it is", tech: "Confidence", tip: "The account's own feeling about the pick. A gut rating, not a measured chance." },
    scorecard: { plain: "Daily report card", tech: "Scorecard (5 grades)", tip: "The account grades itself on research, sticking to the plan, managing risk, reviewing mistakes and the result." },
    equityCurve: { plain: "Money over time", tech: "Equity curve", tip: "A line of what the account was worth each day, drawn next to the fund it's compared with." },
    projection: { plain: "What it expected vs what happened", tech: "Projection (bear / base / bull)", tip: "Before starting, each account guessed a bad, middle and good outcome. This shows where it actually is." },
    selfFix: { plain: "Mistakes and fixes", tech: "Lessons / error log", tip: "When something went wrong, what it was and the change made so it doesn't repeat." },
    strategyRules: { plain: "The rules it must follow", tech: "Strategy rules", tip: "Fixed rules written before the run. The account can't change them mid-test." },
    backtestRun: { plain: "Replayed on past months", tech: "Backtest", tip: "The same rules run on earlier months to see what would have happened. Useful, but easier than real time." },
    roic: { plain: "Profit on money invested", tech: "ROIC (return on invested capital)", tip: "How many cents of profit the company makes for each dollar put into the business. Higher means a better business." },
    grossMargin: { plain: "Kept after making it", tech: "Gross margin", tip: "Of every sales dollar, how much is left after the cost of making the product." },
    opMargin: { plain: "Kept after running it", tech: "Operating margin", tip: "Of every sales dollar, how much is left after paying for the whole business too: staff, research, offices." },
    revGrowth: { plain: "Sales growth", tech: "Revenue growth (year over year)", tip: "How much more (or less) the company sold than a year ago." },
    netDebt: { plain: "Debt load", tech: "Net debt / EBITDA", tip: "Debt minus cash, compared with one year of earnings. Lower is lighter; below zero means more cash than debt." },
    valVsHist: { plain: "Pricey vs its past?", tech: "Valuation vs history", tip: "Whether the stock costs more or less than usual for this company, compared with its own past prices." },
    disruption: { plain: "Could tech beat it?", tech: "Disruption risk", tip: "Green: safe for now. Yellow: watch it. Red: a new technology could hurt the business." },
    capexDip: { plain: "Dip after big spending", tech: "Capex dip", tip: "The price fell around the time the company announced a big spending plan. Sometimes that's a chance, sometimes a warning." },
    coreName: { plain: "Main holding", tech: "Core position", tip: "One of the names the long-term accounts build around." },
    failFlags: { plain: "Checks it failed", tech: "Fail flags", tip: "Which items on the checklist this company did not pass." },
    dayMove: { plain: "Today's move", tech: "Day % change", tip: "How much the price changed today versus yesterday's close." },
    volX: { plain: "Busier than usual", tech: "Relative volume (Vol ×)", tip: "Today's shares traded versus a normal day. 2 means twice as busy, often a sign of news." },
    above200: { plain: "Long-term uptrend", tech: "Above the 200-day average", tip: "Yes if the price is above its average of the last 200 trading days, a common sign the long trend is up." },
    drop18m: { plain: "Down from its high", tech: "18-month drawdown", tip: "How far the price is below its highest point of the last 18 months." },
    comeback: { plain: "Bouncing back", tech: "Comeback rule", tip: "A rule that looks for a strong company recovering after a fall." },
    leaderDip: { plain: "Leader on sale", tech: "Leader dip", tip: "A top company that has dipped while its business is still healthy." },
    fundCheck: { plain: "Business still healthy", tech: "Fundamentals check", tip: "Yes if the company's own numbers (profits, debt, sales) still pass." },
    modifiers: { plain: "What's pushing it", tech: "Modifiers", tip: "Events that move the odds, each tagged REAL (it happened) or PROJECTED (expected). The odds come from the owner's written assessment." },
    reversion: { plain: "Bounce-back room", tech: "Reversion", tip: "How far the price could snap back toward where it was before the story, and the stated odds of it." },
    playBoxes: { plain: "Buy zones", tech: "Play boxes", tip: "Price ranges for each way to play it. GREAT is the best price, GOOD is fine, NO-GO means don't buy there." },
    caseScore: { plain: "How strong the story is", tech: "Case %", tip: "The owner's written judgment of how likely the thesis plays out. Read from the record, never calculated." },
    nextGate: { plain: "Next big date", tech: "Gate", tip: "A dated event (like an earnings report) that could change the view. Grades can expire at a gate." },
    rent: { plain: "Yearly cost of the option", tech: "Rent (time value per year)", tip: "What a long option costs you per year just to hold it, per share." },
    scenarios: { plain: "Good, messy and bad paths", tech: "Scenarios", tip: "Three ways it could play out, each with the price range and the stated odds from the record." }
  };
  for (var pk in pages) if (!G.terms[pk]) G.terms[pk] = pages[pk];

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
  /** Just the ⓘ button for a known term (no label), or "" when the key is unknown. */
  function tipFor(key) {
    var t = G.terms[key];
    if (!t) return "";
    return '<button type="button" class="ui-tip" data-tip="' + esc(t.tip) + '" data-tech="' + esc(t.tech) + '" aria-label="What is ' + esc(t.plain) + '?">ⓘ</button>';
  }
  G.term = term; G.tip = tip; G.band = band; G.tipFor = tipFor;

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
  root.glossTip = tipFor;
  /* static pages: <h2 data-gloss="benchmark">Benchmarks</h2> gets its ⓘ once the page has loaded */
  function hydrate(scope) {
    var nodes = (scope || document).querySelectorAll("[data-gloss]:not([data-gloss-done])");
    for (var i = 0; i < nodes.length; i++) {
      var html = tipFor(nodes[i].getAttribute("data-gloss"));
      nodes[i].setAttribute("data-gloss-done", "1");
      if (html) nodes[i].insertAdjacentHTML("beforeend", html);
    }
  }
  G.hydrate = hydrate;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { hydrate(); });
  else hydrate();
})(typeof window !== "undefined" ? window : this);
