/** Starred stocks per name. Behind the site gate (family or owner login). GET /api/stars/profiles, GET|PUT /api/stars/:name. */
const express = require("express");
const stars = require("../services/stars");

const router = express.Router();
router.use("/api/stars", (req, res, next) => { res.set("Cache-Control", "no-store"); next(); });

function fail(res, err) {
  if (err instanceof stars.StarsError) return res.status(err.status).json({ ok: false, error: err.message });
  console.error("[stars]", err.message);
  return res.status(500).json({ ok: false, error: "Could not read or save the starred stocks." });
}

router.get("/api/stars/profiles", async (req, res) => {
  try { res.json({ ok: true, names: await stars.profiles() }); } catch (e) { fail(res, e); }
});
router.get("/api/stars/:name", async (req, res) => {
  try { res.json({ ok: true, ...(await stars.get(req.params.name)) }); } catch (e) { fail(res, e); }
});
router.put("/api/stars/:name", async (req, res) => {
  try { res.json({ ok: true, ...(await stars.put(req.params.name, req.body && req.body.stars)) }); } catch (e) { fail(res, e); }
});

module.exports = router;
