/* StockLab Neo-Brutalist terminal controls, mobile menu, feedback banners, candlestick SVG rendering, and keyboard navigation. */
(function () {
  "use strict";

  // 1. Dynamic copyright year across all pages.
  const currentYear = String(new Date().getFullYear());
  document.querySelectorAll("[data-current-year]").forEach(function (node) {
    node.textContent = currentYear;
  });

  // 2. Theme toggle (Neo-Brutalist light default + dark mode toggle) across all pages.
  const THEME_STORAGE_KEY = "stock_terminal_theme";
  const themeBtn = document.getElementById("theme-toggle");
  const themeLabel = document.getElementById("theme-toggle-label");

  function applyTheme(mode) {
    const root = document.documentElement;
    if (mode === "dark") {
      root.setAttribute("data-theme", "dark");
    } else {
      root.removeAttribute("data-theme");
    }
    if (themeBtn && themeLabel) {
      themeLabel.textContent = mode === "dark" ? "Dark" : "Light";
      themeBtn.setAttribute("aria-pressed", mode === "dark" ? "true" : "false");
    }
  }

  let savedTheme = "light";
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "dark" || stored === "light") savedTheme = stored;
  } catch (_err) {
    savedTheme = "light";
  }
  applyTheme(savedTheme);

  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      const next = isDark ? "light" : "dark";
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch (_err) {
        // Ignore storage restrictions.
      }
      applyTheme(next);
    });
  }

  // 3. Accessible mobile navigation menu across all pages.
  const menuToggle = document.getElementById("mobile-menu-toggle");
  const mobileNav = document.getElementById("mobile-nav");
  if (menuToggle && mobileNav) {
    function setMenuOpen(open) {
      mobileNav.hidden = !open;
      menuToggle.setAttribute("aria-expanded", String(open));
      const label = menuToggle.querySelector("[data-menu-label]");
      if (label) label.textContent = open ? "Close" : "Menu";
    }

    menuToggle.addEventListener("click", function () {
      setMenuOpen(mobileNav.hidden);
    });

    mobileNav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        setMenuOpen(false);
      });
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !mobileNav.hidden) {
        setMenuOpen(false);
        menuToggle.focus();
      }
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth >= 960 && !mobileNav.hidden) {
        setMenuOpen(false);
      }
    });
  }

  // 4. Terminal workbench controls (only active on main "/" page).
  const form = document.getElementById("predict-form");
  const input = document.getElementById("symbol-input");
  const submitBtn = document.getElementById("submit-btn");
  const statusBanner = document.getElementById("status-banner");
  const successBanner = document.getElementById("success-banner");
  const loadingBanner = document.getElementById("loading-banner");
  const chartEmptyState = document.getElementById("chart-empty-state");
  const chartContent = document.getElementById("chart-content");
  const newsPanel = document.getElementById("news-panel");
  const resultSection = document.getElementById("result-section");

  if (!form || !input || !submitBtn || !statusBanner || !loadingBanner || !chartEmptyState || !chartContent || !newsPanel || !resultSection) {
    return;
  }

  const state = {
    payload: null,
    range: "63",
    line: false,
    showMa5: true,
    showMa20: true,
    showVol: true,
    activeIndex: -1,
    visibleBars: [],
    lastFailedSymbol: "",
  };

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatPrice(num) {
    return Number(num).toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function sanitizeLinkUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== "string") return null;
    const trimmed = rawUrl.trim();
    if (/^https?:\/\/\S+$/i.test(trimmed)) return trimmed;
    return null;
  }

  function formatSigned(num) {
    const val = Number(num) || 0;
    return (val > 0 ? "+" : "") + val.toFixed(2);
  }

  function hideBanner(el) {
    if (el) el.classList.add("is-hidden");
  }

  function showSuccess(badge, message) {
    if (!successBanner) return;
    hideBanner(statusBanner);
    input.removeAttribute("aria-invalid");
    successBanner.innerHTML =
      '<div class="banner-body">' +
      '<span class="status-badge badge-success-ink">' + escapeHtml(badge || "Success") + "</span>" +
      '<p class="status-message" id="success-message">' + escapeHtml(message) + "</p>" +
      "</div>" +
      '<button type="button" class="banner-dismiss" data-dismiss="success-banner" aria-label="Dismiss success message">×</button>';
    successBanner.classList.remove("is-hidden");
  }

  function showError(code, message, detail, opts) {
    const options = opts || {};
    hideBanner(successBanner);
    input.setAttribute("aria-invalid", "true");
    state.lastFailedSymbol = options.retrySymbol || "";
    const retryHtml = options.retrySymbol
      ? '<div class="banner-actions"><button type="button" class="banner-retry" data-retry-symbol="' +
        escapeHtml(options.retrySymbol) + '">Retry ' + escapeHtml(options.retrySymbol) + "</button></div>"
      : "";

    statusBanner.innerHTML =
      '<div class="banner-body">' +
      '<div class="status-badge">Error: ' + escapeHtml(code || "request_error") + "</div>" +
      '<p class="status-message" id="error-message">' + escapeHtml(message || "Unable to fetch or score this ticker.") + "</p>" +
      (detail ? '<p class="status-detail" id="error-detail">' + escapeHtml(detail) + "</p>" : "") +
      retryHtml +
      "</div>" +
      '<button type="button" class="banner-dismiss" data-dismiss="status-banner" aria-label="Dismiss error message">×</button>';
    statusBanner.classList.remove("is-hidden");

    if (!options.keepPanels) {
      document.getElementById("forecast").classList.add("is-hidden");
      document.getElementById("pulse").classList.add("is-hidden");
      document.getElementById("decision").classList.add("is-hidden");
      resultSection.classList.add("is-hidden");
      newsPanel.classList.add("is-hidden");
      chartContent.classList.add("is-hidden");
      chartEmptyState.classList.remove("is-hidden");
    }
  }

  document.addEventListener("click", function (ev) {
    const dismissBtn = ev.target.closest("[data-dismiss]");
    if (dismissBtn) {
      const targetId = dismissBtn.getAttribute("data-dismiss");
      hideBanner(document.getElementById(targetId));
      return;
    }
    const retryBtn = ev.target.closest("[data-retry-symbol]");
    if (retryBtn) {
      const sym = retryBtn.getAttribute("data-retry-symbol");
      if (sym) submitSymbol(sym);
      return;
    }
    const copyBtn = ev.target.closest("#copy-link-btn");
    if (copyBtn) {
      const sym = copyBtn.getAttribute("data-copy-symbol") || input.value.trim().toUpperCase();
      const shareUrl = window.location.origin + (sym ? "/?symbol=" + encodeURIComponent(sym) : "/");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(shareUrl).then(
          function () {
            copyBtn.textContent = "Copied!";
            showSuccess("Copied", "Shareable link copied for " + (sym || "StockLab") + ".");
            setTimeout(function () { copyBtn.textContent = "Copy link"; }, 1800);
          },
          function () {
            showError("clipboard_error", "Unable to copy link automatically. Copy it from your browser address bar.", shareUrl, { keepPanels: true });
          }
        );
      } else {
        showError("clipboard_unavailable", "Clipboard API is unavailable in this browser. Copy the URL below:", shareUrl, { keepPanels: true });
      }
    }
  });

  function setBusy(isBusy) {
    const label = submitBtn.querySelector(".btn-label");
    if (isBusy) {
      document.getElementById("pulse").classList.add("is-hidden");
      document.getElementById("decision").classList.add("is-hidden");
      hideBanner(successBanner);
      if (label) label.textContent = "Analyzing…";
    } else if (label) {
      label.textContent = "Analyze";
    }
    // Keep submit button clickable so users can override/cancel slow requests.
    submitBtn.disabled = false;
    submitBtn.setAttribute("aria-busy", isBusy ? "true" : "false");
    loadingBanner.classList.toggle("is-hidden", !isBusy);
  }

  function getVisibleBars(chart) {
    const all = chart.bars || [];
    if (state.range === "all") return all;
    const count = Number.parseInt(state.range, 10);
    if (Number.isFinite(count) && count > 0 && all.length > count) {
      return all.slice(all.length - count);
    }
    return all;
  }

  function updateLegendAndAnnouncement(bar, announce) {
    const legend = document.getElementById("ohlc-legend");
    const srStatus = document.getElementById("chart-sr-status");
    if (!legend || !bar) return;
    if (state.payload && state.payload.chart && state.payload.chart.mode === "candlestick") {
      const chgClass = (bar.change_pct || 0) >= 0 ? "leg-up" : "leg-down";
      legend.innerHTML =
        '<span class="leg-item"><strong>' + escapeHtml(bar.date) + "</strong></span>" +
        '<span class="leg-item">O <strong>' + escapeHtml(bar.open_fmt) + "</strong></span>" +
        '<span class="leg-item">H <strong>' + escapeHtml(bar.high_fmt) + "</strong></span>" +
        '<span class="leg-item">L <strong>' + escapeHtml(bar.low_fmt) + "</strong></span>" +
        '<span class="leg-item">C <strong class="' + chgClass + '">' + escapeHtml(bar.close_fmt) + "</strong></span>" +
        '<span class="leg-item">Chg <strong class="' + chgClass + '">' + escapeHtml(bar.change_fmt) + "</strong></span>" +
        '<span class="leg-item">Vol <strong>' + escapeHtml(bar.volume_fmt) + "</strong></span>" +
        '<span class="leg-item leg-ma5">MA5 <strong>' + escapeHtml(bar.ma_5_fmt) + "</strong></span>" +
        '<span class="leg-item leg-ma20">MA20 <strong>' + escapeHtml(bar.ma_20_fmt) + "</strong></span>";
      if (announce && srStatus) {
        srStatus.textContent =
          bar.date +
          ": Open " + bar.open_fmt +
          ", High " + bar.high_fmt +
          ", Low " + bar.low_fmt +
          ", Close " + bar.close_fmt +
          ", Change " + bar.change_fmt +
          ", Volume " + bar.volume_fmt;
      }
    } else {
      legend.innerHTML =
        '<span class="leg-item"><strong>' + escapeHtml(bar.date) + "</strong></span>" +
        '<span class="leg-item">Adjusted Close <strong>' + escapeHtml(bar.close_fmt) + "</strong></span>";
      if (announce && srStatus) {
        srStatus.textContent = bar.date + ": Adjusted Close " + bar.close_fmt;
      }
    }
  }

  function renderInteractiveChart() {
    const viewport = document.getElementById("chart-viewport");
    if (!viewport || !state.payload || !state.payload.chart) return;
    const chart = state.payload.chart;
    const bars = getVisibleBars(chart);
    state.visibleBars = bars;
    if (bars.length < 2) return;
    if (state.activeIndex < 0 || state.activeIndex >= bars.length) {
      state.activeIndex = bars.length - 1;
    }

    const width = Math.max(260, Math.round(viewport.clientWidth || 860));
    const height = Math.min(580, Math.max(300, Math.round(width * 0.49)));
    const padLeft = 10;
    const padRight = width < 400 ? 64 : 76;
    const padTop = 16;
    const padBottom = 28;
    const hasVol = chart.mode === "candlestick" && chart.has_volume && state.showVol;
    const volHeight = hasVol ? 64 : 0;
    const volGap = hasVol ? 14 : 0;
    const priceTop = padTop;
    const priceHeight = height - padTop - padBottom - volHeight - volGap;
    const priceBottom = priceTop + priceHeight;
    const volTop = priceBottom + volGap;
    const volBottom = volTop + volHeight;
    const plotRight = width - padRight;
    const usableW = Math.max(40, plotRight - padLeft);
    const n = bars.length;
    const stepX = usableW / n;
    const bodyW = Math.max(2, Math.min(12, stepX * 0.64));

    const vals = [];
    bars.forEach(function (b) {
      if (chart.mode === "candlestick") {
        vals.push(b.high, b.low);
        if (state.showMa5 && b.ma_5 !== null && b.ma_5 !== undefined) vals.push(b.ma_5);
        if (state.showMa20 && b.ma_20 !== null && b.ma_20 !== undefined) vals.push(b.ma_20);
      } else {
        vals.push(b.close);
      }
    });
    const rawMin = Math.min.apply(null, vals);
    const rawMax = Math.max.apply(null, vals);
    const rawSpan = rawMax - rawMin;
    const padVal = rawSpan > 1e-12 ? rawSpan * 0.06 : Math.max(rawMax * 0.02, 1);
    const yMin = rawMin - padVal;
    const yMax = rawMax + padVal;
    const ySpan = yMax - yMin;

    function p2y(p) {
      return Number((priceTop + (1 - (p - yMin) / ySpan) * priceHeight).toFixed(2));
    }

    let maxVol = 0;
    if (hasVol) {
      bars.forEach(function (b) {
        if (b.volume && b.volume > maxVol) maxVol = b.volume;
      });
    }

    const parts = [];
    parts.push(
      '<svg id="terminal-svg" viewBox="0 0 ' + width + " " + height + '" class="terminal-svg" role="img" ' +
      'aria-label="' + escapeHtml(chart.symbol) + ' historical daily chart through ' + escapeHtml(chart.latest_completed_bar) + '">'
    );
    parts.push("<title>" + escapeHtml(chart.symbol) + " historical daily chart</title>");

    for (let i = 0; i < 5; i++) {
      const frac = i / 4;
      const tickVal = yMax - frac * ySpan;
      const yPos = Number((priceTop + frac * priceHeight).toFixed(2));
      parts.push('<line class="chart-grid-line" x1="' + padLeft + '" y1="' + yPos + '" x2="' + plotRight + '" y2="' + yPos + '" />');
      parts.push('<text class="chart-axis-text" x="' + (plotRight + 6) + '" y="' + (yPos + 4) + '">' + escapeHtml(formatPrice(tickVal)) + "</text>");
    }

    if (hasVol) {
      parts.push('<line class="chart-pane-divider" x1="' + padLeft + '" y1="' + (volTop - 6) + '" x2="' + plotRight + '" y2="' + (volTop - 6) + '" />');
    }

    const ma5Pts = [];
    const ma20Pts = [];
    const closePts = [];
    const centers = [];

    bars.forEach(function (b, idx) {
      const cx = Number((padLeft + (idx + 0.5) * stepX).toFixed(2));
      centers.push(cx);

      if (chart.mode === "candlestick") {
        const yO = p2y(b.open);
        const yC = p2y(b.close);
        const yH = p2y(b.high);
        const yL = p2y(b.low);
        const isUp = b.close >= b.open;
        const rectY = Number(Math.min(yO, yC).toFixed(2));
        const rectH = Number(Math.max(1.5, Math.abs(yC - yO)).toFixed(2));
        const xLeft = Number((cx - bodyW / 2).toFixed(2));

        if (hasVol && b.volume !== null && b.volume !== undefined && maxVol > 0) {
          const vh = Number(Math.max(1, (b.volume / maxVol) * volHeight).toFixed(2));
          const vy = Number((volBottom - vh).toFixed(2));
          parts.push('<rect class="' + (isUp ? "vol-up" : "vol-down") + '" x="' + xLeft + '" y="' + vy + '" width="' + bodyW.toFixed(2) + '" height="' + vh + '" />');
        }

        if (state.line) {
          closePts.push(cx + "," + yC);
        } else {
          parts.push('<line class="' + (isUp ? "wick-up" : "wick-down") + '" x1="' + cx + '" y1="' + yH + '" x2="' + cx + '" y2="' + yL + '" />');
          parts.push('<rect class="' + (isUp ? "body-up" : "body-down") + '" x="' + xLeft + '" y="' + rectY + '" width="' + bodyW.toFixed(2) + '" height="' + rectH + '" />');
        }
        if (state.showMa5 && b.ma_5 !== null && b.ma_5 !== undefined) ma5Pts.push(cx + "," + p2y(b.ma_5));
        if (state.showMa20 && b.ma_20 !== null && b.ma_20 !== undefined) ma20Pts.push(cx + "," + p2y(b.ma_20));
      } else {
        closePts.push(cx + "," + p2y(b.close));
      }
    });

    if (chart.mode === "candlestick") {
      if (state.showMa20 && ma20Pts.length >= 2) parts.push('<polyline class="ma20-line" points="' + ma20Pts.join(" ") + '" />');
      if (state.showMa5 && ma5Pts.length >= 2) parts.push('<polyline class="ma5-line" points="' + ma5Pts.join(" ") + '" />');
    } else if (closePts.length >= 2) {
      parts.push('<polyline class="spark-line" points="' + closePts.join(" ") + '" />');
    }

    if (state.line && chart.mode === "candlestick") {
      parts.push('<polyline class="price-line" points="' + closePts.join(" ") + '" />');
    }

    const lastBar = bars[bars.length - 1];
    const lastY = p2y(lastBar.close);
    const lastIsUp = chart.mode === "candlestick" ? lastBar.close >= lastBar.open : true;
    const tagW = padRight - 4;
    parts.push('<line class="last-price-line ' + (lastIsUp ? "is-up" : "is-down") + '" x1="' + padLeft + '" y1="' + lastY + '" x2="' + plotRight + '" y2="' + lastY + '" />');
    parts.push('<rect class="last-price-tag ' + (lastIsUp ? "is-up" : "is-down") + '" x="' + (plotRight + 2) + '" y="' + (lastY - 10) + '" width="' + tagW + '" height="20" rx="2" />');
    parts.push('<text class="last-price-text" x="' + (plotRight + 2 + tagW / 2) + '" y="' + (lastY + 4) + '" text-anchor="middle">' + escapeHtml(formatPrice(lastBar.close)) + "</text>");

    const tickSet = width < 520
      ? [0, Math.floor(n / 2), n - 1]
      : [0, Math.floor((n - 1) / 4), Math.floor((n - 1) / 2), Math.floor((3 * (n - 1)) / 4), n - 1];
    const uniqueTicks = Array.from(new Set(tickSet)).sort(function (a, b) { return a - b; });
    uniqueTicks.forEach(function (ti) {
      const anchor = ti === 0 ? "start" : ti === n - 1 ? "end" : "middle";
      const lbl = bars[ti].date.length === 10 ? bars[ti].date.slice(5) : bars[ti].date;
      parts.push('<text class="chart-axis-text" x="' + centers[ti] + '" y="' + (height - 6) + '" text-anchor="' + anchor + '">' + escapeHtml(lbl) + "</text>");
    });

    const activeBar = bars[state.activeIndex];
    const activeCx = centers[state.activeIndex];
    const activeCy = p2y(activeBar.close);
    parts.push('<line class="crosshair-line" x1="' + activeCx + '" y1="' + priceTop + '" x2="' + activeCx + '" y2="' + (hasVol ? volBottom : priceBottom) + '" />');
    parts.push('<line class="crosshair-line" x1="' + padLeft + '" y1="' + activeCy + '" x2="' + plotRight + '" y2="' + activeCy + '" />');
    parts.push('<circle class="crosshair-marker" cx="' + activeCx + '" cy="' + activeCy + '" r="4" />');
    parts.push("</svg>");

    viewport.innerHTML = parts.join("");
    updateLegendAndAnnouncement(activeBar, false);

    viewport.onpointermove = function (ev) {
      const rect = viewport.getBoundingClientRect();
      if (!rect.width) return;
      const svgX = ((ev.clientX - rect.left) / rect.width) * width;
      const rawIdx = Math.floor((svgX - padLeft) / stepX);
      const idx = Math.max(0, Math.min(bars.length - 1, rawIdx));
      if (idx !== state.activeIndex) {
        state.activeIndex = idx;
        renderInteractiveChart();
        updateLegendAndAnnouncement(bars[idx], false);
      }
    };
  }

  function bindChartControls() {
    const viewport = document.getElementById("chart-viewport");
    if (viewport) {
      viewport.onkeydown = function (ev) {
        const bars = state.visibleBars;
        if (!bars || bars.length === 0) return;
        let next = state.activeIndex;
        if (ev.key === "ArrowLeft") next = Math.max(0, state.activeIndex - 1);
        else if (ev.key === "ArrowRight") next = Math.min(bars.length - 1, state.activeIndex + 1);
        else if (ev.key === "Home") next = 0;
        else if (ev.key === "End") next = bars.length - 1;
        else return;
        ev.preventDefault();
        if (next !== state.activeIndex) {
          state.activeIndex = next;
          renderInteractiveChart();
          updateLegendAndAnnouncement(bars[next], true);
        }
      };
    }

    document.querySelectorAll(".tool-btn[data-range]").forEach(function (btn) {
      btn.onclick = function () {
        state.range = btn.getAttribute("data-range") || "63";
        state.activeIndex = -1;
        document.querySelectorAll(".tool-btn[data-range]").forEach(function (b) {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        renderInteractiveChart();
      };
    });

    const lineBtn = document.getElementById("toggle-line");
    if (lineBtn) {
      lineBtn.onclick = function () {
        if (lineBtn.disabled) return;
        state.line = !state.line;
        lineBtn.classList.toggle("is-active", state.line);
        lineBtn.setAttribute("aria-pressed", state.line ? "true" : "false");
        renderInteractiveChart();
      };
    }

    const ma5Btn = document.getElementById("toggle-ma5");
    if (ma5Btn) {
      ma5Btn.onclick = function () {
        if (ma5Btn.disabled) return;
        state.showMa5 = !state.showMa5;
        ma5Btn.classList.toggle("is-active", state.showMa5);
        ma5Btn.setAttribute("aria-pressed", state.showMa5 ? "true" : "false");
        renderInteractiveChart();
      };
    }

    const ma20Btn = document.getElementById("toggle-ma20");
    if (ma20Btn) {
      ma20Btn.onclick = function () {
        if (ma20Btn.disabled) return;
        state.showMa20 = !state.showMa20;
        ma20Btn.classList.toggle("is-active", state.showMa20);
        ma20Btn.setAttribute("aria-pressed", state.showMa20 ? "true" : "false");
        renderInteractiveChart();
      };
    }

    const volBtn = document.getElementById("toggle-vol");
    if (volBtn) {
      volBtn.onclick = function () {
        if (volBtn.disabled) return;
        state.showVol = !state.showVol;
        volBtn.classList.toggle("is-active", state.showVol);
        volBtn.setAttribute("aria-pressed", state.showVol ? "true" : "false");
        renderInteractiveChart();
      };
    }
  }

  function renderPulse(data) {
    const panel = document.getElementById("pulse");
    const set = function (key, text) {
      const node = document.getElementById("pulse-" + key);
      if (node) node.textContent = text;
    };
    const prices = (data.recent_series || []).slice(-20).map(function (point) { return point.close; });
    panel.classList.add("is-hidden");
    if (prices.length < 20 || !prices.every(function (value) { return Number.isFinite(value) && value > 0; })) return;
    const low = Math.min.apply(null, prices);
    const high = Math.max.apply(null, prices);
    const last = prices[19];
    const pct = high === low ? 50 : (100 * (last - low)) / (high - low);
    set("symbol", data.symbol);
    set("date", "Adjusted close " + formatPrice(last) + " · " + data.latest_data_date);
    set("pct", high === low ? "Flat" : pct.toFixed(0) + "%");
    document.getElementById("pulse-pin").style.left = pct + "%";
    set("low", formatPrice(low));
    set("high", formatPrice(high));
    const ret = 100 * (last / prices[14] - 1);
    set("return", (ret > 0 ? "+" : "") + ret.toFixed(2) + "%");
    const vol = (data.features || []).find(function (f) { return f.name === "volatility_20"; });
    set("vol", vol ? (100 * vol.value).toFixed(2) + "%" : "Unavailable");
    const bars = ((data.chart && data.chart.bars) || []).slice(-21);
    let ratio = "Unavailable";
    if (
      bars.length === 21 &&
      bars.every(function (b) { return Number.isFinite(b.volume) && b.volume >= 0; }) &&
      bars.every(function (b, i) {
        const ref = data.recent_series[data.recent_series.length - 21 + i];
        return ref && b.date === ref.date;
      })
    ) {
      const average = bars.slice(0, 20).reduce(function (sum, b) { return sum + b.volume; }, 0) / 20;
      if (average > 0) ratio = (bars[20].volume / average).toFixed(2) + "×";
    }
    set("ratio", ratio);
    panel.classList.remove("is-hidden");
  }

  function renderResult(data, opts) {
    const options = opts || {};
    renderPulse(data);
    state.payload = data;
    state.activeIndex = -1;
    input.removeAttribute("aria-invalid");
    hideBanner(statusBanner);

    document.title = data.symbol + " — StockLab Equity Research Terminal";

    const chart = data.chart;
    const isCandle = chart && chart.mode === "candlestick";
    const badgeClass = data.is_training_symbol ? "badge-warn" : "badge-neutral";
    const badgeText = data.is_training_symbol
      ? "Training-pool symbol (in-sample refit)"
      : "Unseen symbol (out-of-sample)";
    const excludedNote =
      data.excluded_today_bars > 0
        ? " (" + escapeHtml(data.excluded_today_bars) + " in-progress bar(s) for today excluded.)"
        : "";

    if (chart) {
      const ohlcNoticeHtml = chart.ohlc_status_note
        ? '<p class="ohlc-notice">' + escapeHtml(chart.ohlc_status_note) + "</p>"
        : "";
      const candleDisabled = isCandle ? "" : " disabled";
      const volDisabledAttr = chart.has_volume ? "" : " disabled";
      const volActiveCls = chart.has_volume && state.showVol ? " is-active" : "";
      const volPressed = chart.has_volume && state.showVol ? "true" : "false";
      const upDownStatHtml = isCandle
        ? '<div class="summary-stat"><span class="stat-k">Up / Down Bars</span><strong class="stat-v mono tabular">' +
          escapeHtml(chart.summary.up_sessions) + " / " + escapeHtml(chart.summary.down_or_flat_sessions) +
          "</strong></div>"
        : "";

      let tableHtml = "";
      if (chart.recent_rows_table && chart.recent_rows_table.length > 0) {
        const rows = chart.recent_rows_table
          .map(function (r) {
            return (
              "<tr>" +
              '<td class="mono tabular" data-label="Date">' + escapeHtml(r.date) + "</td>" +
              '<td class="mono tabular num-col" data-label="Open">' + escapeHtml(r.open_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="High">' + escapeHtml(r.high_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="Low">' + escapeHtml(r.low_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="Close">' + escapeHtml(r.close_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="Chg">' + escapeHtml(r.change_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="Volume">' + escapeHtml(r.volume_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="MA 5">' + escapeHtml(r.ma_5_fmt) + "</td>" +
              '<td class="mono tabular num-col" data-label="MA 20">' + escapeHtml(r.ma_20_fmt) + "</td>" +
              "</tr>"
            );
          })
          .join("");
        tableHtml =
          '<details class="ohlc-table-details">' +
          "<summary>Completed Daily OHLCV Summary Table (Latest " + escapeHtml(chart.recent_rows_table.length) + " Sessions)</summary>" +
          '<div class="responsive-table-wrap"><table class="ohlc-table stack-mobile"><thead><tr>' +
          '<th scope="col">Date</th><th scope="col" class="num-col">Open</th><th scope="col" class="num-col">High</th>' +
          '<th scope="col" class="num-col">Low</th><th scope="col" class="num-col">Close</th><th scope="col" class="num-col">Chg</th>' +
          '<th scope="col" class="num-col">Volume</th><th scope="col" class="num-col">MA 5</th><th scope="col" class="num-col">MA 20</th>' +
          "</tr></thead><tbody>" + rows + "</tbody></table></div></details>";
      }

      chartContent.innerHTML =
        '<div class="chart-meta-header">' +
        '<div class="symbol-headline">' +
        '<div class="symbol-headline-left">' +
        '<h2 id="chart-panel-heading" class="terminal-symbol">' + escapeHtml(data.symbol) + "</h2>" +
        '<span class="badge ' + badgeClass + '">' + badgeText + "</span>" +
        '<span class="badge badge-info">' + escapeHtml(chart.interval) + "</span></div>" +
        '<button type="button" id="copy-link-btn" class="tool-btn copy-link-btn" data-copy-symbol="' + escapeHtml(data.symbol) +
        '" aria-label="Copy shareable link for ' + escapeHtml(data.symbol) + '">Copy link</button></div>' +
        '<dl class="chart-spec-strip">' +
        "<div><dt>Source</dt><dd>" + escapeHtml(chart.source) + "</dd></div>" +
        '<div><dt>Symbol</dt><dd class="mono">' + escapeHtml(chart.symbol) + "</dd></div>" +
        '<div><dt>Adjustment</dt><dd class="mono">' + escapeHtml(chart.adjustment) + "</dd></div>" +
        '<div><dt>Latest Completed Bar</dt><dd class="mono tabular">' + escapeHtml(chart.latest_completed_bar) + "</dd></div>" +
        '<div><dt>Completed Bars</dt><dd class="mono tabular">' + escapeHtml(data.completed_bars_used) + "</dd></div></dl>" +
        '<p class="historical-only-banner"><strong>Historical Data Only:</strong> ' +
        escapeHtml(chart.historical_notice) + excludedNote + "</p>" +
        ohlcNoticeHtml +
        "</div>" +
        '<div class="chart-toolbar" role="toolbar" aria-label="Chart range and overlays">' +
        '<div class="toolbar-group" role="group" aria-label="Session window">' +
        '<button type="button" class="tool-btn' + (state.range === "22" ? " is-active" : "") + '" data-range="22" aria-pressed="' + (state.range === "22") + '">1M (22D)</button>' +
        '<button type="button" class="tool-btn' + (state.range === "63" ? " is-active" : "") + '" data-range="63" aria-pressed="' + (state.range === "63") + '">3M (63D)</button>' +
        '<button type="button" class="tool-btn' + (state.range === "all" ? " is-active" : "") + '" data-range="all" aria-pressed="' + (state.range === "all") + '">6M (All)</button>' +
        "</div>" +
        '<div class="toolbar-group" role="group" aria-label="Chart display and indicators">' +
        '<button type="button" class="tool-btn line-toggle' + (isCandle && state.line ? " is-active" : "") + '" id="toggle-line" aria-pressed="' + (isCandle && state.line) + '"' + candleDisabled + ">Line</button>" +
        '<button type="button" class="tool-btn' + (isCandle && state.showMa5 ? " is-active" : "") + '" id="toggle-ma5" aria-pressed="' + (isCandle && state.showMa5) + '"' + candleDisabled + ">MA 5</button>" +
        '<button type="button" class="tool-btn' + (isCandle && state.showMa20 ? " is-active" : "") + '" id="toggle-ma20" aria-pressed="' + (isCandle && state.showMa20) + '"' + candleDisabled + ">MA 20</button>" +
        '<button type="button" class="tool-btn' + volActiveCls + '" id="toggle-vol" aria-pressed="' + volPressed + '"' + volDisabledAttr + ">Volume</button>" +
        "</div></div>" +
        '<div id="ohlc-legend" class="ohlc-legend mono tabular" aria-live="off"></div>' +
        '<div id="chart-viewport" class="chart-viewport" tabindex="0" role="region" ' +
        'aria-roledescription="interactive historical daily candlestick chart" ' +
        'aria-label="Historical daily chart for ' + escapeHtml(data.symbol) + ' from ' + escapeHtml(chart.start_date) + ' to ' + escapeHtml(chart.end_date) + '" ' +
        'aria-describedby="chart-kbd-help"></div>' +
        '<p id="chart-kbd-help" class="chart-kbd-help">Hover or focus chart and use <kbd>←</kbd> <kbd>→</kbd> <kbd>Home</kbd> <kbd>End</kbd> keys to inspect individual completed daily OHLC bars.</p>' +
        '<div id="chart-sr-status" class="sr-only" aria-live="polite"></div>' +
        '<div class="summary-strip">' +
        '<div class="summary-stat"><span class="stat-k">Period Range</span><strong class="stat-v mono tabular">' + escapeHtml(chart.start_date) + " → " + escapeHtml(chart.end_date) + "</strong></div>" +
        '<div class="summary-stat"><span class="stat-k">Period Low / High</span><strong class="stat-v mono tabular">' + escapeHtml(chart.min_close_formatted) + " / " + escapeHtml(chart.max_close_formatted) + "</strong></div>" +
        '<div class="summary-stat"><span class="stat-k">Window Change</span><strong class="stat-v mono tabular">' + escapeHtml(chart.window_change_formatted) + "</strong></div>" +
        upDownStatHtml +
        "</div>" +
        tableHtml;

      chartEmptyState.classList.add("is-hidden");
      chartContent.classList.remove("is-hidden");
      bindChartControls();
      renderInteractiveChart();
    }

    const parsedUp = Number.parseFloat(data.up_percent);
    const clampedUpWidth = Number.isFinite(parsedUp)
      ? Math.max(0, Math.min(100, parsedUp)).toFixed(1) + "%"
      : "50.0%";

    const featRowsHtml = (data.features || [])
      .map(function (feat, idx) {
        return (
          "<tr>" +
          '<td class="mono tabular" data-label="#">' + (idx + 1) + "</td>" +
          '<td data-label="Feature"><span class="feat-name mono">' + escapeHtml(feat.name) + '</span><span class="feat-label">' + escapeHtml(feat.label) + " · <code>" + escapeHtml(feat.formula) + "</code></span></td>" +
          '<td class="mono tabular num-col" data-label="Value">' + escapeHtml(feat.formatted) + "</td>" +
          "</tr>"
        );
      })
      .join("");

    resultSection.innerHTML =
      '<details><summary>Original uncalibrated model and features</summary>' +
      '<div class="score-panel-top">' +
      '<h2 id="score-panel-heading">Experimental Next-Session Score</h2>' +
      '<span class="badge badge-caution">Uncalibrated · Not Trading Advice</span></div>' +
      '<p class="score-target">XGBoost · Uncalibrated model probabilities<br>Next-session adjusted close return &gt; 0</p>' +
      '<div class="score-grid">' +
      '<div class="score-metric score-up"><span class="score-label">Higher close</span><strong class="score-value tabular">' + escapeHtml(data.up_percent) + "</strong></div>" +
      '<div class="score-metric score-down"><span class="score-label">Unchanged or lower</span><strong class="score-value tabular">' + escapeHtml(data.down_or_flat_percent) + "</strong></div></div>" +
      '<div class="split-bar" role="img" aria-label="Uncalibrated up score ' + escapeHtml(data.up_percent) + " versus unchanged or lower score " + escapeHtml(data.down_or_flat_percent) + '"><div class="split-bar-up" style="width: ' + clampedUpWidth + '"></div></div>' +
      '<p class="session-caveat">' + escapeHtml(data.next_session_note) + "</p>" +
      '<p class="result-subnote">' + escapeHtml(data.symbol_cohort_note) + "</p>" +
      '<p class="disclaimer-inline"><strong>Not trading advice:</strong> ' + escapeHtml(data.score_disclaimer) + "</p>" +
      '<div class="features-block"><h3>Exact 6 Model Features (Latest Completed Bar)</h3>' +
      '<div class="responsive-table-wrap"><table class="features-table stack-mobile"><thead><tr>' +
      '<th scope="col">#</th><th scope="col">Feature</th><th scope="col" class="num-col">Value</th>' +
      "</tr></thead><tbody>" + featRowsHtml + "</tbody></table></div></div></details>";

    resultSection.classList.remove("is-hidden");

    const forecast = document.getElementById("forecast");
    forecast.classList.toggle("is-hidden", !data.calibrated);
    if (data.calibrated) {
      document.getElementById("forecast-symbol").textContent = data.symbol;
      document.getElementById("bias-note").textContent = data.calibrated.bias_note;
      document.getElementById("cal-up").textContent = data.calibrated.up_label;
      document.getElementById("cal-down").textContent = data.calibrated.flat_or_down_label;
    }

    const box = document.getElementById("decision");
    const signal = data.signal;
    if (signal && data.calibrated) {
      box.dataset.side = signal.label;
      const fields = {
        symbol: data.symbol + " · Research signal",
        label: signal.label,
        score: (signal.score >= 0 ? "+" : "") + signal.score + " / 100",
        prob: data.calibrated.up_label + " higher · " + data.calibrated.flat_or_down_label + " flat or lower",
        date: "After " + data.latest_data_date,
        inputs: signal.inputs,
        news: signal.news,
      };
      for (const [key, value] of Object.entries(fields)) {
        const el = document.getElementById("sig-" + key);
        if (el) el.textContent = value;
      }
      box.classList.remove("is-hidden");
    }

    renderNewsPanel(data.news);

    if (!options.silent) {
      showSuccess(
        "Loaded",
        "Loaded " + data.symbol + " · " + data.completed_bars_used + " completed daily bars analyzed (latest: " + data.latest_data_date + ")."
      );
    }
  }

  function renderNewsPanel(nw) {
    if (!nw) {
      newsPanel.classList.add("is-hidden");
      newsPanel.innerHTML = "";
      return;
    }

    const statusBadgeClass =
      nw.status === "ok"
        ? "badge-info"
        : nw.status === "stale" || nw.status === "rate_limited"
          ? "badge-warn"
          : "badge-neutral";

    const items = nw.items || [];
    let bodyHtml = "";
    if (items.length > 0) {
      const tickerHtml = items
        .map(function (item) {
          const safeUrl = sanitizeLinkUrl(item.url);
          const sentLbl = escapeHtml(item.sentiment_label);
          const linkEl = safeUrl
            ? '<a href="' + escapeHtml(safeUrl) + '" target="_blank" rel="noopener noreferrer" class="ticker-pill-link">' + escapeHtml(item.title) + "</a>"
            : '<span class="ticker-pill-text">' + escapeHtml(item.title) + "</span>";
          return (
            '<div class="ticker-pill"><span class="sent-tag sent-' + sentLbl + '">' +
            sentLbl + " " + escapeHtml(formatSigned(item.sentiment_score)) +
            "</span>" + linkEl + "</div>"
          );
        })
        .join("");

      const totalN = items.length;
      const posW = ((nw.positive_count * 100) / totalN).toFixed(1);
      const neuW = ((nw.neutral_count * 100) / totalN).toFixed(1);
      const negW = ((nw.negative_count * 100) / totalN).toFixed(1);

      const listHtml = items
        .map(function (item) {
          const safeUrl = sanitizeLinkUrl(item.url);
          const sentLbl = escapeHtml(item.sentiment_label);
          const relLbl = item.relevance === "direct" ? "Direct mention" : "Feed-associated";
          const pubTime = item.published_at
            ? '<time class="news-time mono tabular">' + escapeHtml(item.published_at) + "</time>"
            : "";
          const linkTitle = safeUrl
            ? '<a href="' + escapeHtml(safeUrl) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(item.title) + "</a>"
            : "<span>" + escapeHtml(item.title) + "</span>";
          const posTerms = (item.positive_terms || []).length ? "+[" + escapeHtml(item.positive_terms.join(", ")) + "] " : "";
          const negTerms = (item.negative_terms || []).length ? "-[" + escapeHtml(item.negative_terms.join(", ")) + "] " : "";
          const negatedTerms = (item.negated_terms || []).length ? "(negated: " + escapeHtml(item.negated_terms.join(", ")) + ")" : "";
          const termsHtml =
            posTerms || negTerms
              ? '<p class="news-terms mono">Matched lexicon terms: ' + posTerms + negTerms + negatedTerms + "</p>"
              : "";

          return (
            '<li class="news-item"><div class="news-item-meta">' +
            '<span class="sent-tag sent-' + sentLbl + '">' + sentLbl + " (" + escapeHtml(formatSigned(item.sentiment_score)) + ")</span>" +
            '<span class="badge badge-neutral">' + relLbl + "</span>" +
            '<span class="news-pub">' + escapeHtml(item.publisher || "Unknown publisher") + "</span>" +
            pubTime +
            '</div><div class="news-item-title">' + linkTitle + "</div>" + termsHtml + "</li>"
          );
        })
        .join("");

      bodyHtml =
        '<div class="news-ticker-strip" role="region" aria-label="Recent headline summary">' + tickerHtml + "</div>" +
        '<div class="sentiment-summary-box">' +
        '<div class="sentiment-summary-top"><div><span class="sent-k">Aggregate Tone</span><strong class="sent-tone">' +
        escapeHtml(nw.overall_tone) + "</strong></div>" +
        '<div class="sent-counts mono tabular">' +
        '<span class="sent-tag sent-positive">Pos ' + escapeHtml(nw.positive_count) + "</span>" +
        '<span class="sent-tag sent-neutral">Neu ' + escapeHtml(nw.neutral_count) + "</span>" +
        '<span class="sent-tag sent-negative">Neg ' + escapeHtml(nw.negative_count) + "</span>" +
        '<span class="sent-mean">Mean ' + escapeHtml(formatSigned(nw.mean_sentiment_score)) + "</span></div></div>" +
        '<div class="sentiment-meter" role="img" aria-label="Positive ' + escapeHtml(nw.positive_count) + ", neutral " + escapeHtml(nw.neutral_count) + ", negative " + escapeHtml(nw.negative_count) + ' headlines">' +
        '<div class="meter-pos" style="width:' + posW + '%"></div>' +
        '<div class="meter-neu" style="width:' + neuW + '%"></div>' +
        '<div class="meter-neg" style="width:' + negW + '%"></div></div>' +
        '<p class="tentative-relevance-note"><strong>Tentative Directional Relevance:</strong> ' + escapeHtml(nw.tentative_relevance_note) + "</p>" +
        '<p class="sentiment-method-note"><strong>Method:</strong> ' + escapeHtml(nw.method_description) + "</p>" +
        '<p class="sentiment-method-note"><strong>Attribution:</strong> ' + escapeHtml(nw.citation_text || "") + " </p></div>" +
        '<ul class="news-list">' + listHtml + "</ul>";
    } else {
      bodyHtml =
        '<p class="tentative-relevance-note">' + escapeHtml(nw.tentative_relevance_note) + "</p>" +
        '<p class="sentiment-method-note"><strong>Method:</strong> ' + escapeHtml(nw.method_description) + "</p>";
    }

    newsPanel.innerHTML =
      '<div class="news-header"><div class="news-title-group"><h2 id="news-heading">Symbol News &amp; Headline Sentiment</h2>' +
      '<span class="badge ' + statusBadgeClass + '">Status: ' + escapeHtml(nw.status) + "</span></div>" +
      '<span class="news-source-meta">Source: ' + escapeHtml(nw.source_name) + "</span></div>" +
      '<p class="news-status-note">' + escapeHtml(nw.status_note) + "</p>" +
      bodyHtml;
    newsPanel.classList.remove("is-hidden");
  }

  const exchange = document.querySelector("#exchange");
  const matches = document.querySelector("#matches");
  const note = document.querySelector("#search-note");
  let timer, search, request;

  function resetSearch() {
    clearTimeout(timer);
    if (search) search.abort();
    if (matches) matches.replaceChildren();
    if (note) note.textContent = "";
  }

  input.addEventListener("input", function () {
    resetSearch();
    const query = input.value.trim();
    if (query.length < 2 || query.length > 20) return;
    timer = setTimeout(async function () {
      search = new AbortController();
      try {
        const response = await fetch("/api/symbols?q=" + encodeURIComponent(query), { signal: search.signal });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (query !== input.value.trim()) return;
        for (const item of data.items) {
          const market = item.symbol.match(/\.(NS|BO)$/)?.[0] || "US";
          if (!exchange || !exchange.value || exchange.value === market) {
            matches.append(new Option(item.name + " · " + item.exchange, item.symbol));
          }
        }
      } catch (e) {
        if (e.name !== "AbortError" && note) {
          note.textContent = "Search unavailable. Enter a ticker directly.";
        }
      }
    }, 350);
  });

  if (exchange) {
    exchange.onchange = function () {
      input.dispatchEvent(new Event("input"));
    };
  }

  new ResizeObserver(function () {
    if (chartContent.clientWidth) renderInteractiveChart();
  }).observe(chartContent);

  async function submitSymbol(rawSymbol, automatic) {
    resetSearch();
    if (request) request.abort();
    const current = (request = new AbortController());
    const cleaned = (rawSymbol || "").trim().toUpperCase();
    input.value = cleaned;

    document.querySelectorAll(".watch button").forEach(function (button) {
      button.setAttribute("aria-pressed", "false");
    });

    if (!automatic && window.history && window.history.replaceState) {
      const nextUrl = cleaned ? "/?symbol=" + encodeURIComponent(cleaned) : "/";
      window.history.replaceState(null, "", nextUrl);
    }

    setBusy(true);
    try {
      const response = await fetch("/api/predict", {
        signal: current.signal,
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ symbol: cleaned }),
      });
      const contentType = (response.headers.get("content-type") || "").toLowerCase();
      let payload = null;
      if (contentType.includes("application/json")) {
        payload = await response.json();
      }
      if (current !== request) return;
      if (!response.ok) {
        const err = (payload && payload.error) || {};
        const retryable = response.status >= 500;
        showError(
          err.code || "http_" + response.status,
          err.message || "Prediction request failed (HTTP " + response.status + ").",
          err.detail || null,
          { retrySymbol: retryable ? cleaned : "" }
        );
        return;
      }
      if (!payload) {
        showError("invalid_response", "Server returned an unexpected non-JSON response.", null, { retrySymbol: cleaned });
        return;
      }
      renderResult(payload, { silent: Boolean(automatic) });
      document.querySelectorAll(".watch button").forEach(function (button) {
        button.setAttribute("aria-pressed", String(button.dataset.symbol === cleaned));
      });
      if (input.value === cleaned) resetSearch();
    } catch (_err) {
      if (current !== request) return;
      showError(
        "network_error",
        "Could not reach the prediction endpoint. Verify the server is running and try again.",
        null,
        { retrySymbol: cleaned }
      );
    } finally {
      if (current === request) setBusy(false);
    }
  }

  // Hydrate interactive controls if server rendered an initial result (e.g. GET /?symbol=AAPL).
  const initialScript = document.getElementById("initial-chart-payload");
  if (initialScript) {
    try {
      const initialPayload = JSON.parse(initialScript.textContent || "");
      if (initialPayload && initialPayload.chart) {
        state.payload = initialPayload;
        renderPulse(initialPayload);
        bindChartControls();
        renderInteractiveChart();
        document.querySelectorAll(".watch button").forEach(function (button) {
          button.setAttribute("aria-pressed", String(button.dataset.symbol === initialPayload.symbol));
        });
      }
    } catch (_err) {
      // Server-rendered SVG fallback remains intact.
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    let symbol = input.value.trim().toUpperCase();
    if (!symbol) {
      showError(
        "empty_symbol",
        "Please enter an equity ticker symbol (for example, AAPL or RELIANCE.NS).",
        null,
        { keepPanels: Boolean(state.payload) }
      );
      input.focus();
      return;
    }
    const suffix = symbol.match(/\.(NS|BO)$/)?.[0];
    if (exchange && exchange.value && suffix && suffix !== exchange.value) {
      const msg = "The ticker suffix (" + suffix + ") conflicts with the selected exchange (" + exchange.value + "). Select Auto or correct the ticker.";
      if (note) note.textContent = msg;
      showError("exchange_conflict", msg, null, { keepPanels: Boolean(state.payload) });
      input.focus();
      return;
    }
    if (exchange && exchange.value && exchange.value !== "US" && !symbol.includes(".")) {
      symbol += exchange.value;
    }
    submitSymbol(symbol, false);
  });

  document.querySelectorAll(".chip[data-symbol]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const sym = (btn.getAttribute("data-symbol") || "").trim();
      if (!sym) return;
      if (exchange) exchange.value = "";
      submitSymbol(sym, false);
    });
  });

  if (!initialScript && !input.value && statusBanner.classList.contains("is-hidden")) {
    input.addEventListener("focus", function () { input.select(); }, { once: true });
    submitSymbol("AAPL", true);
  }
})();
