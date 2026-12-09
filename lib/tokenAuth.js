/**
 * Bearer-token check, same pattern as POST /api/paper/sync: hash both sides,
 * timing-safe compare, and an unset env var closes the endpoint (503).
 */
const crypto = require("crypto");

function bearerFrom(req) {
  const match = /^Bearer\s+(.+)$/i.exec(String(req.headers.authorization || "").trim());
  return match ? match[1].trim() : "";
}

function tokenMatches(provided, expected) {
  if (!provided || !expected) return false;
  const a = crypto.createHash("sha256").update(provided).digest();
  const b = crypto.createHash("sha256").update(expected).digest();
  return crypto.timingSafeEqual(a, b);
}

/**
 * Which of the named env tokens the request carries.
 * @returns {{ok:true, which:string} | {ok:false, status:number, error:string}}
 */
function whichToken(req, envNames, env = process.env) {
  const configured = envNames.filter((n) => String(env[n] || ""));
  if (!configured.length) return { ok: false, status: 503, error: `${envNames.join(" / ")} not configured.` };
  const provided = bearerFrom(req);
  if (!provided) return { ok: false, status: 401, error: "Missing bearer token." };
  // Check every configured token so timing doesn't reveal which one matched.
  let which = null;
  for (const n of configured) if (tokenMatches(provided, String(env[n])) && !which) which = n;
  return which ? { ok: true, which } : { ok: false, status: 401, error: "Invalid bearer token." };
}

module.exports = { bearerFrom, tokenMatches, whichToken };
