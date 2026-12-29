/* Shared progressive enhancement for StockLab static pages (mobile menu, dynamic year, launch state styling). */
(function () {
  "use strict";

  const yearNodes = document.querySelectorAll("[data-current-year]");
  const currentYear = String(new Date().getFullYear());
  yearNodes.forEach(function (node) {
    node.textContent = currentYear;
  });

  const toggle = document.getElementById("mobile-menu-toggle");
  const nav = document.getElementById("mobile-nav");
  if (toggle && nav) {
    function setOpen(open) {
      nav.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      const label = toggle.querySelector("[data-menu-label]");
      if (label) label.textContent = open ? "Close" : "Menu";
    }

    toggle.addEventListener("click", function () {
      setOpen(nav.hidden);
    });

    nav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        setOpen(false);
      });
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !nav.hidden) {
        setOpen(false);
        toggle.focus();
      }
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth > 760 && !nav.hidden) {
        setOpen(false);
      }
    });
  }

  // Sync launch.html status box visual state without altering launch polling script API.
  const statusEl = document.getElementById("status");
  if (statusEl && typeof MutationObserver !== "undefined") {
    function syncStatusState() {
      const txt = (statusEl.textContent || "").toLowerCase();
      if (txt.includes("ready")) {
        statusEl.setAttribute("data-state", "success");
      } else if (txt.includes("longer than expected") || txt.includes("error")) {
        statusEl.setAttribute("data-state", "error");
      } else {
        statusEl.setAttribute("data-state", "loading");
      }
    }
    syncStatusState();
    new MutationObserver(syncStatusState).observe(statusEl, {
      childList: true,
      characterData: true,
      subtree: true,
    });
  }
})();
