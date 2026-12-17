/*
 * Survey editor.
 *
 * Every question is a .q-card rendered by Django and holding its own form
 * fields. Cards keep the field prefix they were created with; the server sorts
 * out the indexes (see survey/services/builder.py), so moving a card only
 * changes its "position" field.
 */
(() => {
  "use strict";

  const form = document.getElementById("survey-form");
  const list = document.getElementById("question-list");
  const propsPanel = document.getElementById("props-panel");
  const propsSlot = document.getElementById("props-slot");
  const propsEmpty = document.getElementById("props-empty");
  const modal = document.getElementById("type-modal");
  const statusBox = document.getElementById("save-status");
  const undoToast = document.getElementById("undo-toast");
  const text = JSON.parse(document.getElementById("builder-text").textContent);
  const totalForms = form.elements["questions-TOTAL_FORMS"];
  const csrf = form.elements.csrfmiddlewaretoken.value;
  const desktop = window.matchMedia("(min-width: 1024px)");

  let openCard = null; // the card being edited
  let insertAfter; // where the type dialog adds its question
  let toastTimer;

  // ---------------------------------------------------------------- helpers
  const cards = () => [...list.querySelectorAll(".q-card")].filter((c) => !c.hidden);
  const field = (card, name) => form.elements[`${card.dataset.prefix}-${name}`];
  const el = (tag, className, attrs = {}) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const iconButton = (icon, label, act) => {
    const button = el("button", "", { type: "button", title: label, "aria-label": label, "data-opt": act });
    button.append(el("i", `fa-solid ${icon}`));
    return button;
  };

  // ----------------------------------------------------------- option lists
  // The visible inputs have no name; the hidden JSON field is what gets posted.
  function setupOptions(box) {
    const items = box.querySelector(".opt-items");
    const hidden = form.elements[box.dataset.input];
    const inputs = () => [...items.querySelectorAll("input")];

    function sync(changed = true) {
      const values = inputs().map((i) => i.value.trim());
      const filled = values.filter(Boolean);
      hidden.value = JSON.stringify(filled);
      const seen = new Set();
      inputs().forEach((input, i) => {
        const key = values[i].toLowerCase();
        const repeated = key !== "" && seen.has(key);
        seen.add(key);
        input.classList.toggle("is-repeated", repeated);
        input.title = repeated ? text.duplicate : "";
        input.placeholder = `${text.option} ${i + 1}`;
      });
      const many = box.querySelector('[data-tip="many"]');
      const even = box.querySelector('[data-tip="even"]');
      if (many) many.hidden = filled.length <= 8;
      if (even) even.hidden = filled.length === 0 || filled.length % 2 === 1;
      if (changed) markDirty();
    }

    function addRow(value = "", after = null) {
      const row = el("li", "opt-row");
      const handle = el("span", "opt-handle", { "aria-hidden": "true" });
      handle.append(el("i", "fa-solid fa-grip-vertical"));
      const input = el("input", "", { type: "text", "aria-label": text.option });
      input.value = value;
      row.append(handle, el("span", "opt-marker"), input,
        iconButton("fa-arrow-up", text.up, "up"),
        iconButton("fa-arrow-down", text.down, "down"),
        iconButton("fa-xmark", text.remove, "remove"));
      after ? after.after(row) : items.append(row);
      return input;
    }

    function setAll(values) {
      items.replaceChildren();
      values.forEach((value) => addRow(value));
    }

    const move = (row, step) => {
      const other = step < 0 ? row.previousElementSibling : row.nextElementSibling;
      if (!other) return;
      step < 0 ? other.before(row) : other.after(row);
      sync();
    };

    items.addEventListener("input", () => sync());
    items.addEventListener("keydown", (event) => {
      const row = event.target.closest(".opt-row");
      if (!row || event.target.tagName !== "INPUT" || event.isComposing) return;
      if (event.key === "Enter") {
        event.preventDefault();
        addRow("", row).focus();
        sync(false);
      } else if (event.key === "Backspace" && event.target.value === "" && inputs().length > 1) {
        event.preventDefault();
        const next = row.previousElementSibling || row.nextElementSibling;
        row.remove();
        next.querySelector("input").focus();
        sync();
      } else if (event.altKey && (event.key === "ArrowUp" || event.key === "ArrowDown")) {
        event.preventDefault();
        move(row, event.key === "ArrowUp" ? -1 : 1);
        event.target.focus();
      }
    });
    items.addEventListener("paste", (event) => {
      const lines = (event.clipboardData.getData("text") || "")
        .split(/\r?\n/).map((l) => l.trim().replace(/^([-*•]|\d+[.)-])\s+/, "")).filter(Boolean);
      if (lines.length < 2) return;
      event.preventDefault();
      let row = event.target.closest(".opt-row");
      if (event.target.value.trim() === "") event.target.value = lines.shift();
      lines.forEach((line) => { row = addRow(line, row).closest(".opt-row"); });
      row.querySelector("input").focus();
      sync();
    });
    items.addEventListener("click", (event) => {
      const button = event.target.closest("[data-opt]");
      if (!button) return;
      const row = button.closest(".opt-row");
      if (button.dataset.opt === "remove") { row.remove(); sync(); }
      else { move(row, button.dataset.opt === "up" ? -1 : 1); button.focus(); }
    });
    box.querySelector(".opt-add").addEventListener("click", () => { addRow().focus(); sync(false); });
    box.querySelectorAll("[data-preset]").forEach((button) => button.addEventListener("click", () => {
      setAll(JSON.parse(button.dataset.preset));
      sync();
    }));
    Sortable.create(items, { handle: ".opt-handle", animation: 150, ghostClass: "is-ghost", onEnd: () => sync() });

    box.reload = () => {
      let values = [];
      try { values = JSON.parse(hidden.value || "[]"); } catch { /* keep empty */ }
      setAll(Array.isArray(values) && values.length ? values : ["", ""]);
      sync(false);
    };
    box.reload();
  }

  // ------------------------------------------------------------------ cards
  function refreshSummary(card) {
    const label = field(card, "label").value.trim();
    const summary = card.querySelector(".q-summary");
    summary.textContent = label || text.noLabel;
    summary.classList.toggle("is-empty", !label);
    const required = field(card, "required");
    card.querySelector(".q-required").hidden = !(required && required.checked);
    const multiple = field(card, "allow_multiple");
    if (multiple) {
      const props = card.propsNode;
      props.querySelector("[data-only-multiple]").hidden = !multiple.checked;
      card.classList.toggle("is-single", !multiple.checked);
    }
    const preview = card.querySelector(".rating-preview");
    if (preview) {
      const min = parseInt(field(card, "range_min").value, 10);
      const max = parseInt(field(card, "range_max").value, 10);
      const dots = [el("small")];
      dots[0].textContent = field(card, "min_label").value;
      if (max > min && max - min <= 20) {
        for (let i = min; i <= max; i++) { const dot = el("span"); dot.textContent = i; dots.push(dot); }
      }
      const end = el("small"); end.textContent = field(card, "max_label").value;
      preview.replaceChildren(...dots, end);
    }
    const long = field(card, "is_long_answer");
    if (long) card.querySelector(".text-preview").classList.toggle("is-long", long.checked);
  }

  function setupCard(card) {
    card.propsNode = card.querySelector(".q-props");
    card.querySelectorAll(".opt-list").forEach(setupOptions);
    refreshSummary(card);
  }

  function renumber() {
    let number = 0;
    cards().forEach((card, index) => {
      field(card, "position").value = index + 1;
      if (card.dataset.type !== "section_header") card.querySelector(".q-number").textContent = ++number;
    });
  }

  function closeCard() {
    if (!openCard) return;
    openCard.querySelector(".q-body").append(openCard.propsNode);
    openCard.querySelector(".q-body").hidden = true;
    openCard.querySelector(".q-toggle").setAttribute("aria-expanded", "false");
    openCard.classList.remove("is-open");
    openCard = null;
    propsEmpty.hidden = false;
    closeSheet();
  }

  function open(card, focus = true) {
    if (openCard === card) return;
    closeCard();
    openCard = card;
    card.classList.add("is-open");
    card.querySelector(".q-body").hidden = false;
    card.querySelector(".q-toggle").setAttribute("aria-expanded", "true");
    propsSlot.append(card.propsNode);
    propsEmpty.hidden = true;
    if (focus) field(card, "label").focus({ preventScroll: true });
    card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  const openSheet = () => document.body.classList.add("props-open");
  const closeSheet = () => document.body.classList.remove("props-open");

  async function fetchCard(type) {
    const index = parseInt(totalForms.value, 10) || 0;
    totalForms.value = index + 1; // reserved now: quick clicks must not share an index
    const body = new URLSearchParams({ question_type: type, index });
    const response = await fetch(form.dataset.addUrl, { method: "POST", headers: { "X-CSRFToken": csrf }, body });
    if (!response.ok || response.redirected) throw new Error(response.status);
    const holder = el("template");
    holder.innerHTML = (await response.text()).trim();
    return holder.content.firstElementChild;
  }

  /** Add a question; `place(card)` puts it in the list. */
  async function addQuestion(type, place, prepare) {
    try {
      const card = await fetchCard(type);
      place(card);
      setupCard(card);
      if (prepare) prepare(card);
      renumber();
      open(card);
      markDirty();
    } catch {
      alert(text.addFailed);
      return false;
    }
    return true;
  }

  const placeAfter = (target) => (card) => (target && target.isConnected ? target.after(card) : list.append(card));

  function duplicate(source) {
    addQuestion(source.dataset.type, placeAfter(source), (card) => {
      const skip = ["id", "position", "DELETE", "question_type", "polymorphic_ctype", "client_key"];
      const from = `${source.dataset.prefix}-`;
      for (const input of [...form.elements]) {
        if (!input.name || !input.name.startsWith(from)) continue;
        const name = input.name.slice(from.length);
        const target = field(card, name);
        if (skip.includes(name) || !target) continue;
        if (input.type === "checkbox") target.checked = input.checked;
        else target.value = input.value;
      }
      const label = field(card, "label");
      if (label.value && card.dataset.type !== "section_header") label.value += ` (${text.copy})`;
      card.querySelectorAll(".opt-list").forEach((box) => box.reload());
      refreshSummary(card);
    });
  }

  function remove(card) {
    if (card.hasAttribute("data-has-answers") && !confirm(text.hasAnswers)) return;
    if (openCard === card) closeCard();
    const flag = field(card, "DELETE");
    card.hidden = true;
    if (flag.type === "checkbox") flag.checked = true;
    flag.value = "on";
    renumber();
    markDirty();
    undoToast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { undoToast.hidden = true; }, 7000);
    undoToast.querySelector("button").onclick = () => {
      card.hidden = false;
      if (flag.type === "checkbox") flag.checked = false;
      else flag.value = "";
      undoToast.hidden = true;
      renumber();
      markDirty();
    };
  }

  function move(card, step) {
    const visible = cards();
    const other = visible[visible.indexOf(card) + step];
    if (!other) return;
    step < 0 ? other.before(card) : other.after(card);
    renumber();
    markDirty();
    card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  list.addEventListener("click", (event) => {
    const card = event.target.closest(".q-card");
    if (!card) return;
    if (event.target.closest("[data-open-props]")) return openSheet();
    const action = event.target.closest("[data-act]");
    if (action) {
      const act = action.dataset.act;
      if (act === "up" || act === "down") { move(card, act === "up" ? -1 : 1); action.focus(); }
      else if (act === "duplicate") duplicate(card);
      else if (act === "delete") remove(card);
      else if (act === "insert") { insertAfter = card; modal.showModal(); }
      return;
    }
    if (event.target.closest(".q-toggle")) openCard === card ? closeCard() : open(card);
  });

  document.getElementById("add-question").addEventListener("click", () => {
    insertAfter = cards().at(-1);
    modal.showModal();
  });
  modal.addEventListener("click", (event) => {
    const button = event.target.closest("[data-add-type]");
    if (!button) return;
    modal.close();
    addQuestion(button.dataset.addType, placeAfter(insertAfter));
  });
  document.getElementById("question-library").addEventListener("click", (event) => {
    const button = event.target.closest("[data-add-type]");
    if (button) addQuestion(button.dataset.addType, placeAfter(openCard || cards().at(-1)));
  });
  document.querySelectorAll("[data-close-props]").forEach((b) => b.addEventListener("click", closeSheet));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSheet();
    if ((event.ctrlKey || event.metaKey) && event.code === "KeyS") {
      event.preventDefault();
      form.requestSubmit(document.querySelector('button[form="survey-form"][value="save"]'));
    }
  });

  // ------------------------------------------------------------ drag & drop
  Sortable.create(list, {
    group: { name: "questions", pull: false, put: ["library"] },
    draggable: ".q-card, .library-item",
    handle: ".q-handle",
    animation: 180,
    ghostClass: "is-ghost",
    scrollSensitivity: 90,
    onStart: closeCard,
    onUpdate: () => { renumber(); markDirty(); },
    onAdd: async (event) => {
      const placeholder = event.item;
      placeholder.classList.add("is-loading");
      const ok = await addQuestion(placeholder.dataset.addType, (card) => placeholder.replaceWith(card));
      if (!ok) placeholder.remove();
    },
  });
  Sortable.create(document.getElementById("question-library"), {
    group: { name: "library", pull: "clone", put: false },
    sort: false,
    animation: 150,
  });

  // ------------------------------------------------------- settings and tabs
  const tabs = [...document.querySelectorAll("[data-tab]")];
  function showTab(name) {
    if (!tabs.some((t) => t.dataset.tab === name)) name = "questions";
    tabs.forEach((t) => t.setAttribute("aria-selected", t.dataset.tab === name));
    document.querySelectorAll("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== name; });
    closeSheet();
  }
  tabs.forEach((tab) => tab.addEventListener("click", () => {
    showTab(tab.dataset.tab);
    history.replaceState(null, "", tab.dataset.tab === "questions" ? location.pathname + location.search : `#${tab.dataset.tab}`);
  }));
  window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));

  const colorField = form.elements.brand_color;
  const customColor = document.querySelector(".swatch-custom");
  function paintColors() {
    document.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("is-active", s.dataset.color === colorField.value));
  }
  document.getElementById("brand-colors").addEventListener("click", (event) => {
    const button = event.target.closest("[data-color]");
    if (!button) return;
    colorField.value = button.dataset.color;
    if (button.dataset.color) customColor.value = button.dataset.color;
    paintColors();
    markDirty();
  });
  customColor.addEventListener("input", () => { colorField.value = customColor.value; paintColors(); });

  const logoInput = form.elements.logo_file;
  const logoPreview = document.getElementById("logo-preview");
  const removeLogo = document.getElementById("remove-logo");
  function showLogo(src) {
    logoPreview.hidden = removeLogo.hidden = !src;
    if (src) logoPreview.src = src; else logoPreview.removeAttribute("src");
  }
  logoInput.addEventListener("change", () => {
    if (!logoInput.files[0]) return;
    form.elements.remove_logo.value = "";
    showLogo(URL.createObjectURL(logoInput.files[0]));
  });
  removeLogo.addEventListener("click", () => {
    logoInput.value = "";
    form.elements.remove_logo.value = "on";
    showLogo("");
    markDirty();
  });

  const description = form.elements.description;
  const fit = () => { description.style.height = "auto"; description.style.height = `${description.scrollHeight}px`; };
  const showTitle = () => {
    document.getElementById("bar-title").textContent = form.elements.title.value.trim() || text.untitled;
  };

  // ------------------------------------------------------------------ saving
  // Drafts are saved in the background. Published surveys never are: the page
  // gives no autosave address for them, and the server would refuse anyway.
  let version = 0; // increases with every change
  let savedVersion = 0;
  let allSaved = true; // false while a question is unfinished
  let timer = null;
  let running = null;
  let submitting = false;

  function setStatus(state, detail) {
    statusBox.dataset.state = state;
    statusBox.lastElementChild.textContent = text[state] || "";
    statusBox.title = detail || "";
  }

  function markDirty() {
    version++;
    setStatus("dirty");
    schedule(1500);
  }
  function schedule(delay) {
    clearTimeout(timer);
    if (form.dataset.autosave) timer = setTimeout(autosave, delay);
  }

  function autosave() {
    clearTimeout(timer);
    if (running) { schedule(600); return running; }
    if (!form.dataset.autosave || (version === savedVersion && allSaved) || submitting) return Promise.resolve();
    running = send().finally(() => { running = null; });
    return running;
  }

  async function send() {
    const sentVersion = version;
    const sentLogo = logoInput.files[0];
    setStatus("saving");
    let reply;
    try {
      const response = await fetch(form.dataset.autosave, {
        method: "POST", body: new FormData(form), headers: { "X-CSRFToken": csrf },
      });
      if (!response.ok || response.redirected) throw new Error(response.status);
      reply = await response.json();
    } catch {
      setStatus("error");
      schedule(8000);
      return;
    }

    // From now on this page edits the saved survey.
    form.dataset.autosave = reply.autosave_url;
    form.action = reply.edit_url;
    if (location.pathname !== reply.edit_url) history.replaceState(null, "", reply.edit_url + location.hash);
    if (reply.logo && logoInput.files[0] === sentLogo) { logoInput.value = ""; showLogo(reply.logo); }

    list.querySelectorAll(".q-card").forEach((card) => {
      const index = card.dataset.prefix.split("-")[1];
      if (reply.ids[index]) field(card, "id").value = reply.ids[index];
      const errors = reply.question_errors[index] || [];
      card.classList.toggle("is-unfinished", errors.length > 0);
      card.querySelector(".q-warning").title = errors.join("\n");
      // Errors are spelled out only for cards the user has left.
      card.classList.remove("has-errors");
      const items = card === openCard ? [] : errors.map((e) => { const li = el("li"); li.textContent = e; return li; });
      card.querySelector(".q-errors").replaceChildren(...items);
    });
    document.querySelectorAll("[data-survey-error]").forEach((p) => {
      p.textContent = (reply.survey_errors[p.dataset.surveyError] || [""])[0];
    });

    savedVersion = sentVersion;
    allSaved = reply.status === "saved";
    if (version !== sentVersion) { setStatus("dirty"); schedule(1500); }
    else setStatus(allSaved ? "saved" : "incomplete");
  }

  form.addEventListener("input", (event) => {
    if (event.target.closest(".opt-items")) return; // handled by the list itself
    if (event.target === form.elements.title) showTitle();
    if (event.target === description) fit();
    if (openCard) refreshSummary(openCard);
    markDirty();
  });
  form.addEventListener("keydown", (event) => {
    // Enter in a one-line field must not submit the survey.
    if (event.key === "Enter" && event.target.tagName === "INPUT") event.preventDefault();
  });

  form.addEventListener("submit", async (event) => {
    clearTimeout(timer);
    if (running) { // let the autosave finish, then submit with the ids it returned
      event.preventDefault();
      const button = event.submitter;
      await running;
      clearTimeout(timer);
      form.requestSubmit(button);
      return;
    }
    if (submitting) { event.preventDefault(); return; }
    submitting = true;
  });
  window.addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });
  window.addEventListener("beforeunload", (event) => {
    if (submitting || (version === savedVersion && allSaved)) return;
    event.preventDefault();
    event.returnValue = text.leave;
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && version !== savedVersion) autosave();
  });

  // ------------------------------------------------------------------- start
  cards().forEach(setupCard);
  renumber();
  paintColors();
  fit();
  showTab(location.hash.slice(1));
  const broken = list.querySelector(".has-errors");
  const settingsError = [...document.querySelectorAll('[data-panel="settings"] [data-survey-error]')].some((p) => p.textContent);
  if (broken) open(broken);
  else if (settingsError) showTab("settings");
  else if (desktop.matches && cards().length) open(cards()[0], false);
  // A page sent back with errors holds changes that are not stored.
  if (broken || document.querySelector("[data-survey-error]:not(:empty)")) { version = 1; allSaved = false; setStatus("dirty"); }
  else if (form.dataset.state === "draft" && form.dataset.autosave && cards().length) setStatus("saved");
})();
