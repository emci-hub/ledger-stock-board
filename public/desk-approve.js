/**
 * Owner approve screen (Stock Desk Phase 5). Lists pending agent drafts and open
 * system proposals; each needs a written reason. Nothing changes until the owner
 * taps, and every tap is logged server-side. Text goes in with textContent only.
 */
(function () {
  "use strict";
  var root = document.getElementById("approve");

  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "cls") n.className = attrs[k];
      else n.setAttribute(k, attrs[k]);
    }
    (kids || []).forEach(function (c) { if (c) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return n;
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", dateStyle: "medium", timeStyle: "short" }) + " ET" : "unknown"; }
  function v(x) { return x === null || x === undefined ? "unknown" : String(x); }

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-Desk-Approve": "1" },
      body: JSON.stringify(body),
    }).then(function (r) { return r.json().then(function (j) { if (!j.ok) throw new Error(j.error || "Failed"); return j; }); });
  }

  function decisionBox(buttons, onTap) {
    var reason = el("textarea", { placeholder: "Reason (required, it goes in the log)" });
    var msg = el("div", { cls: "meta" });
    var btns = buttons.map(function (b) {
      var n = el("button", { cls: b.cls, type: "button", text: b.label });
      n.addEventListener("click", function () {
        var why = reason.value.trim();
        if (why.length < 3) { msg.textContent = "Write a reason first."; return; }
        btns.forEach(function (x) { x.disabled = true; });
        onTap(b.action, why).then(function (text) {
          msg.className = "done"; msg.textContent = text; reason.disabled = true;
        }).catch(function (e) {
          msg.textContent = "Not saved: " + e.message; btns.forEach(function (x) { x.disabled = false; });
        });
      });
      return n;
    });
    return [reason, el("div", { cls: "acts" }, btns), msg];
  }

  function draftCard(d) {
    var bands = d.bands ? Object.keys(d.bands).map(function (k) { var b = d.bands[k]; return k + " " + (b.low !== undefined ? "$" + b.low : "") + (b.high !== undefined ? "–$" + b.high : "+"); }).join(" · ") : "none";
    return el("div", { cls: "q" }, [
      el("strong", { text: d.ticker + " · draft v" + d.version + " · " + v(d.state) + (d.tier ? " · " + d.tier : "") }),
      el("div", { cls: "meta", text: "by " + d.author + " · " + when(d.recordedAt) }),
      el("div", { text: "Why: " + d.reason }),
      el("div", { text: "Case " + v(d.casePct) + "% · anchor " + (d.anchor === null ? "unknown" : "$" + d.anchor) + " · bands " + bands }),
      el("div", { text: "Gates: " + (d.gates.length ? d.gates.map(function (g) { return g.name + " " + v(g.date) + (g.confirmed ? "" : " (unconfirmed)"); }).join(" · ") : "none") + " · " + d.pros + " pros, " + d.cons + " cons" }),
      el("a", { href: "/api/assessments/" + encodeURIComponent(d.ticker) + "/history", text: "change log" }),
    ].concat(decisionBox([{ label: "Approve → live card", cls: "ok", action: "approve" }], function (action, why) {
      return post("/api/desk-approve/drafts/" + d.id, { reason: why }).then(function (j) { return "Approved: " + j.ticker + " is now live as v" + j.version + "."; });
    })));
  }

  function proposalCard(p) {
    return el("div", { cls: "q" }, [
      el("strong", { text: (p.ticker ? p.ticker + " · " : "Method · ") + p.kind + " — " + p.title }),
      el("div", { cls: "meta", text: "by " + p.author + " · " + when(p.createdAt) + " · method " + p.methodVersion }),
      el("pre", { text: "Change: " + p.change }),
      el("pre", { text: "Evidence: " + p.evidence }),
      el("div", { text: "Rule it amends: " + p.ruleAmended }),
      el("div", { cls: "meta", text: "Approving logs the promotion. It does not edit a card or the method by itself: the change still lands as a new record or a reviewed code change." }),
    ].concat(decisionBox([
      { label: "Approve", cls: "ok", action: "approve" },
      { label: "Reject", cls: "no", action: "reject" },
    ], function (action, why) {
      return post("/api/desk-approve/proposals/" + p.id, { action: action, reason: why }).then(function (j) { return "Logged: " + j.status + " " + when(j.at) + "."; });
    })));
  }

  function render(q) {
    root.textContent = "";
    root.appendChild(el("section", {}, [
      el("h1", { text: "Approve (owner only)" }),
      el("div", { cls: "stamp", text: "Agent drafts and system proposals wait here. Nothing reaches a card until you approve it, and every tap is logged with your reason." }),
    ]));
    root.appendChild(el("section", {}, [el("h2", { text: "Drafts (" + q.drafts.length + ")" })].concat(
      q.drafts.length ? q.drafts.map(draftCard) : [el("p", { cls: "muted", text: "No drafts waiting." })])));
    root.appendChild(el("section", {}, [el("h2", { text: "Proposals (" + q.proposals.length + ")" })].concat(
      q.proposals.length ? q.proposals.map(proposalCard) : [el("p", { cls: "muted", text: "No open proposals." })])));
  }

  fetch("/api/desk-approve/queue", { credentials: "same-origin", headers: { Accept: "application/json" } })
    .then(function (r) { return r.json(); })
    .then(function (j) { if (!j.ok) throw new Error(j.error || "Queue unavailable"); render(j); })
    .catch(function (e) { root.textContent = ""; root.appendChild(el("p", { cls: "flag", text: "Queue unavailable: " + e.message })); });
})();
