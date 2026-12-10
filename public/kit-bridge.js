/**
 * Kit bridge helper for the older pages (see kit-bridge.css). Display only.
 *  1. Gives every table cell its column name (data-label) so a phone can show each row as a small card.
 *  2. Adds the glossary ⓘ to any [data-gloss] element the page renders later.
 * The renderers fill the page after a fetch, so this watches the page and re-runs when it changes.
 */
(function () {
  "use strict";

  function headText(th) {
    const btn = th.querySelector(".th-btn");
    const src = btn || th;
    let text = "";
    src.childNodes.forEach((n) => {
      if (n.nodeType === 3) text += n.textContent;
      else if (n.nodeType === 1 && !n.classList.contains("col-plain") && !n.classList.contains("ui-tip")) text += n.textContent;
    });
    return text.replace(/[↑↓]/g, "").replace(/\s+/g, " ").trim();
  }

  function labelTable(table) {
    const ths = table.querySelectorAll("thead th");
    if (!ths.length) return;
    const names = Array.from(ths, headText);
    table.classList.add("kb-stack");
    table.querySelectorAll("tbody tr").forEach((tr) => {
      let i = 0;
      Array.from(tr.children).forEach((td) => {
        if (td.tagName === "TD" && !td.hasAttribute("colspan") && names[i] && !td.hasAttribute("data-label")) {
          td.setAttribute("data-label", names[i]);
        }
        i += Number(td.getAttribute("colspan") || 1);
      });
    });
  }

  /* ⓘ helpers for the renderers. kitTip: the page's own sentence in the bubble, the trader's word from the
     glossary on top. kitGloss: the glossary's own bubble. Both return "" if the glossary did not load. */
  window.kitTip = function (help, key) {
    const G = window.GLOSSARY;
    if (!G || !help) return "";
    const t = key && G.terms[key];
    return G.tip(help, t ? t.tech : "");
  };
  window.kitGloss = function (key) {
    const G = window.GLOSSARY;
    return G && G.tipFor ? G.tipFor(key) : "";
  };

  let queued = false;
  function run() {
    queued = false;
    document.querySelectorAll("table.data-table, table.wl-table").forEach(labelTable);
    if (window.GLOSSARY && window.GLOSSARY.hydrate) window.GLOSSARY.hydrate();
  }
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(run);
  }

  const start = () => {
    run();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
