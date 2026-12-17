/* Shared by every page. */
function toggleTheme() {
  const root = document.documentElement;
  const theme = root.dataset.theme === "koko-dark" ? "koko" : "koko-dark";
  root.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch { /* private mode */ }
  document.dispatchEvent(new CustomEvent("themechange"));
}

document.addEventListener("alpine:init", () => {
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
