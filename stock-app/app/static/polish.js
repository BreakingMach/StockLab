/* Accessible view controls and a scale anchored to the model interval. */
(() => {
  const chart = document.getElementById("chart-content");
  if (!chart) return;

  function segmentChart() {
    const line = chart.querySelector(".line-toggle");
    if (!line || line.closest(".chart-types")) return;
    const types = document.createElement("div");
    types.className = "toolbar-group chart-types";
    types.setAttribute("role", "group");
    types.setAttribute("aria-label", "Chart type");
    const candles = document.createElement("button");
    candles.type = "button";
    candles.className = "tool-btn candles-select";
    candles.textContent = "Candles";
    const isLine = () => line.getAttribute("aria-pressed") === "true";
    const sync = () => candles.setAttribute("aria-pressed", String(!isLine()));
    // Route both choices through the chart's existing toggle so saved state agrees.
    let toCandles = false;
    candles.onclick = () => {
      if (!isLine()) return;
      toCandles = true;
      try { line.click(); } finally { toCandles = false; }
    };
    line.addEventListener("click", event => {
      if (isLine() && !toCandles) event.stopImmediatePropagation();
    }, true);
    line.before(types);
    types.append(candles, line);
    new MutationObserver(sync).observe(line, {attributes:true, attributeFilter:["aria-pressed"]});
    sync();
    for (const btn of chart.querySelectorAll("[data-range]")) {
      btn.title = btn.textContent;
      btn.textContent = btn.textContent.split(" ")[0];
    }
  }
  // Rebuild after the chart panel is replaced for a new ticker.
  new MutationObserver(segmentChart).observe(chart, {childList:true});
  document.addEventListener('DOMContentLoaded', segmentChart, {once:true});
  segmentChart();

  document.addEventListener("stocklab:forecast", ({detail:p}) => {
    const lead = document.querySelector("#price-forecast .price-lead");
    if (!lead || !p || !p.candidate_range) return;
    const [low, high] = p.candidate_range;
    const base = p.reference_next_close, estimate = p.candidate_next_close;
    if (![low,high,base,estimate].every(Number.isFinite) || high <= low) return;
    const money = n => n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
    const node = (tag, cls, label) => {
      const el = document.createElement(tag);
      el.className = cls;
      if (label) el.textContent = label;
      return el;
    };
    const band = node("figure","estimate-band");
    const caption = node("figcaption","");
    caption.append(node("span","","80% range"),node("small","","Experimental research"));
    const bounds = node("div","band-values");
    bounds.append(node("span","","Low "+money(low)),node("span","","High "+money(high)));
    const key = node("div","band-key");
    key.append(node("span","","Previous "+money(base)),node("span","","Estimate "+money(estimate)));
    band.append(caption);
    // Never pin an out-of-band previous close to a misleading boundary.
    if (low <= base && base <= high && low <= estimate && estimate <= high) {
      const track = node("div","band-track");
      track.setAttribute("aria-hidden","true");
      const offset = n => 100*(n-low)/(high-low)+"%";
      track.style.setProperty("--base",offset(base));
      track.style.setProperty("--estimate",offset(estimate));
      track.append(node("i","band-base"),node("i","band-pred"));
      band.append(track);
    }
    band.append(bounds,key);
    lead.querySelector(".estimate-band")?.remove();
    lead.append(band);
  });
})();
