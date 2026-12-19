/* Shared by every page. */
function toggleTheme() {
  const root = document.documentElement;
  const theme = root.dataset.theme === "koko-dark" ? "koko" : "koko-dark";
  root.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch { /* private mode */ }
  document.dispatchEvent(new CustomEvent("themechange"));
}

/*
 * Notifications: one fixed corner, never in the flow of the page.
 * notify("text", "success" | "error" | "warning" | "info", { label, run })
 */
function notify(text, type = "info", action = null) {
  const box = document.getElementById("notices");
  const icons = { success: "fa-circle-check", error: "fa-circle-exclamation", warning: "fa-triangle-exclamation" };
  const notice = document.createElement("div");
  notice.className = "notice";
  notice.dataset.type = type;
  const icon = document.createElement("i");
  icon.className = `fa-solid ${icons[type] || "fa-circle-info"}`;
  const body = document.createElement("p");
  body.textContent = text;
  notice.append(icon, body);

  let timer;
  const close = () => {
    clearTimeout(timer);
    notice.classList.add("is-leaving");
    setTimeout(() => notice.remove(), 200);
  };
  const button = (className, label, content, run) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = className;
    b.setAttribute("aria-label", label);
    b.append(content);
    b.addEventListener("click", () => { if (run) run(); close(); });
    notice.append(b);
  };
  if (action) button("notice-action", action.label, action.label, action.run);
  const cross = document.createElement("i");
  cross.className = "fa-solid fa-xmark";
  button("", box.dataset.close, cross);

  // Errors stay longer; reading (hover) pauses the countdown.
  const wait = () => { timer = setTimeout(close, type === "error" || type === "warning" ? 10000 : action ? 7000 : 4000); };
  notice.addEventListener("mouseenter", () => clearTimeout(timer));
  notice.addEventListener("mouseleave", wait);
  // The same message twice replaces the first; three at most.
  for (const other of [...box.children]) if (other.querySelector("p").textContent === text) other.remove();
  while (box.children.length >= 3) box.firstElementChild.remove();
  box.append(notice);
  if (box.showPopover) { // above open dialogs too
    if (box.matches(":popover-open")) box.hidePopover();
    box.showPopover();
  }
  wait();
  return close;
}

document.addEventListener("DOMContentLoaded", () => {
  (window.pageMessages || []).forEach((m) => notify(m.text, m.type));
  document.body.addEventListener("notify", (event) => event.detail.messages.forEach((m) => notify(m.text, m.type)));

  drawQrCodes();

  if (!window.htmx) return;
  // Dialogs sent by the server: open them properly (focus, Escape key).
  document.body.addEventListener("htmx:afterSwap", () => {
    const dialog = document.querySelector("#modal-container dialog[open]");
    if (!dialog || dialog.matches(":modal")) return;
    dialog.removeAttribute("open");
    dialog.showModal();
    drawQrCodes(dialog);
    dialog.addEventListener("close", () => dialog.remove());
  });
  // A survey was published, ended or deleted: the dialog goes, a deleted survey fades out.
  document.body.addEventListener("surveyChanged", ({ detail }) => {
    document.querySelector("#modal-container dialog")?.close();
    if (detail.deleted) document.querySelectorAll(`[data-survey="${detail.deleted}"]`).forEach((e) => e.classList.add("is-removed"));
  });
  // The side panel opens with its first content and stays open from one response to the next.
  document.body.addEventListener("htmx:afterSwap", ({ detail }) => {
    if (detail.target.id !== "side-panel-body") return;
    const panel = document.getElementById("side-panel");
    if (!panel.open) panel.showModal();
    panel.querySelector(".panel-body").focus();
  });
  const failed = () => notify(document.body.dataset.failed, "error");
  document.body.addEventListener("htmx:responseError", failed);
  document.body.addEventListener("htmx:sendError", failed);
});

function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  const area = document.createElement("textarea"); // plain http
  area.value = text;
  area.style.position = "fixed";
  (document.querySelector("dialog[open]") || document.body).append(area);
  area.select();
  document.execCommand("copy");
  area.remove();
  return Promise.resolve();
}

/* ---------------------------------------------------------------- Preview */
/** Show a survey over the current page. The back button and Escape close it. */
function openPreview(url) {
  const box = document.getElementById("preview-window");
  const frame = document.createElement("iframe");
  frame.title = box.getAttribute("aria-label");
  const target = new URL(url, location.href);
  target.searchParams.set("embedded", "1");
  frame.src = target;
  box.querySelector(".stage").replaceChildren(frame);
  box.showModal();
  history.pushState({ preview: true }, "");
}
function previewBox() { return document.getElementById("preview-window"); }
// The entry added by openPreview is removed quietly: without this, htmx would
// take "back" for a page change and draw the whole page again.
let leavingPreview = false;
window.addEventListener("popstate", (event) => {
  const box = previewBox();
  if (!leavingPreview && !box?.open) return;
  event.stopImmediatePropagation();
  leavingPreview = false;
  if (box?.open) box.close();
}, true);
document.addEventListener("close", (event) => {
  if (event.target.id !== "preview-window") return;
  event.target.querySelector(".stage").replaceChildren();
  if (history.state?.preview) { leavingPreview = true; history.back(); }
}, true);
document.addEventListener("click", (event) => {
  if (event.target.closest("[data-preview-close]")) previewBox().close();
  const size = event.target.closest("[data-preview-size]");
  if (size) {
    previewBox().classList.toggle("is-phone", size.dataset.previewSize === "phone");
    previewBox().querySelectorAll("[data-preview-size]").forEach((b) => b.setAttribute("aria-pressed", b === size));
  }
  const link = event.target.closest("a[data-preview]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  openPreview(link.href);
});

/* ------------------------------------------------------ Link and QR code */
function makeQr(url) {
  const code = qrcode(0, "M");
  code.addData(url);
  code.make();
  return code;
}
function drawQrCodes(root = document) {
  root.querySelectorAll("[data-qr]:empty").forEach((box) => {
    box.innerHTML = makeQr(box.dataset.qr).createSvgTag({ scalable: true, margin: 0 });
  });
}
document.addEventListener("click", (event) => {
  const copy = event.target.closest("[data-copy]");
  if (copy) copyText(copy.dataset.copy).then(() => notify(copy.dataset.copied, "success"));
  const download = event.target.closest("[data-qr-download]");
  if (!download) return;
  const code = makeQr(download.parentElement.querySelector("[data-qr]").dataset.qr);
  const cell = 16, margin = 4, size = (code.getModuleCount() + margin * 2) * cell;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, size, size);
  context.translate(margin * cell, margin * cell);
  code.renderTo2dContext(context, cell);
  const link = document.createElement("a");
  link.download = `${download.dataset.qrDownload}.png`;
  link.href = canvas.toDataURL("image/png");
  link.click();
});

/* ------------------------------------------------- One response, at the side */
document.addEventListener("click", (event) => {
  const panel = document.getElementById("side-panel");
  if (panel?.open && (event.target === panel || event.target.closest("[data-close-panel]"))) panel.close();
});
document.addEventListener("keydown", (event) => {
  const panel = document.getElementById("side-panel");
  if (!panel?.open) return;
  const rtl = document.documentElement.dir === "rtl";
  const step = event.key === (rtl ? "ArrowLeft" : "ArrowRight") ? "older" : event.key === (rtl ? "ArrowRight" : "ArrowLeft") ? "newer" : "";
  if (step) panel.querySelector(`[data-step="${step}"]`)?.click();
});

/* ------------------------------------------------ Small label over a chart */
(() => {
  let tip;
  const hide = () => { tip?.remove(); tip = null; };
  const show = (event) => {
    const mark = event.target.closest?.("[data-tip]");
    if (!mark) return hide();
    if (!tip) { tip = document.createElement("div"); tip.className = "tip"; document.body.append(tip); }
    tip.textContent = mark.dataset.tip;
    const box = mark.getBoundingClientRect();
    const left = box.left + box.width / 2 - tip.offsetWidth / 2;
    tip.style.left = `${Math.max(8, Math.min(left, document.documentElement.clientWidth - tip.offsetWidth - 8))}px`;
    tip.style.top = `${box.top - tip.offsetHeight - 8 < 4 ? box.bottom + 8 : box.top - tip.offsetHeight - 8}px`;
  };
  document.addEventListener("pointerover", show);
  document.addEventListener("focusin", show);
  document.addEventListener("scroll", hide, { passive: true, capture: true });
})();

/* ---------------------------------------------------------- Live responses */
/*
 * A page with a [data-live] part asks the server every few seconds whether responses have
 * arrived. If so the part is drawn again in place, keeping what the user was doing.
 */
(() => {
  const EVERY = 4000, IDLE = 30000, IDLE_AFTER = 10 * 60 * 1000;
  let timer, checking = false, lastTouch = Date.now();
  const part = () => document.querySelector("[data-live]");

  /** Never take the page from under the user's hands. */
  function busy(root) {
    const active = document.activeElement;
    const editing = root.contains(active) && active.matches("input, select, textarea") && !active.closest("[data-keep]");
    const selecting = !getSelection().isCollapsed && root.contains(getSelection().anchorNode);
    return editing || selecting || root.querySelector("dialog[open], .htmx-request") || document.querySelector("#modal-container dialog[open]")
      || [...root.querySelectorAll(".row-menu")].some((menu) => menu.offsetParent !== null || menu.getClientRects().length);
  }

  async function redraw(old) {
    const address = location.href;
    const reply = await fetch(address, { headers: { "X-Live": "1" } });
    if (!reply.ok || reply.redirected) return;
    const page = new DOMParser().parseFromString(await reply.text(), "text/html");
    const fresh = page.getElementById(old.id);
    // Something else may have changed the page during the download.
    if (!fresh || !old.isConnected || address !== location.href || busy(old)) return;
    const next = document.importNode(fresh, true);

    const latest = Number(old.dataset.version.split("-")[1]);
    next.querySelectorAll("[data-response]").forEach((row) => row.classList.toggle("is-new", Number(row.dataset.response) > latest));
    const inputs = next.querySelectorAll("input[name=custom_headers]");
    old.querySelectorAll("input[name=custom_headers]").forEach((input, i) => { if (inputs[i] && input.value !== input.defaultValue) inputs[i].value = input.value; });
    const scrolls = [...old.querySelectorAll(".sheet, .scroll-row")].map((e) => [e.scrollLeft, e.scrollTop]);
    const active = document.activeElement, opened = [...old.querySelectorAll("details")].map((d) => d.open);
    const place = [scrollX, scrollY];

    old.querySelectorAll("[data-keep]").forEach((kept) => {
      const twin = kept.id && next.querySelector(`#${kept.id}`);
      if (twin) twin.replaceWith(kept);
    });
    old.replaceWith(next);
    htmx.process(next);
    next.querySelectorAll("details").forEach((d, i) => { d.open = Boolean(opened[i]); });
    next.querySelectorAll(".sheet, .scroll-row").forEach((e, i) => { if (scrolls[i]) [e.scrollLeft, e.scrollTop] = scrolls[i]; });
    if (active !== document.activeElement && next.contains(active)) active.focus({ preventScroll: true });
    window.scrollTo(...place);
    document.dispatchEvent(new CustomEvent("livechange"));
  }

  async function check() {
    clearTimeout(timer);
    const root = part();
    if (!root) return;
    if (!checking && !document.hidden) {
      checking = true;
      try {
        const reply = await fetch(root.dataset.live);
        if (reply.status === 401) return; // logged out
        if (reply.ok && (await reply.json()).version !== root.dataset.version && !busy(root)) await redraw(root);
      } catch { /* offline: the next round tries again */ } finally { checking = false; }
    }
    clearTimeout(timer);
    if (!document.hidden) timer = setTimeout(check, Date.now() - lastTouch > IDLE_AFTER ? IDLE : EVERY);
  }

  for (const type of ["pointermove", "keydown", "scroll"]) document.addEventListener(type, () => { lastTouch = Date.now(); }, { passive: true, capture: true });
  // Coming back from the window where the survey was answered: look at once.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  window.addEventListener("focus", check);
  window.addEventListener("pageshow", check);
})();

document.addEventListener("alpine:init", () => {
  /** A menu placed next to its button, above everything: opening it never stretches the table. */
  Alpine.data("rowMenu", () => ({
    open: false,
    toggle() {
      this.open = !this.open;
      if (!this.open) return;
      this.$refs.menu.style.visibility = "hidden"; // until it is in place
      this.$nextTick(() => {
        const button = this.$refs.button.getBoundingClientRect();
        const menu = this.$refs.menu;
        const rtl = document.documentElement.dir === "rtl";
        const width = menu.offsetWidth, height = menu.offsetHeight;
        const left = rtl ? button.left : button.right - width;
        const below = button.bottom + 6 + height <= innerHeight;
        menu.style.left = `${Math.max(8, Math.min(left, document.documentElement.clientWidth - width - 8))}px`;
        menu.style.top = `${below ? button.bottom + 6 : Math.max(8, button.top - height - 6)}px`;
        menu.style.visibility = "";
      });
    },
  }));

  /** The data grid keeps its display from one page of rows to the next. */
  const gridState = { full: false, compact: false };
  Alpine.data("dataGrid", () => ({
    ...gridState,
    toggle(name) { this[name] = gridState[name] = !this[name]; },
  }));

  /** Dashboard chart: a day can be picked, and a survey card shows its share of the bars. */
  Alpine.data("activity", (days) => ({
    days,
    day: null,
    share: null,
    get top() { return Math.max(1, ...this.days.map((d) => d.n)); },
    get caption() {
      if (this.day !== null) return { n: this.days[this.day].n, label: this.days[this.day].label };
      const list = this.share ? this.share.values : this.days.map((d) => d.n);
      return { n: list.reduce((a, b) => a + b, 0), label: this.share ? this.share.title : "" };
    },
    height(n) { return `${(n * 100) / this.top}%`; },
  }));

  // Respondent screens: one page at a time, checked before moving on.
  Alpine.data("surveyFlow", (total, started, oneByOne) => ({
    started,
    page: 0,
    total,
    showError: false,

    get screen() {
      return this.$root.querySelectorAll("[data-screen]")[this.page];
    },

    /** The first question of this screen that still needs an answer, or undefined. */
    firstIncomplete() {
      return [...this.screen.querySelectorAll("[data-question]")].find((box) => {
        const required = box.hasAttribute("data-required");
        if (box.dataset.question === "multi_choice" && box.dataset.multiple) {
          const count = box.querySelectorAll("input:checked").length;
          return count === 0 ? required : count < Number(box.dataset.min);
        }
        if (box.dataset.question === "rank") {
          const left = Number(box.dataset.left), ranked = Number(box.dataset.ranked);
          return ranked === 0 ? required : left > 0;
        }
        if (box.dataset.question === "matrix") {
          return required && [...box.querySelectorAll("[data-matrix-row]")].some((row) => !row.querySelector("input:checked"));
        }
        const input = box.querySelector("input, textarea");
        if (input.type === "radio") return required && !box.querySelector("input:checked");
        const value = input.value.trim();
        return value === "" ? required : value.length < Number(input.dataset.min || 0);
      });
    },

    check() {
      this.$root.querySelectorAll(".is-missing").forEach((q) => q.classList.remove("is-missing"));
      const missing = this.firstIncomplete();
      this.showError = Boolean(missing);
      if (missing) {
        missing.classList.add("is-missing");
        missing.scrollIntoView({ block: "center", behavior: "smooth" });
        missing.querySelector("input:not([type=hidden]), textarea, button")?.focus({ preventScroll: true });
      }
      return !missing;
    },

    go(step) {
      if (step > 0 && !this.check()) return;
      const next = this.page + step;
      if (next < 0 || next >= this.total) return;
      this.showError = false;
      this.page = next;
      window.scrollTo({ top: 0 });
      if (oneByOne) this.$nextTick(() => this.screen.querySelector("input[type=text], textarea")?.focus());
    },

    clearError(event) {
      const box = event.target.closest(".is-missing");
      if (!box) return;
      box.classList.remove("is-missing");
      this.showError = false;
    },

    /** The survey is sent once, even on a double click. */
    sending: false,
    submit(event) {
      if (this.sending || !this.check()) return event.preventDefault();
      this.sending = true;
    },

    /** One-question mode: 1-9 choose, Enter goes on. */
    key(event) {
      if (!oneByOne || !this.started || event.ctrlKey || event.metaKey || event.altKey) return;
      const typing = event.target.matches("textarea, input[type=text]");
      if (event.key === "Enter") {
        if (event.target.matches("textarea, button, a")) return;
        event.preventDefault();
        if (this.page < this.total - 1) this.go(1);
        else this.$root.querySelector("form").requestSubmit();
      } else if (!typing && /^[1-9]$/.test(event.key)) {
        this.screen.querySelectorAll("[data-choice]")[Number(event.key) - 1]?.click();
      }
    },
  }));

  Alpine.data("rankingQuestion", (options) => ({
    available: options,
    ranked: [],
    changed() { this.$dispatch("change"); },
    select(index) { this.ranked.push(...this.available.splice(index, 1)); this.changed(); },
    unselect(index) { this.available.push(...this.ranked.splice(index, 1)); this.changed(); },
    move(index, step) {
      const target = index + step;
      if (target < 0 || target >= this.ranked.length) return;
      this.ranked.splice(target, 0, ...this.ranked.splice(index, 1));
      this.changed();
    },
  }));
});
