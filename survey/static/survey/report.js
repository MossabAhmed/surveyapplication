/* The drawn charts of the report (the others are plain HTML). */
(() => {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const lang = document.documentElement.lang;
  const charts = new Map();

  function base() {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 12;
    Chart.defaults.color = css("--color-base-content");
    const rtl = document.documentElement.dir === "rtl";
    Object.assign(Chart.defaults.plugins.tooltip, {
      backgroundColor: css("--color-neutral"), titleColor: "#fff", bodyColor: "#fff", padding: 10, cornerRadius: 8,
      rtl, textDirection: rtl ? "rtl" : "ltr", boxPadding: 4,
    });
  }

  /** Days grouped by week when there are too many to tell apart. */
  function series(days, range) {
    const shown = range === "all" ? days : days.slice(-Number(range));
    if (shown.length <= 100) return shown;
    const weeks = [];
    for (let end = shown.length; end > 0; end -= 7) {
      const week = shown.slice(Math.max(0, end - 7), end);
      weeks.unshift({ date: week[0].date, week: true, n: week.reduce((sum, d) => sum + d.n, 0) });
    }
    return weeks;
  }

  function timeline(canvas, range) {
    const points = series(JSON.parse(document.getElementById("timeline-data").textContent), range);
    const day = new Intl.DateTimeFormat(lang, { day: "numeric", month: "short", timeZone: "UTC" });
    const teal = css("--teal");
    charts.get(canvas)?.destroy();
    charts.set(canvas, new Chart(canvas, {
      type: "line",
      data: {
        labels: points.map((p) => day.format(new Date(p.date))),
        datasets: [{
          data: points.map((p) => p.n), borderColor: teal, backgroundColor: `${teal}1f`, fill: true, borderWidth: 2.5,
          tension: 0.3, cubicInterpolationMode: "monotone", pointRadius: points.length < 20 ? 4 : 0, pointHoverRadius: 6, pointBackgroundColor: teal,
          pointBorderColor: css("--color-base-100"), pointBorderWidth: 2,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        animation: { duration: 350 },
        plugins: {
          legend: { display: false },
          tooltip: { displayColors: false, callbacks: {
            title: ([item]) => (points[item.dataIndex].week ? `${canvas.dataset.week} ${item.label}` : item.label),
            label: (item) => `${item.parsed.y} ${canvas.dataset.unit}`,
          } },
        },
        scales: {
          x: { reverse: document.documentElement.dir === "rtl", grid: { display: false }, border: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 24 } },
          y: { position: document.documentElement.dir === "rtl" ? "right" : "left", beginAtZero: true, border: { display: false }, grid: { color: css("--color-base-300") }, ticks: { precision: 0, maxTicksLimit: 5 } },
        },
      },
    }));
  }

  function donut(canvas) {
    const parts = JSON.parse(canvas.dataset.parts);
    charts.get(canvas)?.destroy();
    charts.set(canvas, new Chart(canvas, {
      type: "doughnut",
      data: { labels: parts.map((p) => p.label), datasets: [{
        data: parts.map((p) => p.count), backgroundColor: parts.map((p) => css(`--${p.tone}`)),
        borderColor: css("--color-base-100"), borderWidth: 2, hoverOffset: 8 }] },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: "64%", layout: { padding: 8 }, animation: { duration: 350 },
        plugins: { legend: { display: false }, tooltip: { callbacks: {
          label: (item) => ` ${item.raw} (${Math.round((item.raw * 100) / item.dataset.data.reduce((a, b) => a + b, 0))}%)` } } },
      },
    }));
  }

  document.addEventListener("alpine:init", () => {
    Alpine.data("timeline", (range) => ({
      range,
      init() { this.$nextTick(() => this.draw()); document.addEventListener("themechange", () => this.draw()); },
      pick(value) { this.range = value; this.draw(); },
      draw() { base(); timeline(this.$refs.canvas, this.range); },
    }));
    /** A question shown as bars or as a ring. */
    Alpine.data("choiceChart", () => ({
      view: "bars",
      init() { document.addEventListener("themechange", () => { if (this.view === "ring") this.draw(); }); },
      pick(value) { this.view = value; if (value === "ring") this.$nextTick(() => this.draw()); },
      draw() { if (this.$refs.canvas?.isConnected) { base(); donut(this.$refs.canvas); } },
    }));
  });
})();
