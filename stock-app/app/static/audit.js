(async function loadAudit() {
  const section = document.getElementById("breakdown");
  const symbol = new URLSearchParams(location.search).get("symbol");
  if (!section || !symbol) return;
  const back = document.getElementById("back-chart");
  back.href = "/?symbol=" + encodeURIComponent(symbol);
  back.textContent = "\u2190 Back to " + symbol;
  section.hidden = false;
  const note = document.getElementById("explanation");
  note.textContent = "Loading the latest estimate for " + symbol;
  try {
    const response = await fetch("/api/price-forecast?include_news=false&symbol="+encodeURIComponent(symbol));
    const {forecast:p} = await response.json();
    if (!p) throw Error();
    note.textContent = p.symbol + " as of " + p.latest_data_date +
      ". Largest contributions in basis points of estimated return. Intercept " +
      p.intercept_bps.toFixed(2) + " bps. Baseline 80% range " +
      p.reference_range.map(x=>x.toFixed(2)).join(" to ") + " " + p.currency + ".";
    const top = p.contributions_bps.slice(0, 5);
    const peak = Math.max(...top.map(row => Math.abs(row.bps)), 0.01);
    for (const item of top) {
      const li = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = item.feature.replaceAll("_", " ");
      const track = document.createElement("div");
      track.setAttribute("aria-hidden","true");
      const fill = document.createElement("i");
      fill.style.width = 50 * Math.abs(item.bps) / peak + "%";
      fill.className = item.bps < 0 ? "decrease" : "increase";
      track.append(fill);
      const value = document.createElement("b");
      value.textContent = (item.bps > 0 ? "+" : "") + item.bps.toFixed(2) + " bps";
      li.append(name, track, value);
      document.getElementById("impacts").append(li);
    }
  } catch {
    note.textContent = "No current estimate for " + symbol;
  }
})();
