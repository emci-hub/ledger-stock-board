/**
 * Stock Desk board (Phase 4) — the re-sort log. Every time the
 * board order changes, one row stamps the time, the new order and the reason
 * (spec §6: "every re-sort is stamped with its time and reason"). It keeps the newest
 * sortLogKeep rows (a rolling log, like the paper snapshots). The newest
 * row is also the "previous" state the protection rule compares against.
 */
const { dbExecute, dbGet } = require("../db/schema");
const BOARD = require("../config/deskBoard.json");

let tablePromise = null;
function ensureDeskBoardTable() {
  if (tablePromise) return tablePromise;
  tablePromise = dbExecute(`
    CREATE TABLE IF NOT EXISTS desk_board_sorts (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      sorted_at TEXT NOT NULL,
      order_json TEXT NOT NULL,
      snap_json TEXT NOT NULL,
      reason TEXT NOT NULL
    )`).catch((err) => {
    tablePromise = null;
    throw err;
  });
  return tablePromise;
}

async function latestSort() {
  await ensureDeskBoardTable();
  const row = await dbGet(`SELECT * FROM desk_board_sorts ORDER BY id DESC LIMIT 1`);
  if (!row) return null;
  return {
    id: Number(row.id),
    sortedAt: row.sorted_at,
    order: JSON.parse(row.order_json),
    snap: JSON.parse(row.snap_json),
    reason: row.reason,
  };
}

async function appendSort({ sortedAt, order, snap, reason }) {
  await ensureDeskBoardTable();
  await dbExecute(
    `INSERT INTO desk_board_sorts (sorted_at, order_json, snap_json, reason) VALUES (?, ?, ?, ?)`,
    [sortedAt, JSON.stringify(order), JSON.stringify(snap), reason]
  );
  // Keep a rolling window; the newest rows are the audit trail that matters.
  await dbExecute(
    `DELETE FROM desk_board_sorts WHERE id <= (SELECT MAX(id) FROM desk_board_sorts) - ?`,
    [BOARD.sortLogKeep]
  );
}

/** Board rank of one ticker from the newest sort, or null. */
async function rankOf(ticker) {
  const s = await latestSort();
  if (!s) return null;
  const i = s.order.indexOf(ticker);
  return i === -1 ? null : i + 1;
}

module.exports = { ensureDeskBoardTable, latestSort, appendSort, rankOf };
