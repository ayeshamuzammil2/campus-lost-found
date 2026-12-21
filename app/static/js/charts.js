/* Dashboard / analytics charts (Chart.js, bundled locally). Re-drawn when the theme changes. */
(function () {
  "use strict";
  const holder = document.getElementById("chart-data");
  if (!holder || typeof Chart === "undefined") return;
  const data = JSON.parse(holder.textContent);
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  let charts = [];

  function palette() {
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    return { lost: dark ? "#F3E4C9" : "#0A2947", found: "#8B5E3C", returned: dark ? "#86D1AC" : "#276B4C",
             sage: dark ? "#6F7A73" : "#B9BBA4", text: css("--text"), muted: css("--muted"), grid: css("--border") };
  }
  function base(p) {
    return { responsive: true, maintainAspectRatio: false,
      plugins: { legend: { labels: { color: p.text, usePointStyle: true, boxWidth: 8, font: { weight: "600" } } },
                 tooltip: { backgroundColor: "#0A2947", titleColor: "#F3E4C9", bodyColor: "#F3E4C9", padding: 10, cornerRadius: 8 } } };
  }
  function scales(p, stacked) {
    return { x: { stacked, ticks: { color: p.muted }, grid: { display: false }, border: { color: p.grid } },
             y: { stacked, beginAtZero: true, ticks: { color: p.muted, precision: 0 }, grid: { color: p.grid }, border: { display: false } } };
  }
  function draw() {
    charts.forEach(c => c.destroy()); charts = [];
    const p = palette(), el = id => document.getElementById(id);
    if (el("chart-daily") && data.daily) {
      charts.push(new Chart(el("chart-daily"), { type: "line", data: { labels: data.daily.labels, datasets: [
        { label: "Lost reported", data: data.daily.lost, borderColor: p.lost, backgroundColor: p.lost, tension: .12, pointRadius: 2.5, borderWidth: 2.5 },
        { label: "Found reported", data: data.daily.found, borderColor: p.found, backgroundColor: p.found, tension: .12, pointRadius: 2.5, borderWidth: 2.5 },
        { label: "Returned", data: data.daily.returned, borderColor: p.returned, backgroundColor: p.returned, tension: .12, pointRadius: 2.5, borderWidth: 2.5, borderDash: [6, 4] }] },
        options: Object.assign(base(p), { scales: scales(p, false), interaction: { mode: "index", intersect: false } }) }));
    }
    if (el("chart-categories") && data.categories) {
      charts.push(new Chart(el("chart-categories"), { type: "bar", data: { labels: data.categories.labels, datasets: [
        { label: "Lost", data: data.categories.lost, backgroundColor: p.lost, borderRadius: 6 },
        { label: "Found", data: data.categories.found, backgroundColor: p.found, borderRadius: 6 }] },
        options: Object.assign(base(p), { indexAxis: "y", scales: { x: Object.assign(scales(p, true).y, { }), y: Object.assign(scales(p, true).x, { ticks: { color: p.text } }) } }) }));
    }
    if (el("chart-status") && data.status) {
      const colors = { open: p.sage, claim_pending: p.found, returned: p.returned, closed: p.lost, expired: p.muted };
      charts.push(new Chart(el("chart-status"), { type: "doughnut", data: { labels: data.status.labels, datasets: [{ data: data.status.values,
        backgroundColor: data.status.keys.map(k => colors[k] || p.muted), borderColor: css("--surface"), borderWidth: 3 }] },
        options: Object.assign(base(p), { cutout: "66%", plugins: Object.assign(base(p).plugins, { legend: { position: "bottom", labels: { color: p.text, usePointStyle: true, boxWidth: 8, font: { weight: "600" } } } }) }) }));
    }
    if (el("chart-months") && data.months) {
      charts.push(new Chart(el("chart-months"), { type: "bar", data: { labels: data.months.labels, datasets: [
        { label: "Reported", data: data.months.reported, backgroundColor: p.lost, borderRadius: 6 },
        { label: "Matched", data: data.months.matched, backgroundColor: p.found, borderRadius: 6 },
        { label: "Returned", data: data.months.returned, backgroundColor: p.returned, borderRadius: 6 }] },
        options: Object.assign(base(p), { scales: scales(p, false) }) }));
    }
    if (el("chart-locations") && data.locations) {
      charts.push(new Chart(el("chart-locations"), { type: "bar", data: { labels: data.locations.labels, datasets: [
        { label: "Reported", data: data.locations.reported, backgroundColor: p.found, borderRadius: 6 },
        { label: "Returned", data: data.locations.returned, backgroundColor: p.returned, borderRadius: 6 }] },
        options: Object.assign(base(p), { indexAxis: "y", scales: { x: scales(p, false).y, y: Object.assign(scales(p, false).x, { ticks: { color: p.text } }) } }) }));
    }
  }
  draw();
  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
})();
