/**
 * Stock Desk board (Phase 4) — spec §6 heat sort and §9 Level 1 card.
 *
 * Rank comes from the four published drivers only: state change · days to next
 * gate · material-news recency · price entering a zone. Each lit driver is a
 * reason chip. No hidden score: the sort key is the lit-chip count plus the
 * driver values themselves as tie-breaks (config/deskBoard.json sortRule).
 *
 * Protection rule: WATCHING / RESOLVED keep their previous sort key unless a
 * protected event happened (state change, new owner-approved record, price
 * entered a zone, a gate passed). A headline alone never moves them.
 *
 * Pure: `now` is injected, nothing reads the clock or the database here.
 */
const { STATE, STATES, PLAY_TYPES, UNKNOWN } = require("./constants");
const gates = require("./gates");
const BOARD = require("../../config/deskBoard.json");

const DAY_MS = 86400000;
const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const ymdOf = (x) => (typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x) ? x : x ? gates.marketDate(x) : null);
const ageDays = (fromYmd, now) =>
  fromYmd ? Math.round((Date.parse(`${gates.marketDate(now)}T00:00:00Z`) - Date.parse(`${fromYmd}T00:00:00Z`)) / DAY_MS) : null;

function dayWords(n, past) {
  if (n === 0) return "today";
  if (n === 1) return past ? "yesterday" : "tomorrow";
  return past ? `${n} days ago` : `in ${n} days`;
}

/** Zones from the record; else the spec's story zone (trough → pre-event close) when both are numbers. */
function zonesFor(record) {
  const own = (record.zones || []).filter((z) => z && typeof z.name === "string" && isNum(z.low) && isNum(z.high));
  if (own.length) return own.map((z) => ({ name: z.name, low: Math.min(z.low, z.high), high: Math.max(z.low, z.high), derivation: z.derivation || null }));
  const a = record.assessment || {};
  if (isNum(a.trough) && isNum(a.anchor)) {
    return [{ name: BOARD.storyZoneName, low: Math.min(a.trough, a.anchor), high: Math.max(a.trough, a.anchor), derivation: BOARD.storyZoneDerivation }];
  }
  return [];
}

function insideZone(price, zones) {
  return isNum(price) ? zones.find((z) => price >= z.low && price <= z.high) || null : null;
}

/** Price vs zone: in / above / below the first zone that holds it (else the first zone). */
function priceVsZone(price, zones, prevClose) {
  if (!zones.length || !isNum(price)) return { position: null, zone: zones[0] || null, entered: false };
  const hit = insideZone(price, zones);
  if (hit) {
    const entered = isNum(prevClose) && insideZone(prevClose, [hit]) === null;
    return { position: "in", zone: hit, entered };
  }
  const z = zones[0];
  return { position: price > z.high ? "above" : "below", zone: z, entered: false };
}

function newestNews(record) {
  return (record.materialNews || [])
    .filter((n) => n && ymdOf(n.date) && typeof n.headline === "string")
    .sort((a, b) => ymdOf(b.date).localeCompare(ymdOf(a.date)))[0] || null;
}

/**
 * The four drivers for one entry. Returns { chips, key, snap }.
 * entry: { record, now, price, prevClose, stateSince, version }
 */
function drivers(entry) {
  const { record, now } = entry;
  const W = BOARD.windowsDays;
  const chips = [];

  const sinceYmd = ymdOf(entry.stateSince || record.stateSince || null);
  const stateAge = ageDays(sinceYmd, now);
  if (stateAge !== null && stateAge >= 0 && stateAge <= W.stateChange) {
    chips.push({ driver: BOARD.drivers[0], text: `now ${record.state} ${dayWords(stateAge, true)}` });
  }

  const g = gates.nextGate(record.gates, now);
  const gateDays = g ? gates.daysUntil(g.date, now) : null;
  if (gateDays !== null && gateDays <= W.gate) {
    chips.push({ driver: BOARD.drivers[1], text: gateDays === 0 ? "gate today" : `gate ${dayWords(gateDays, false)}` });
  }

  const news = newestNews(record);
  const newsAge = news ? ageDays(ymdOf(news.date), now) : null;
  if (newsAge !== null && newsAge >= 0 && newsAge <= W.materialNews) {
    chips.push({ driver: BOARD.drivers[2], text: `material news ${dayWords(newsAge, true)}` });
  }

  let zone = { position: null, zone: null, entered: false };
  if (record.state !== STATE.FOUND) {
    zone = priceVsZone(entry.price?.value, zonesFor(record), entry.prevClose);
    if (zone.position === "in") {
      chips.push({ driver: BOARD.drivers[3], text: `${zone.entered ? "entered" : "in"} ${zone.zone.name}` });
    }
  }

  const passed = (record.gates || []).filter((x) => x?.passed === true || (x?.date && x.date < gates.marketDate(now))).length;
  return {
    chips,
    gate: g ? { name: g.name, date: g.date, days: gateDays, confirmed: g.confirmed === true } : null,
    news,
    zone,
    key: { lit: chips.length, gateDays, newsAge, stateAge },
    snap: {
      state: record.state,
      version: entry.version ?? record.assessedAt ?? null,
      inZone: zone.position === "in" ? zone.zone.name : null,
      gatesPassed: passed,
    },
  };
}

const big = (x) => (x === null || x === undefined || x < 0 ? Infinity : x);
function compareKeys(a, b) {
  return (
    b.key.lit - a.key.lit ||
    big(a.key.gateDays) - big(b.key.gateDays) ||
    big(a.key.newsAge) - big(b.key.newsAge) ||
    big(a.key.stateAge) - big(b.key.stateAge) ||
    big(a.prevRank) - big(b.prevRank) ||
    a.ticker.localeCompare(b.ticker)
  );
}

/** Why a protected card may move: returns the event text, or null when it must hold. */
function protectedEvent(prev, snap) {
  if (prev.state !== snap.state) return `state change to ${snap.state}`;
  if (String(prev.version) !== String(snap.version)) return "new owner-approved record";
  if (snap.inZone && prev.inZone !== snap.inZone) return `entered ${snap.inZone}`;
  if (snap.gatesPassed > prev.gatesPassed) return "gate passed";
  return null;
}

function levelOneCard(e, d, rank) {
  const r = e.record;
  const found = r.state === STATE.FOUND;
  const pros = r.display?.pros || [];
  const cons = r.display?.cons || [];
  const card = {
    rank,
    ticker: r.ticker,
    company: r.company || null,
    story: r.story || null,
    state: r.state,
    sample: Boolean(e.sample),
    chips: d.chips,
    held: Boolean(e.held),
    heldSince: e.heldSince || null,
    nextGate: d.gate,
    status: typeof r.statusLine === "string" ? r.statusLine : null,
    link: `/stock/${encodeURIComponent(r.ticker)}`,
  };
  if (found) {
    // A FOUND stock renders no verdict, no grades and no pricing rows.
    return { ...card, found: true, signal: r.signal?.headline || null };
  }
  return {
    ...card,
    found: false,
    playType: PLAY_TYPES.includes(r.playType) ? r.playType : UNKNOWN,
    tier: r.tier ?? UNKNOWN,
    price: e.price || null,
    zone: d.zone.zone
      ? { position: d.zone.position, name: d.zone.zone.name, low: d.zone.zone.low, high: d.zone.zone.high, derivation: d.zone.zone.derivation, entered: d.zone.entered }
      : null,
    topPro: pros[0] ? { text: pros[0].text, chance: pros[0].chance ?? null, basis: pros[0].basis ?? null } : null,
    topCon: cons[0] ? { text: cons[0].text, chance: cons[0].chance ?? null, dip: cons[0].dip ?? null } : null,
    gradeExpired: Boolean(e.gradeExpired),
  };
}

/**
 * Builds the board.
 * entries: [{ record, now, sample, price, prevClose, stateSince, version, gradeExpired }]
 * previous: { order: [ticker], snap: { [ticker]: { key, state, version, inZone, gatesPassed, heldSince } } } | null
 * Returns { order, snap, sections, hot, digest, changed, reason }.
 */
function buildBoard(entries, { now, previous = null } = {}) {
  const prevOrder = previous?.order || [];
  const prevSnap = previous?.snap || {};
  const stampIso = new Date(now).toISOString();

  const rows = entries.map((e) => {
    const d = drivers(e);
    const ticker = e.record.ticker;
    const prev = prevSnap[ticker];
    let key = d.key;
    let held = false;
    let heldSince = null;
    let event = null;
    if (prev && BOARD.protectedStates.includes(e.record.state)) {
      event = protectedEvent(prev, d.snap);
      if (!event && prev.key) {
        key = prev.key;
        held = true;
        heldSince = prev.heldSince || previous.sortedAt || null;
      }
    }
    const pr = prevOrder.indexOf(ticker);
    return { e: { ...e, held, heldSince }, d, ticker, key, held, heldSince, event, prevRank: pr === -1 ? null : pr + 1 };
  });

  rows.sort(compareKeys);
  const order = rows.map((r) => r.ticker);
  const cards = rows.map((r, i) => levelOneCard(r.e, r.d, i + 1));

  const changed = order.length !== prevOrder.length || order.some((t, i) => prevOrder[i] !== t);
  const reasons = [];
  if (changed) {
    rows.forEach((r, i) => {
      const rank = i + 1;
      if (r.prevRank === rank) return;
      const why = r.event || (r.d.chips.length ? r.d.chips.map((c) => c.text).join(" · ") : "no driver lit");
      reasons.push(r.prevRank === null ? `${r.ticker} added at #${rank} (${why})` : `${r.ticker} #${r.prevRank}→#${rank} (${why})`);
    });
    for (const t of prevOrder) if (!order.includes(t)) reasons.push(`${t} left the board`);
  }

  const snap = {};
  rows.forEach((r) => {
    snap[r.ticker] = { key: r.key, ...r.d.snap, heldSince: r.held ? r.heldSince : null };
  });

  const sections = STATES.map((state) => ({ state, cards: cards.filter((c) => c.state === state) }));
  return {
    order,
    snap,
    sections,
    hot: cards.slice(0, BOARD.hotRowMax),
    digest: cards.slice(BOARD.hotRowMax),
    changed,
    reason: changed ? reasons.join("; ") : null,
    computedAt: stampIso,
  };
}

module.exports = { buildBoard, drivers, zonesFor, priceVsZone, compareKeys, BOARD };
