/* Progressive enhancement for theme toggling, quick symbol chips, and live /api/predict requests. */
(function () {
  "use strict";

  const THEME_STORAGE_KEY = "stock_research_theme";
  const themeBtn = document.getElementById("theme-toggle");
  const themeLabel = document.getElementById("theme-toggle-label");

  function applyTheme(mode) {
    const root = document.documentElement;
    if (mode === "dark" || mode === "light") {
      root.setAttribute("data-theme", mode);
    } else {
      root.removeAttribute("data-theme");
    }
    if (themeBtn && themeLabel) {
      const labelText =
        mode === "dark" ? "Theme: Dark" : mode === "light" ? "Theme: Light" : "Theme: Auto";
      themeLabel.textContent = labelText;
      themeBtn.setAttribute("aria-pressed", mode === "dark" ? "true" : "false");
    }
  }

  let savedTheme = "auto";
  try {
    savedTheme = localStorage.getItem(THEME_STORAGE_KEY) || "auto";
  } catch (_err) {
    savedTheme = "auto";
  }
  applyTheme(savedTheme);

  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      const current = document.documentElement.getAttribute("data-theme") || "auto";
      const next = current === "auto" ? "dark" : current === "dark" ? "light" : "auto";
      try {
        if (next === "auto") {
          localStorage.removeItem(THEME_STORAGE_KEY);
        } else {
          localStorage.setItem(THEME_STORAGE_KEY, next);
        }
      } catch (_err) {
        // Ignore storage errors in restricted environments.
      }
      applyTheme(next);
    });
  }

  const form = document.getElementById("predict-form");
  const input = document.getElementById("symbol-input");
  const submitBtn = document.getElementById("submit-btn");
  const statusBanner = document.getElementById("status-banner");
  const loadingBanner = document.getElementById("loading-banner");
  const resultSection = document.getElementById("result-section");

  if (!form || !input || !submitBtn || !statusBanner || !loadingBanner || !resultSection) {
    return;
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function setBusy(isBusy) {
    submitBtn.disabled = isBusy;
    submitBtn.setAttribute("aria-busy", isBusy ? "true" : "false");
    loadingBanner.classList.toggle("is-hidden", !isBusy);
  }

  function showError(code, message, detail) {
    input.setAttribute("aria-invalid", "true");
    resultSection.classList.add("is-hidden");
    resultSection.innerHTML = "";
    statusBanner.classList.remove("is-hidden");
    statusBanner.innerHTML =
      '<div class="status-badge">Error: ' +
      escapeHtml(code || "request_error") +
      "</div>" +
      '<p class="status-message">' +
      escapeHtml(message || "Unable to score this symbol.") +
      "</p>" +
      (detail ? '<p class="status-detail">' + escapeHtml(detail) + "</p>" : "");
  }

  function renderResult(data) {
    input.removeAttribute("aria-invalid");
    statusBanner.classList.add("is-hidden");
    statusBanner.innerHTML = "";

    const badgeClass = data.is_training_symbol ? "badge-warn" : "badge-neutral";
    const parsedUp = Number.parseFloat(data.up_percent);
    const clampedUpWidth = Number.isFinite(parsedUp)
      ? Math.max(0, Math.min(100, parsedUp)).toFixed(1) + "%"
      : "50.0%";
    const badgeText = data.is_training_symbol
      ? "Training-pool symbol (in-sample refit)"
      : "Unseen symbol (out-of-sample)";

    const excludedNote =
      data.excluded_today_bars > 0
        ? " (" + escapeHtml(data.excluded_today_bars) + " in-progress bar(s) for today excluded.)"
        : "";

    let chartHtml = "";
    if (data.chart) {
      const c = data.chart;
      chartHtml =
        '<div class="chart-card">' +
        '<div class="chart-header">' +
        "<h4>Recent Completed Adjusted Close (" +
        escapeHtml(c.bars_count) +
        " sessions)</h4>" +
        '<span class="chart-summary mono tabular">' +
        escapeHtml(c.start_date) +
        " to " +
        escapeHtml(c.end_date) +
        " (" +
        escapeHtml(c.window_change_formatted) +
        ")</span></div>" +
        '<div class="svg-wrap">' +
        '<svg viewBox="0 0 ' +
        escapeHtml(c.width) +
        " " +
        escapeHtml(c.height) +
        '" class="sparkline-svg" role="img" aria-label="Adjusted close trend for ' +
        escapeHtml(data.symbol) +
        " from " +
        escapeHtml(c.start_date) +
        " to " +
        escapeHtml(c.end_date) +
        ", low " +
        escapeHtml(c.min_close_formatted) +
        ", high " +
        escapeHtml(c.max_close_formatted) +
        '">' +
        "<title>" +
        escapeHtml(data.symbol) +
        " recent completed daily adjusted close</title>" +
        '<polygon class="spark-area" points="' +
        escapeHtml(c.area_points) +
        '" />' +
        '<polyline class="spark-line" points="' +
        escapeHtml(c.line_points) +
        '" />' +
        '<circle class="spark-dot" cx="' +
        escapeHtml(c.last_x) +
        '" cy="' +
        escapeHtml(c.last_y) +
        '" r="4.5" />' +
        "</svg></div>" +
        '<div class="chart-bounds mono tabular">' +
        "<span>Low: " +
        escapeHtml(c.min_close_formatted) +
        "</span>" +
        "<span>High: " +
        escapeHtml(c.max_close_formatted) +
        "</span>" +
        "<span>Latest (" +
        escapeHtml(data.latest_data_date) +
        "): " +
        escapeHtml(data.latest_adjusted_close_formatted) +
        "</span></div></div>";
    }

    const rowsHtml = (data.features || [])
      .map(function (feat, idx) {
        return (
          "<tr>" +
          '<td class="mono tabular">' +
          (idx + 1) +
          "</td>" +
          "<td>" +
          '<span class="feat-name mono">' +
          escapeHtml(feat.name) +
          "</span>" +
          '<span class="feat-label">' +
          escapeHtml(feat.label) +
          "</span></td>" +
          '<td class="mono formula-cell">' +
          escapeHtml(feat.formula) +
          "</td>" +
          '<td class="mono tabular num-col">' +
          escapeHtml(feat.formatted) +
          "</td></tr>"
        );
      })
      .join("");

    resultSection.innerHTML =
      '<div class="result-top">' +
      "<div>" +
      '<div class="result-title-row">' +
      '<h3 id="result-heading" class="result-symbol">' +
      escapeHtml(data.symbol) +
      "</h3>" +
      '<span class="badge ' +
      badgeClass +
      '">' +
      badgeText +
      "</span></div>" +
      '<p class="result-subnote">' +
      escapeHtml(data.symbol_cohort_note) +
      "</p></div>" +
      '<dl class="meta-pills">' +
      '<div class="meta-pill"><dt>Latest Completed Bar</dt><dd class="mono tabular">' +
      escapeHtml(data.latest_data_date) +
      "</dd></div>" +
      '<div class="meta-pill"><dt>Adjusted Close</dt><dd class="mono tabular">' +
      escapeHtml(data.latest_adjusted_close_formatted) +
      "</dd></div>" +
      '<div class="meta-pill"><dt>Completed Bars</dt><dd class="mono tabular">' +
      escapeHtml(data.completed_bars_used) +
      "</dd></div></dl></div>" +
      '<div class="score-card">' +
      '<div class="score-header">' +
      '<span class="badge badge-caution">Uncalibrated Experimental Score</span>' +
      '<span class="score-target">Target: Next-session adjusted close return &gt; 0</span>' +
      "</div>" +
      '<div class="score-grid">' +
      '<div class="score-metric score-up"><span class="score-label">Next-session higher score</span><strong class="score-value tabular">' +
      escapeHtml(data.up_percent) +
      "</strong></div>" +
      '<div class="score-metric score-down"><span class="score-label">Unchanged or lower score</span><strong class="score-value tabular">' +
      escapeHtml(data.down_or_flat_percent) +
      "</strong></div></div>" +
      '<div class="split-bar" role="img" aria-label="Uncalibrated up score ' +
      escapeHtml(data.up_percent) +
      " versus unchanged or lower score " +
      escapeHtml(data.down_or_flat_percent) +
      '"><div class="split-bar-up" style="width: ' +
      clampedUpWidth +
      '"></div></div>' +
      '<p class="session-caveat">' +
      escapeHtml(data.next_session_note) +
      excludedNote +
      "</p>" +
      '<p class="disclaimer-inline"><strong>Not trading advice:</strong> ' +
      escapeHtml(data.score_disclaimer) +
      "</p></div>" +
      chartHtml +
      '<div class="features-card">' +
      "<h4>Exact Model Input Features (Latest Completed Session)</h4>" +
      '<div class="table-scroll"><table class="features-table"><thead><tr>' +
      '<th scope="col">#</th><th scope="col">Feature</th><th scope="col">Definition</th><th scope="col" class="num-col">Value</th>' +
      "</tr></thead><tbody>" +
      rowsHtml +
      "</tbody></table></div></div>";

    resultSection.classList.remove("is-hidden");
  }

  async function submitSymbol(rawSymbol) {
    const cleaned = (rawSymbol || "").trim().toUpperCase();
    input.value = cleaned;

    if (window.history && window.history.replaceState) {
      const nextUrl = cleaned ? "/?symbol=" + encodeURIComponent(cleaned) : "/";
      window.history.replaceState(null, "", nextUrl);
    }

    setBusy(true);
    try {
      const response = await fetch("/api/predict", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ symbol: cleaned }),
      });
      const contentType = (response.headers.get("content-type") || "").toLowerCase();
      let payload = null;
      if (contentType.includes("application/json")) {
        payload = await response.json();
      }
      if (!response.ok) {
        const err = (payload && payload.error) || {};
        showError(
          err.code || "http_" + response.status,
          err.message || "Prediction request failed (HTTP " + response.status + ").",
          err.detail || null
        );
        return;
      }
      if (!payload) {
        showError("invalid_response", "Server returned an unexpected non-JSON response.", null);
        return;
      }
      renderResult(payload);
    } catch (_err) {
      showError(
        "network_error",
        "Could not reach the prediction endpoint. Verify the server is running and try again.",
        null
      );
    } finally {
      setBusy(false);
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    submitSymbol(input.value);
  });

  document.querySelectorAll(".chip[data-symbol]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const sym = btn.getAttribute("data-symbol") || "";
      submitSymbol(sym);
    });
  });
})();
