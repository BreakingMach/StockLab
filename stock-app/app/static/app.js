/* Interactive TradingView-style terminal controls, candlestick SVG rendering, and keyboard navigation. */
(function () {
  "use strict";

  const THEME_STORAGE_KEY = "stock_terminal_theme";
  const themeBtn = document.getElementById("theme-toggle");
  const themeLabel = document.getElementById("theme-toggle-label");

  function applyTheme(mode) {
    const root = document.documentElement;
    if (mode === "light") {
      root.setAttribute("data-theme", "light");
    } else {
      root.removeAttribute("data-theme");
    }
    if (themeBtn && themeLabel) {
      themeLabel.textContent = mode === "light" ? "Light" : "Dark";
      themeBtn.setAttribute("aria-pressed", mode === "light" ? "true" : "false");
    }
  }

  let savedTheme = "light";
  try {
    savedTheme = localStorage.getItem(THEME_STORAGE_KEY) || "light";
  } catch (_err) {
    savedTheme = "light";
  }
  applyTheme(savedTheme);

  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      const isLight = document.documentElement.getAttribute("data-theme") === "light";
      const next = isLight ? "dark" : "light";
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch (_err) {
        // Ignore storage restrictions.
      }
      applyTheme(next);
    });
  }

  const motion = document.getElementById("motion");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let paused = reduced.matches;
  try { paused ||= localStorage.getItem("stocklab-paused") === "yes"; } catch {}
  function setMotion() {
    document.body.classList.toggle("paused", paused);
    motion.textContent = paused ? "Play" : "Pause";
    motion.title = (paused ? "Start" : "Pause") + " background motion";
    motion.setAttribute("aria-label", motion.title);
  }
  motion.onclick = () => {
    paused = !paused;
    try { localStorage.setItem("stocklab-paused", paused ? "yes" : "no"); } catch {}
    setMotion();
  };
  reduced.addEventListener("change", () => { if (reduced.matches) { paused = true; setMotion(); } });
  setMotion();
  function labelTables() {
    const spec = document.querySelector(".chart-meta-header > .chart-spec-strip");
    if (spec) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Price source and adjustments";
      details.append(summary);
      spec.before(details);
      details.append(spec);
      const note = details.nextElementSibling;
      if (note?.matches(".historical-only-banner")) details.append(note);
    }
    for (const table of document.querySelectorAll("table")) {
      const cols = Array.from(table.querySelectorAll("thead th"), h => h.textContent.trim());
      table.querySelectorAll("tbody tr").forEach(row => Array.from(row.cells).forEach((cell,i) => {
        cell.dataset.label = cols[i] || "";
      }));
    }
  }
  labelTables();
  const form = document.getElementById("predict-form");
  const input = document.getElementById("symbol-input");
  const submitBtn = document.getElementById("submit-btn");
  const statusBanner = document.getElementById("status-banner");
  const loadingBanner = document.getElementById("loading-banner");
  const chartEmptyState = document.getElementById("chart-empty-state");
  const chartContent = document.getElementById("chart-content");
  const newsPanel = document.getElementById("news-panel");
  const resultSection = document.getElementById("result-section");
  const pricePanel = document.getElementById("price-forecast");

  if (!form || !input || !submitBtn || !statusBanner || !loadingBanner || !chartEmptyState || !chartContent || !newsPanel || !resultSection) {
    return;
  }

  const state = {
    payload: null,
    range: "63",
    showMa5: true,
    showMa20: true,
    showVol: true,
    activeIndex: -1,
    visibleBars: [],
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

  function setBusy(isBusy) {
    if (isBusy) {
      [chartContent, newsPanel, resultSection, statusBanner, document.getElementById("forecast")].forEach(el => el.classList.add("is-hidden"));
      chartEmptyState.classList.remove("is-hidden");
      loadingBanner.querySelector("span:last-child").textContent = "Loading " + input.value + " prices and headlines…";
    }
    if (isBusy) { document.getElementById("pulse").classList.add("is-hidden"); pricePanel?.classList.add("is-hidden"); }
    if (isBusy) document.getElementById("decision").classList.add("is-hidden");
    submitBtn.disabled = false;
    submitBtn.setAttribute("aria-busy", isBusy ? "true" : "false");
    loadingBanner.classList.toggle("is-hidden", !isBusy);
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

  function showError(code, message, detail) {
    input.setAttribute("aria-invalid", "true");
    statusBanner.classList.remove("is-hidden");
    statusBanner.innerHTML =
      '<div class="status-badge">Error: ' +
      escapeHtml(code || "request_error") +
      "</div>" +
      '<p class="status-message">' +
      escapeHtml(message || "Unable to fetch or score this ticker.") +
      "</p>" +
      (detail ? '<p class="status-detail">' + escapeHtml(detail) + "</p>" : "");
    document.getElementById("forecast").classList.add("is-hidden");
    resultSection.classList.add("is-hidden");
    newsPanel.classList.add("is-hidden");
    chartContent.classList.add("is-hidden");
    chartEmptyState.classList.remove("is-hidden");
  }

  function getVisibleBars(chart) {
    const all = chart.bars || [];
    if (state.range === "all") {
      return all;
    }
    const count = Number.parseInt(state.range, 10);
    if (Number.isFinite(count) && count > 0 && all.length > count) {
      return all.slice(all.length - count);
    }
    return all;
  }

  function updateLegendAndAnnouncement(bar, announce) {
    const legend = document.getElementById("ohlc-legend");
    const srStatus = document.getElementById("chart-sr-status");
    if (!legend || !bar) {
      return;
    }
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
    if (!viewport || !state.payload || !state.payload.chart) {
      return;
    }
    const chart = state.payload.chart;
    const toolbar = chartContent.querySelector(".chart-toolbar");
    if (toolbar && !toolbar.querySelector(".line-toggle") && chart.mode === "candlestick") {
      const toggle = document.createElement("button");
      toggle.className = "tool-btn line-toggle";
      toggle.type = "button";
      toggle.textContent = "Line";
      function update() {
        toggle.classList.toggle("is-active", !!state.line);
        toggle.setAttribute("aria-pressed", String(!!state.line));
      }
      toggle.onclick = () => { state.line = !state.line; update(); renderInteractiveChart(); };
      update();
      toolbar.prepend(toggle);
    }
    const bars = getVisibleBars(chart);
    state.visibleBars = bars;
    // The summary must refer to the selected window, not the full backend history.
    if (bars.length >= 2) {
      const summary = chartContent.querySelectorAll(".summary-strip .stat-v");
      const low = Math.min(...bars.map(b => b.low ?? b.close));
      const high = Math.max(...bars.map(b => b.high ?? b.close));
      const change = 100 * (bars.at(-1).close / bars[0].close - 1);
      if (summary.length >= 3) {
        summary[0].textContent = bars[0].date + " → " + bars.at(-1).date;
        summary[1].textContent = formatPrice(low) + " / " + formatPrice(high);
        summary[2].textContent = formatSigned(change) + "%";
        if (summary[3]) {
          const up = bars.filter(b => b.close > b.open).length;
          summary[3].textContent = up + " / " + (bars.length - up);
        }
      }
      viewport.setAttribute("aria-label", "Historical daily chart for " + state.payload.symbol + " from " + bars[0].date + " to " + bars.at(-1).date);
    }
    if (bars.length < 2) {
      return;
    }
    if (state.activeIndex < 0 || state.activeIndex >= bars.length) {
      state.activeIndex = bars.length - 1;
    }

    const width = Math.max(240, Math.round(viewport.clientWidth || 860));
    const height = Math.min(580, Math.max(340, Math.round(width * .49)));
    const padLeft = 12;
    const padRight = 76;
    const padTop = 16;
    const padBottom = 28;
    const hasVol = chart.mode === "candlestick" && chart.has_volume && state.showVol;
    const volHeight = hasVol ? 68 : 0;
    const volGap = hasVol ? 14 : 0;
    const priceTop = padTop;
    const priceHeight = height - padTop - padBottom - volHeight - volGap;
    const priceBottom = priceTop + priceHeight;
    const volTop = priceBottom + volGap;
    const volBottom = volTop + volHeight;
    const plotRight = width - padRight;
    const usableW = plotRight - padLeft;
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
      parts.push('<text class="chart-axis-text" x="' + (plotRight + 8) + '" y="' + (yPos + 4) + '">' + escapeHtml(formatPrice(tickVal)) + "</text>");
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

        if (state.line) closePts.push(cx + "," + yC);
        else {
        parts.push('<line class="' + (isUp ? "wick-up" : "wick-down") + '" x1="' + cx + '" y1="' + yH + '" x2="' + cx + '" y2="' + yL + '" />');
        parts.push('<rect class="' + (isUp ? "body-up" : "body-down") + '" x="' + xLeft + '" y="' + rectY + '" width="' + bodyW.toFixed(2) + '" height="' + rectH + '" />');

        }
        if (state.showMa5 && b.ma_5 !== null && b.ma_5 !== undefined) {
          ma5Pts.push(cx + "," + p2y(b.ma_5));
        }
        if (state.showMa20 && b.ma_20 !== null && b.ma_20 !== undefined) {
          ma20Pts.push(cx + "," + p2y(b.ma_20));
        }
      } else {
        closePts.push(cx + "," + p2y(b.close));
      }
    });

    if (chart.mode === "candlestick") {
      if (state.showMa20 && ma20Pts.length >= 2) {
        parts.push('<polyline class="ma20-line" points="' + ma20Pts.join(" ") + '" />');
      }
      if (state.showMa5 && ma5Pts.length >= 2) {
        parts.push('<polyline class="ma5-line" points="' + ma5Pts.join(" ") + '" />');
      }
    } else if (closePts.length >= 2) {
      parts.push('<polyline class="spark-line" points="' + closePts.join(" ") + '" />');
    }

    if (state.line && chart.mode === "candlestick") {
      parts.push('<polyline class="price-line" points="' + closePts.join(" ") + '" />');
    }
    const lastBar = bars[bars.length - 1];
    const lastY = p2y(lastBar.close);
    const lastIsUp = chart.mode === "candlestick" ? lastBar.close >= lastBar.open : true;
    parts.push('<line class="last-price-line ' + (lastIsUp ? "is-up" : "is-down") + '" x1="' + padLeft + '" y1="' + lastY + '" x2="' + plotRight + '" y2="' + lastY + '" />');
    parts.push('<rect class="last-price-tag ' + (lastIsUp ? "is-up" : "is-down") + '" x="' + (plotRight + 2) + '" y="' + (lastY - 10) + '" width="70" height="20" rx="3" />');
    parts.push('<text class="last-price-text" x="' + (plotRight + 37) + '" y="' + (lastY + 4) + '" text-anchor="middle">' + escapeHtml(formatPrice(lastBar.close)) + "</text>");

    const tickSet = width < 520 ? [0, Math.floor(n/2), n-1] : [0, Math.floor((n - 1) / 4), Math.floor((n - 1) / 2), Math.floor((3 * (n - 1)) / 4), n - 1];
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

    const ma5Btn = document.getElementById("toggle-ma5");
    if (ma5Btn) {
      ma5Btn.onclick = function () {
        state.showMa5 = !state.showMa5;
        ma5Btn.classList.toggle("is-active", state.showMa5);
        ma5Btn.setAttribute("aria-pressed", state.showMa5 ? "true" : "false");
        renderInteractiveChart();
      };
    }
    const ma20Btn = document.getElementById("toggle-ma20");
    if (ma20Btn) {
      ma20Btn.onclick = function () {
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
    const set = (key, text) => { document.getElementById("pulse-" + key).textContent = text; };
    const prices = (data.recent_series || []).slice(-20).map(point => point.close);
    panel.classList.add("is-hidden");
    if (prices.length < 20 || !prices.every(value => Number.isFinite(value) && value > 0)) return;
    const low = Math.min(...prices), high = Math.max(...prices), last = prices[19];
    const pct = high === low ? 50 : 100 * (last - low) / (high - low);
    set("symbol", data.symbol);
    set("date", "Adjusted close " + formatPrice(last) + " · " + data.latest_data_date);
    set("pct", high === low ? "Flat" : pct.toFixed(0) + "%");
    document.getElementById("pulse-pin").style.left = pct + "%";
    set("low",formatPrice(low));
    set("high",formatPrice(high));
    const ret = 100 * (last / prices[14] - 1);
    set("return", (ret > 0 ? "+" : "") + ret.toFixed(2) + "%");
    const vol = (data.features || []).find(f => f.name === "volatility_20");
    set("vol",vol ? (100 * vol.value).toFixed(2) + "%" : "Unavailable");
    const bars = (data.chart?.bars || []).slice(-21);
    let ratio = "Unavailable";
    if (bars.length === 21 && bars.every(b => Number.isFinite(b.volume) && b.volume >= 0)
        && bars.every((b,i) => b.date === data.recent_series.at(i - 21)?.date)) {
      const average = bars.slice(0,20).reduce((sum,b) => sum + b.volume,0) / 20;
      if (average > 0) ratio = (bars[20].volume / average).toFixed(2) + "×";
    }
    set("ratio", ratio);
    panel.classList.remove("is-hidden");
  }

  function renderChart(data) {
    state.payload = data;
    state.activeIndex = -1;
    input.removeAttribute("aria-invalid");
    statusBanner.classList.add("is-hidden");
    statusBanner.innerHTML = "";

    const chart = data.chart;
    const badgeClass = "badge-neutral";
    const badgeText = "Historical prices";
    const excludedNote =
      data.excluded_today_bars > 0
        ? " (" + escapeHtml(data.excluded_today_bars) + " in-progress bar(s) for today excluded.)"
        : "";

    if (chart) {
      const ohlcNoticeHtml = chart.ohlc_status_note
        ? '<p class="ohlc-notice">' + escapeHtml(chart.ohlc_status_note) + "</p>"
        : "";
      const volDisabledAttr = chart.has_volume ? "" : " disabled";
      const volActiveCls = chart.has_volume && state.showVol ? " is-active" : "";
      const volPressed = chart.has_volume && state.showVol ? "true" : "false";
      const upDownStatHtml =
        chart.mode === "candlestick"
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
              '<td class="mono tabular">' + escapeHtml(r.date) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.open_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.high_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.low_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.close_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.change_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.volume_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.ma_5_fmt) + "</td>" +
              '<td class="mono tabular num-col">' + escapeHtml(r.ma_20_fmt) + "</td>" +
              "</tr>"
            );
          })
          .join("");
        tableHtml =
          '<details class="ohlc-table-details">' +
          "<summary>Completed Daily OHLCV Summary Table (Latest " + escapeHtml(chart.recent_rows_table.length) + " Sessions)</summary>" +
          '<div class="table-scroll"><table class="ohlc-table"><thead><tr>' +
          '<th scope="col">Date</th><th scope="col" class="num-col">Open</th><th scope="col" class="num-col">High</th>' +
          '<th scope="col" class="num-col">Low</th><th scope="col" class="num-col">Close</th><th scope="col" class="num-col">Chg</th>' +
          '<th scope="col" class="num-col">Volume</th><th scope="col" class="num-col">MA 5</th><th scope="col" class="num-col">MA 20</th>' +
          "</tr></thead><tbody>" + rows + "</tbody></table></div></details>";
      }

      chartContent.innerHTML =
        '<div class="chart-meta-header">' +
        '<div class="symbol-headline">' +
        '<h2 id="chart-panel-heading" class="terminal-symbol">' + escapeHtml(data.symbol) + "</h2>" +
        '<span class="badge ' + badgeClass + '">' + badgeText + "</span>" +
        '<span class="badge badge-info">' + escapeHtml(chart.interval) + "</span></div>" +
        '<dl class="chart-spec-strip">' +
        "<div><dt>Source</dt><dd>" + escapeHtml(chart.source) + "</dd></div>" +
        '<div><dt>Symbol</dt><dd class="mono">' + escapeHtml(chart.symbol) + "</dd></div>" +
        '<div><dt>Adjustment</dt><dd class="mono">' + escapeHtml(chart.adjustment) + "</dd></div>" +
        '<div><dt>Latest Completed Bar</dt><dd class="mono tabular">' + escapeHtml(chart.latest_completed_bar) + "</dd></div>" +
        '<div><dt>Completed Bars</dt><dd class="mono tabular">' + escapeHtml(data.completed_bars_used) + "</dd></div></dl>" +
        '<p class="historical-only-banner"><strong>Historical Data Only:</strong> ' +
        escapeHtml(chart.historical_notice) + excludedNote + "</p>" +
        ohlcNoticeHtml + (data.data_quality_note ? '<p class="ohlc-notice">' + escapeHtml(data.data_quality_note) + "</p>" : "") +
        "</div>" +
        '<div class="chart-toolbar" role="toolbar" aria-label="Chart range and overlays">' +
        '<div class="toolbar-group" role="group" aria-label="Session window">' +
        '<button type="button" class="tool-btn' + (state.range === "22" ? " is-active" : "") + '" data-range="22" aria-pressed="' + (state.range === "22") + '">1M (22D)</button>' +
        '<button type="button" class="tool-btn' + (state.range === "63" ? " is-active" : "") + '" data-range="63" aria-pressed="' + (state.range === "63") + '">3M (63D)</button>' +
        '<button type="button" class="tool-btn' + (state.range === "all" ? " is-active" : "") + '" data-range="all" aria-pressed="' + (state.range === "all") + '">6M (All)</button>' +
        "</div>" +
        '<div class="toolbar-group" role="group" aria-label="Chart indicators">' +
        '<button type="button" class="tool-btn' + (state.showMa5 ? " is-active" : "") + '" id="toggle-ma5" aria-pressed="' + state.showMa5 + '">MA 5</button>' +
        '<button type="button" class="tool-btn' + (state.showMa20 ? " is-active" : "") + '" id="toggle-ma20" aria-pressed="' + state.showMa20 + '">MA 20</button>' +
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

    labelTables();
  }

  // V3 is the active model. The /api/predict endpoint remains legacy research only.
  function renderPriceForecast(payload) {
    if (!pricePanel) return;
    const p = payload.forecast, news = payload.news;
    const symbol = escapeHtml(payload.symbol || input.value);
    if (!p) {
      pricePanel.innerHTML = '<div class="price-lead"><small>V3 · ' + symbol +
        '</small><strong>Forecast unavailable</strong><p>' +
        escapeHtml(payload.forecast_error?.message || "The latest data cannot be scored.") +
        '</p><a href="/model">View model &amp; audit ↗</a></div>';
    } else {
      const money = value => escapeHtml(p.currency + " " + formatPrice(value));
      const pct = value => escapeHtml(formatSigned(value) + "%");
      const range = values => money(values[0]) + " – " + money(values[1]);
      const tile = (label, value, note = "") => '<div><small>' + label + '</small><b>' + value +
        '</b><span>' + note + '</span></div>';
      const top = (p.contributions_bps || []).slice(0, 5).map(x =>
        '<li>' + escapeHtml(x.feature) + ': ' + escapeHtml(formatSigned(x.bps)) + ' bps</li>').join("");
      pricePanel.innerHTML =
        '<div class="price-lead"><small>V3 · ' + symbol + ' · After ' + escapeHtml(p.latest_data_date) +
        '</small><span>Experimental next adjusted close</span><strong aria-label="Experimental next closing price">' +
        money(p.candidate_next_close) + '</strong><p>Model move ' + pct(p.candidate_return_pct) +
        ' · No statistically reliable advantage over last-close baseline.</p>' +
        '<p>For the session after the displayed date; that session may already be underway or finished.</p>' +
        '<a href="/model">Model validation &amp; limitations ↗</a></div>' +
        '<div class="price-tiles">' +
        tile("01 / Last-close reference", money(p.reference_next_close), "Simple no-change baseline") +
        tile("02 / Nominal 80% model range", range(p.candidate_range), "80.37% historical test coverage; not a guarantee") +
        tile("03 / 252-session return", pct(p.year_return_pct), "MA 20 " + money(p.moving_averages["20"]) + " · MA 200 " + money(p.moving_averages["200"])) +
        tile("04 / Recent news tone", escapeHtml(news?.overall_tone || "Unavailable"), "Context only · no numeric model adjustment") +
        '</div><details class="price-details"><summary>Model inputs and estimate breakdown</summary><p>Ridge regression on 18 standardized features. Top contributions to predicted return (basis points); intercept ' +
        escapeHtml(formatSigned(p.intercept_bps)) + ' bps.</p><ul>' + top +
        '</ul><p>Baseline nominal 80% range: ' + range(p.reference_range) + '. Research only, not trading advice.</p></details>';
    }
    pricePanel.classList.remove("is-hidden");
    try { renderNewsPanel(news); }
    catch (error) { console.error("Headline rendering failed", error); }
  }

  function renderResult(data) {
    renderPulse(data);
    const parsedUp = Number.parseFloat(data.up_percent);
    const clampedUpWidth = Number.isFinite(parsedUp)
      ? Math.max(0, Math.min(100, parsedUp)).toFixed(1) + "%"
      : "50.0%";

    const featRowsHtml = (data.features || [])
      .map(function (feat, idx) {
        return (
          "<tr>" +
          '<td class="mono tabular">' + (idx + 1) + "</td>" +
          '<td><span class="feat-name mono">' + escapeHtml(feat.name) + '</span><span class="feat-label">' + escapeHtml(feat.label) + " · <code>" + escapeHtml(feat.formula) + "</code></span></td>" +
          '<td class="mono tabular num-col">' + escapeHtml(feat.formatted) + "</td>" +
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
      '<div class="table-scroll"><table class="features-table"><thead><tr>' +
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
        symbol:data.symbol, label:signal.label,
        score:(signal.score >= 0 ? "+" : "") + signal.score + " / 100",
        prob:data.calibrated.up_label + " higher", flat:data.calibrated.flat_or_down_label + " flat or lower",
        date:"After " + data.latest_data_date, inputs:Number.isFinite(signal.rsi14) ? "RSI 14 · " + signal.rsi14.toFixed(1) : "Unavailable",
        ma:signal.inputs.split("·")[0],tone:data.news?.overall_tone || "Unavailable",news:signal.news.replace(/^1 headlines/, "1 headline")
      };
      for (const [key,value] of Object.entries(fields)) document.getElementById("sig-"+key).textContent = value;
      box.classList.remove("is-hidden");
    }
    try {
      renderNewsPanel(data.news);
    } catch (error) {
      console.error("Headline rendering failed", error);
      newsPanel.textContent = "Headlines temporarily unavailable.";
      newsPanel.classList.remove("is-hidden");
    }
    labelTables();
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
      const [posW, neuW, negW] = [nw.positive_count, nw.neutral_count, nw.negative_count]
        .map(count => (100 * count / items.length).toFixed(1));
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
          const posTerms = (item.positive_terms || []).length
            ? "+[" + escapeHtml(item.positive_terms.join(", ")) + "] "
            : "";
          const negTerms = (item.negative_terms || []).length
            ? "-[" + escapeHtml(item.negative_terms.join(", ")) + "] "
            : "";
          const negatedTerms = (item.negated_terms || []).length
            ? "(negated: " + escapeHtml(item.negated_terms.join(", ")) + ")"
            : "";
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
        '<p class="sentiment-method-note"><strong>Attribution:</strong> ' + escapeHtml(nw.citation_text || "") +
        ' </p></div>' +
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
    matches.replaceChildren();
    note.textContent = "";
  }
  input.addEventListener("input", () => {
    resetSearch();
    const query = input.value.trim();
    if (query.length < 2) return;
    if (query.length > 20) return;
    timer = setTimeout(async () => {
      search = new AbortController();
      try {
        const response = await fetch("/api/symbols?q=" + encodeURIComponent(query), {signal:search.signal});
        if (!response.ok) throw Error();
        const data = await response.json();
        if (query !== input.value.trim()) return;
        for (const item of data.items) {
          const market = item.symbol.match(/\.(NS|BO)$/)?.[0] || "US";
          if (!exchange.value || exchange.value === market) {
            matches.append(new Option(item.name + " · " + item.exchange, item.symbol));
          }
        }
      } catch (e) {
        if (e.name !== "AbortError") note.textContent = "Search unavailable. Enter a ticker directly.";
      }
    }, 350);
  });
  exchange.onchange = () => input.dispatchEvent(new Event("input"));
  new ResizeObserver(() => {
    if (chartContent.clientWidth) renderInteractiveChart();
  }).observe(chartContent);

  async function submitSymbol(rawSymbol, automatic = false) {
    resetSearch();
    if (request) request.abort();
    const current = request = new AbortController();
    const cleaned = (rawSymbol || "").trim().toUpperCase();
    if (!cleaned) return;
    input.value = cleaned;

    document.querySelectorAll(".watch button").forEach(button =>
      button.setAttribute("aria-pressed", "false"));
    if (!automatic && window.history && window.history.replaceState) {
      const nextUrl = cleaned ? "/?symbol=" + encodeURIComponent(cleaned) : "/";
      window.history.replaceState(null, "", nextUrl);
    }

    const preview = automatic && !chartContent.classList.contains("is-hidden") && chartContent.querySelector("svg");
    if (preview) loadingBanner.classList.remove("is-hidden");
    else setBusy(true);
    let chartReady = Boolean(preview);
    try {
      try {
        const prices = await fetch("/api/chart?symbol=" + encodeURIComponent(cleaned), {
          signal: current.signal, headers: {Accept:"application/json"}
        });
        const snapshot = await prices.json();
        if (current !== request) return;
        if (prices.ok && snapshot.chart?.bars?.length) {
          renderChart(snapshot);
          renderPulse(snapshot);
          chartReady = true;
        } else if (!preview) {
          showError(snapshot.error?.code || "chart_error", snapshot.error?.message || "No chart data for this ticker.");
        }
      } catch (error) {
        if (current !== request) return;
        if (!preview) showError("chart_unavailable", "Could not load historical prices; checking V3 forecast separately.");
      }
      loadingBanner.querySelector("span:last-child").textContent = "Loading V3 forecast and news…";
      const response = await fetch("/api/price-forecast?symbol=" + encodeURIComponent(cleaned), {
        signal: current.signal, headers: {Accept:"application/json"}
      });
      const payload = await response.json();
      if (current !== request) return;
      if (!response.ok) throw Error(payload.error?.message || "V3 analysis unavailable");
      renderPriceForecast(payload);
      if (chartReady) {
        statusBanner.classList.add("is-hidden");
        input.removeAttribute("aria-invalid");
      }
      document.querySelectorAll(".watch button").forEach(button =>
        button.setAttribute("aria-pressed", String(button.dataset.symbol === cleaned)));
      if (input.value === cleaned) resetSearch();
    } catch (error) {
      if (current !== request) return;
      console.error("StockLab request", error);
      renderPriceForecast({symbol:cleaned, forecast_error:{message: error.message || "V3 forecast unavailable. Try again shortly."}});
    } finally {
      if (current === request) setBusy(false);
    }
  }

  // Hydrate interactive controls if the server rendered an initial result (e.g. GET /?symbol=AAPL).
  const initialScript = document.getElementById("initial-chart-payload");
  if (initialScript) {
    try {
      const initialPayload = JSON.parse(initialScript.textContent || "");
      if (initialPayload && initialPayload.chart) {
        state.payload = initialPayload;
        renderPulse(initialPayload);
        document.querySelectorAll(".watch button").forEach(btn => btn.setAttribute("aria-pressed",String(btn.dataset.symbol === initialPayload.symbol)));
        bindChartControls();
        renderInteractiveChart();
      }
    } catch (_err) {
      // Server-rendered SVG fallback remains intact.
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    let symbol = input.value.trim().toUpperCase();
    if (!symbol) return input.focus();
    const suffix = symbol.match(/\.(NS|BO)$/)?.[0];
    if (exchange.value && suffix && suffix !== exchange.value) {
      note.textContent = "The ticker suffix conflicts with the exchange. Select Auto or correct the ticker.";
      return;
    }
    if (exchange.value && exchange.value !== "US" && !symbol.includes(".")) symbol += exchange.value;
    submitSymbol(symbol);
  });

  document.querySelectorAll(".chip[data-symbol]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const sym = btn.getAttribute("data-symbol") || "";
      exchange.value = "";
      submitSymbol(sym);
    });
  });
  if (!initialScript && statusBanner.classList.contains("is-hidden")) {
    input.addEventListener("focus", () => input.select(), {once:true});
    submitSymbol(input.value || "AAPL", true);
  }
})();

