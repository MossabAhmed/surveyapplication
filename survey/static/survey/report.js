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

  // Kept when the page is drawn again with new responses.
  let period = "30";
  const views = {};

  /** Print the chosen parts; the page is put back as it was afterwards. */
  async function printParts(parts, correlation, ready = () => {}) {
    const root = document.getElementById("live-page");
    const title = root.querySelector("[data-export-title]");
    const questions = parts.some((part) => /^q\d/.test(part));
    if (questions && title.dataset.section !== "all") {
      await htmx.ajax("GET", "?section=all", { target: "#report", swap: "innerHTML" });
      history.replaceState(history.state, "", location.pathname);
    }
    const table = document.getElementById("print-correlation");
    if (table) table.lastElementChild.replaceChildren();
    if (table && correlation.length > 1) {
      const query = new URLSearchParams(correlation.map((id) => ["correlation_question", id]));
      const reply = await fetch(`${table.dataset.url}?print=1&${query}`);
      if (!reply.ok) throw new Error(reply.status);
      table.lastElementChild.innerHTML = (await reply.text()).replace('id="correlation-analysis"', "");
    }
    const hidden = [...root.querySelectorAll("[data-export]")].filter((e) => !parts.includes(e.dataset.export));
    if (!questions) hidden.push(root.querySelector("[data-export-title]"));
    if (!table?.querySelector(".heatmap")) { if (table) hidden.push(table); }
    const details = parts.includes("numbers") ? [...root.querySelectorAll(".numbers:not([open])")] : [];
    hidden.forEach((e) => e.classList.add("is-left-out"));
    details.forEach((d) => { d.open = true; });
    root.classList.toggle("with-numbers", parts.includes("numbers"));
    root.classList.toggle("table-only", !parts.length);
    window.addEventListener("afterprint", () => {
      hidden.forEach((e) => e.classList.remove("is-left-out"));
      details.forEach((d) => { d.open = false; });
      root.classList.remove("with-numbers", "table-only");
      table?.lastElementChild.replaceChildren();
    }, { once: true });
    ready();
    await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 50)));
    window.print();
  }

  // The button next to a comparison prints that table alone.
  document.addEventListener("htmx:afterSwap", () => {
    const button = document.querySelector("[data-export-table]");
    if (button) button.hidden = !document.querySelector("#correlation-analysis .heatmap");
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest("[data-export-table]")) return;
    const chosen = [...document.querySelectorAll("#compare [name=correlation_question]:checked")].map((b) => b.value);
    printParts([], chosen).catch(() => notify(document.body.dataset.failed, "error"));
  });
  // New responses: a comparison on screen is calculated again.
  document.addEventListener("livechange", () => {
    if (document.querySelector("#correlation-analysis .heatmap")) document.getElementById("compare").requestSubmit();
  });

  document.addEventListener("alpine:init", () => {
    Alpine.data("exportReport", () => ({
      chosen: 1, tablePages: 0, oneOnly: false, working: false,
      init() { this.count(); },
      boxes(name) { return [...this.$refs.form.querySelectorAll(`[name=${name}]:checked`)]; },
      count() {
        const table = this.boxes("correlation");
        const columns = table.reduce((sum, box) => sum + Number(box.dataset.columns), 0);
        this.oneOnly = table.length === 1;
        this.tablePages = table.length > 1 ? Math.ceil(Math.ceil(columns / 10) * columns / 24) : 0;
        this.chosen = this.boxes("part").filter((box) => box.value !== "numbers").length + (table.length > 1 ? 1 : 0);
      },
      all(event) {
        const boxes = [...event.target.closest("fieldset").querySelectorAll("input")];
        const on = !boxes.every((box) => box.checked);
        boxes.forEach((box) => { box.checked = on; });
        this.count();
      },
      reset() { this.working = false; },
      async print() {
        this.working = true;
        const parts = this.boxes("part").map((box) => box.value), table = this.boxes("correlation").map((box) => box.value);
        try {
          await printParts(parts, table, () => this.$root.close());
        } catch { notify(document.body.dataset.failed, "error"); } finally { this.working = false; }
      },
    }));

    Alpine.data("timeline", () => ({
      range: period,
      init() { this.$nextTick(() => this.draw()); document.addEventListener("themechange", () => this.draw()); },
      pick(value) { this.range = period = value; this.draw(); },
      draw() { if (!this.$refs.canvas?.isConnected) return; base(); timeline(this.$refs.canvas, this.range); },
    }));
    /** A question shown as bars or as a ring. */
    Alpine.data("choiceChart", () => ({
      view: "bars",
      init() {
        if (views[this.$root.id]) this.pick(views[this.$root.id]); document.addEventListener("themechange", () => { if (this.view === "ring") this.draw(); }); },
      pick(value) { this.view = views[this.$root.id] = value; if (value === "ring") this.$nextTick(() => this.draw()); },
      draw() { if (this.$refs.canvas?.isConnected) { base(); donut(this.$refs.canvas); } },
    }));
  });
})();
