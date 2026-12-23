/**
 * Site login gate (Stock Desk chunk 1a).
 *
 * Two roles, two passwords, one login page:
 *   - family: the shared site password (STOCKS_GATE_PASSWORD_HASH). Opens every
 *     ordinary page and API.
 *   - owner:  emci's own password (STOCKS_OWNER_PASSWORD_HASH). Opens everything
 *     the family password opens, plus the owner-only paths in
 *     config/siteGate.json (/signals, /dev-status, /api/dev/*, /api/admin/*).
 *     The family password never opens an owner path (Stock Desk rule R5).
 *
 * Sessions are stateless signed cookies carrying role + expiry, so a Render
 * restart does not log anyone out. The signing key is derived from
 * STOCKS_SESSION_SECRET plus that role's password hash: changing a password
 * logs out every session of that role.
 *
 * Fails closed: with STOCKS_SESSION_SECRET or STOCKS_GATE_PASSWORD_HASH unset,
 * every gated route answers 503. With STOCKS_OWNER_PASSWORD_HASH unset, owner
 * paths answer 503 and the family site keeps working.
 */

const crypto = require("crypto");
const DEFAULT_CONFIG = require("../config/siteGate.json");

const SESSION_VERSION = "v1";

/* ---------------- password hashing (scrypt) ---------------- */

function hashPassword(password, config = DEFAULT_CONFIG) {
  const { N, r, p, keyLen, saltBytes } = config.scrypt;
  const salt = crypto.randomBytes(saltBytes);
  const key = crypto.scryptSync(String(password), salt, keyLen, { N, r, p, maxmem: 256 * N * r });
  return ["scrypt", N, r, p, salt.toString("base64"), key.toString("base64")].join("$");
}

function parseHash(stored) {
  const parts = String(stored || "").trim().split("$");
  if (parts.length !== 6 || parts[0] !== "scrypt") return null;
  const [, n, r, p, saltB64, keyB64] = parts;
  const N = Number(n);
  const R = Number(r);
  const P = Number(p);
  if (![N, R, P].every((x) => Number.isInteger(x) && x > 0)) return null;
  const salt = Buffer.from(saltB64, "base64");
  const key = Buffer.from(keyB64, "base64");
  if (!salt.length || !key.length) return null;
  return { N, r: R, p: P, salt, key };
}

/** Timing-safe check. A malformed or missing stored hash never matches. */
function verifyPassword(password, stored) {
  const parsed = parseHash(stored);
  if (!parsed || !password) return false;
  let derived;
  try {
    derived = crypto.scryptSync(String(password), parsed.salt, parsed.key.length, {
      N: parsed.N,
      r: parsed.r,
      p: parsed.p,
      maxmem: 256 * parsed.N * parsed.r,
    });
  } catch {
    return false;
  }
  return crypto.timingSafeEqual(derived, parsed.key);
}

/* ---------------- shared helpers ---------------- */

/** Hash both sides first so lengths match and the token length doesn't leak. */
function safeEqualStrings(a, b) {
  const ha = crypto.createHash("sha256").update(String(a)).digest();
  const hb = crypto.createHash("sha256").update(String(b)).digest();
  return crypto.timingSafeEqual(ha, hb);
}

function bearerToken(req) {
  const header = String(req.headers.authorization || "").trim();
  const match = /^Bearer\s+(.+)$/i.exec(header);
  return match ? match[1].trim() : "";
}

function parseCookies(req) {
  const out = {};
  for (const part of String(req.headers.cookie || "").split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    if (!k) continue;
    const v = part.slice(idx + 1).trim();
    try {
      out[k] = decodeURIComponent(v);
    } catch {
      out[k] = v;
    }
  }
  return out;
}

/** Only same-site relative paths; anything else falls back to "/". */
function safeNext(next) {
  const s = String(next || "");
  if (!s.startsWith("/") || s.startsWith("//") || s.startsWith("/\\")) return "/";
  if (/[\r\n]/.test(s)) return "/";
  return s;
}

/* ---------------- the gate ---------------- */

function createSiteGate(options = {}) {
  const config = options.config || DEFAULT_CONFIG;
  const env = options.env || process.env;
  const now = options.now || (() => Date.now());

  const failures = new Map(); // ip -> [timestamps of failed logins]

  function settings() {
    return {
      secret: String(env.STOCKS_SESSION_SECRET || ""),
      familyHash: String(env.STOCKS_GATE_PASSWORD_HASH || "").trim(),
      ownerHash: String(env.STOCKS_OWNER_PASSWORD_HASH || "").trim(),
      paperToken: String(env.PAPER_SYNC_TOKEN || ""),
    };
  }

  function siteConfigured(s = settings()) {
    return Boolean(s.secret && s.familyHash);
  }

  function hashForRole(role, s) {
    if (role === "owner") return s.ownerHash;
    if (role === "family") return s.familyHash;
    return "";
  }

  function roleKey(role, s) {
    return crypto
      .createHmac("sha256", s.secret)
      .update(`ledger-session-${SESSION_VERSION}|${role}|${hashForRole(role, s)}`)
      .digest();
  }

  function signSession(role, s = settings()) {
    const hours = Number(config.sessionHours?.[role]);
    const exp = now() + hours * 3600 * 1000;
    const payload = Buffer.from(JSON.stringify({ v: SESSION_VERSION, role, exp })).toString("base64url");
    const sig = crypto.createHmac("sha256", roleKey(role, s)).update(payload).digest("base64url");
    return { value: `${payload}.${sig}`, maxAgeSeconds: Math.floor(hours * 3600) };
  }

  /** Returns { role, exp } for a valid, unexpired cookie; otherwise null. */
  function readSession(req, s = settings()) {
    if (!siteConfigured(s)) return null;
    const raw = parseCookies(req)[config.cookieName];
    if (!raw || typeof raw !== "string") return null;
    const dot = raw.indexOf(".");
    if (dot <= 0) return null;
    const payload = raw.slice(0, dot);
    const sig = raw.slice(dot + 1);
    let data;
    try {
      data = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    } catch {
      return null;
    }
    if (!data || data.v !== SESSION_VERSION) return null;
    if (data.role !== "family" && data.role !== "owner") return null;
    if (!hashForRole(data.role, s)) return null; // that role's password is unset
    const expected = crypto.createHmac("sha256", roleKey(data.role, s)).update(payload).digest("base64url");
    if (!safeEqualStrings(sig, expected)) return null;
    if (!Number.isFinite(data.exp) || data.exp <= now()) return null;
    return { role: data.role, exp: data.exp };
  }

  function cookieHeader(req, value, maxAgeSeconds) {
    const parts = [
      `${config.cookieName}=${value}`,
      "Path=/",
      "HttpOnly",
      "SameSite=Lax",
      `Max-Age=${maxAgeSeconds}`,
    ];
    // trust proxy is set in server.js, so req.secure is true behind Render's TLS.
    if (req.secure) parts.push("Secure");
    return parts.join("; ");
  }

  function isOpenPath(req) {
    return config.openPaths.includes(String(req.path).toLowerCase());
  }

  // Express routes are case-insensitive, so compare lower-cased paths.
  // Decoded too, because static files are served from the decoded path.
  function isOwnerPath(p) {
    let decoded = String(p);
    try {
      decoded = decodeURIComponent(decoded);
    } catch {
      /* keep the raw path */
    }
    const lower = decoded.toLowerCase();
    return config.ownerPathPrefixes.some((prefix) => lower.startsWith(prefix.toLowerCase()));
  }

  function wantsHtml(req) {
    if (req.method !== "GET" && req.method !== "HEAD") return false;
    if (req.path.startsWith("/api/")) return false;
    return req.accepts(["html", "json"]) === "html";
  }

  function deny(req, res, status, message) {
    if (status === 401 && wantsHtml(req)) {
      const next = encodeURIComponent(safeNext(req.originalUrl));
      return res.redirect(302, `/login?next=${next}`);
    }
    if (wantsHtml(req)) {
      res.status(status).type("html");
      return res.send(
        `<!doctype html><meta charset="utf-8"><title>Ledger</title><body style="font-family:system-ui;padding:2rem"><p>${message}</p><p><a href="/login">Sign in</a></p></body>`
      );
    }
    return res.status(status).json({ ok: false, error: message });
  }

  function gate(req, res, next) {
    if (isOpenPath(req)) return next();

    // The paper uploader and the Crowd Signal push keep their own bearer auth
    // (each fails closed by itself when its token env var is unset).
    if (req.method === "POST" && ["/api/paper/sync", "/api/signals/sync", "/api/events/sync", "/api/receipts/sync"].includes(String(req.path).toLowerCase())) {
      return next();
    }

    // Token-auth APIs check their own credential; the owner login is passed along.
    const lowerPath = String(req.path).toLowerCase();
    if ((config.tokenPathPrefixes || []).some((p) => lowerPath === p || lowerPath.startsWith(`${p}/`))) {
      req.siteSession = readSession(req);
      return next();
    }

    const s = settings();
    if (!siteConfigured(s)) {
      return deny(req, res, 503, "The site login is not configured yet.");
    }

    const session = readSession(req, s);
    req.siteSession = session;

    // The owner's uploader reads the latest snapshot with the paper token.
    if (!session && req.method === "GET" && String(req.path).toLowerCase() === "/api/paper" && s.paperToken) {
      const provided = bearerToken(req);
      if (provided && safeEqualStrings(provided, s.paperToken)) return next();
    }

    if (isOwnerPath(req.path)) {
      if (!s.ownerHash) return deny(req, res, 503, "Owner login is not configured yet.");
      if (!session) return deny(req, res, 401, "Sign in required.");
      if (session.role !== "owner") return deny(req, res, 403, "This page is owner-only.");
      return next();
    }

    if (!session) return deny(req, res, 401, "Sign in required.");
    return next();
  }

  /* ---------- throttle (failed logins per client, rolling window) ---------- */

  function recentFailures(ip) {
    const windowMs = Number(config.loginThrottle.windowMinutes) * 60 * 1000;
    const cutoff = now() - windowMs;
    const list = (failures.get(ip) || []).filter((t) => t > cutoff);
    if (list.length) failures.set(ip, list);
    else failures.delete(ip);
    return list;
  }

  function throttled(ip) {
    return recentFailures(ip).length >= Number(config.loginThrottle.maxAttempts);
  }

  function noteFailure(ip) {
    const list = recentFailures(ip);
    list.push(now());
    failures.set(ip, list);
    if (failures.size > 10000) failures.delete(failures.keys().next().value);
  }

  /* ---------- login ---------- */

  /** Checks both passwords every time so timing doesn't reveal which matched. */
  function roleForPassword(password, s) {
    const ownerOk = s.ownerHash ? verifyPassword(password, s.ownerHash) : false;
    const familyOk = verifyPassword(password, s.familyHash);
    if (ownerOk) return "owner";
    if (familyOk) return "family";
    return null;
  }

  function handleLogin(req, res) {
    const s = settings();
    const next = safeNext(req.body?.next);
    if (!siteConfigured(s)) {
      return deny(req, res, 503, "The site login is not configured yet.");
    }
    const ip = req.ip || "unknown";
    if (throttled(ip)) {
      return res.redirect(303, `/login?e=throttled&next=${encodeURIComponent(next)}`);
    }
    const role = roleForPassword(req.body?.password, s);
    if (!role) {
      noteFailure(ip);
      return res.redirect(303, `/login?e=wrong&next=${encodeURIComponent(next)}`);
    }
    failures.delete(ip);
    const { value, maxAgeSeconds } = signSession(role, s);
    res.setHeader("Set-Cookie", cookieHeader(req, value, maxAgeSeconds));
    return res.redirect(303, next);
  }

  function handleLogout(req, res) {
    res.setHeader("Set-Cookie", cookieHeader(req, "", 0));
    return res.redirect(303, "/login");
  }

  function isOwner(req) {
    return Boolean(req.siteSession && req.siteSession.role === "owner");
  }

  return {
    gate,
    handleLogin,
    handleLogout,
    readSession,
    signSession,
    isOwner,
    config,
  };
}

module.exports = {
  createSiteGate,
  hashPassword,
  verifyPassword,
  safeNext,
  safeEqualStrings,
  bearerToken,
  parseCookies,
};
