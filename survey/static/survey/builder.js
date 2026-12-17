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
  const previewButton = document.getElementById("preview-button");
  const statusBox = document.getElementById("save-status");
  const text = JSON.parse(document.getElementById("builder-text").textContent);
  const totalForms = form.elements["questions-TOTAL_FORMS"];
  const csrf = form.elements.csrfmiddlewaretoken.value;
  const desktop = window.matchMedia("(min-width: 1024px)");

  let openCard = null; // the card being edited
  let insertAfter; // where the type dialog adds its question
  let closeUndo = () => {};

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
        input.placeholder = `${text.option} ${i + 1}`;
      });
      const many = box.querySelector('[data-tip="many"]');
      const even = box.querySelector('[data-tip="even"]');
      if (many) many.hidden = filled.length <= 8;
      if (even) even.hidden = filled.length === 0 || filled.length % 2 === 1;
      if (changed) { recheck(box.closest(".q-card")); markDirty(); }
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

  // ------------------------------------------------------------- validation
  // The same rules as survey/forms.py, checked while typing. A question is never
  // blamed while it is being written for the first time: its problems show once it
  // has been left, or after "save"; from then on they follow every keystroke.
  const listOf = (card, name) => {
    try { return JSON.parse(field(card, name).value || "[]"); } catch { return []; }
  };
  const number = (card, name) => {
    const value = field(card, name).value.trim();
    return value === "" ? null : Number(value);
  };

  function problemsOf(card, strict = false) {
    const found = []; // [message, name of the faulty field]
    const isSection = card.dataset.type === "section_header";
    const label = field(card, "label").value.trim();
    if (!label) found.push([isSection ? text.needTitle : text.needLabel, "label"]);

    const checkList = (name, message) => {
      const items = listOf(card, name);
      if (items.length < 2) found.push([message]);
      const seen = new Set();
      const repeated = items.find((item) => {
        const key = item.toLocaleLowerCase();
        return seen.has(key) || !seen.add(key);
      });
      if (repeated) found.push([text.repeated.replace("{x}", repeated)]);
      return items;
    };
    if (field(card, "options")) {
      const options = checkList("options", text.needOptions);
      const multiple = field(card, "allow_multiple");
      if (multiple && multiple.checked && options.length > 1) {
        const name = "the_minimum_number_of_options_to_be_selected";
        const least = number(card, name);
        if (!(Number.isInteger(least) && least >= 1 && least <= options.length)) {
          found.push([text.badMinimum.replace("{x}", options.length), name]);
        }
      }
    }
    if (field(card, "rows")) {
      checkList("rows", text.needRows);
      checkList("columns", text.needColumns);
    }
    if (field(card, "range_min")) {
      const min = number(card, "range_min"), max = number(card, "range_max");
      if (!(Number.isInteger(min) && Number.isInteger(max) && min >= 0 && max > min && max - min <= 20)) {
        found.push([text.badRange, "range_max"]);
      }
    }
    if (field(card, "min_length")) {
      const min = number(card, "min_length"), max = number(card, "max_length");
      const bad = (n) => n !== null && !(Number.isInteger(n) && n >= 0);
      if (bad(min) || bad(max) || max === 0 || (min !== null && max !== null && min > max)) {
        found.push([text.badLength, "max_length"]);
      }
    }

    // What only matters to respondents is checked when they can see it.
    if (strict || form.dataset.state === "published") {
      const all = cards();
      if (isSection) {
        const next = all[all.indexOf(card) + 1];
        if (!next || next.dataset.type === "section_header") found.push([text.emptySection]);
      } else if (label) {
        const same = all.find((other) => other !== card && other.dataset.type !== "section_header"
          && field(other, "label").value.trim().toLocaleLowerCase() === label.toLocaleLowerCase());
        if (same) found.push([text.sameQuestion.replace("{x}", numberOf(same)), "label"]);
      }
    }
    return found;
  }

  const numberOf = (card) => card.querySelector(".q-number").textContent;

  function showProblems(card, found) {
    card.classList.toggle("has-errors", found.length > 0);
    card.querySelector(".q-errors").replaceChildren(...found.map(([message]) => {
      const item = el("li");
      item.textContent = message;
      return item;
    }));
    const faulty = found.map(([, name]) => name);
    for (const name of ["label", "the_minimum_number_of_options_to_be_selected", "range_max", "max_length"]) {
      field(card, name)?.classList.toggle("is-invalid", faulty.includes(name));
    }
  }

  /** Refresh the alerts of the cards that may already be blamed. */
  function recheck(card, strict = false) {
    if (strict) card.dataset.strict = "1";
    if (card.dataset.checked) showProblems(card, problemsOf(card, Boolean(card.dataset.strict)));
  }
  function recheckAll() { cards().forEach((card) => recheck(card)); }

  /** Check everything, as "save" does. Returns the faulty cards. */
  function checkAll(strict) {
    return cards().filter((card) => {
      card.dataset.checked = "1";
      if (!strict) delete card.dataset.strict;
      recheck(card, strict);
      return card.classList.contains("has-errors");
    });
  }

  /** "Questions 2, 5 need your attention." */
  function blame(faulty) {
    const numbers = faulty.map(numberOf).filter(Boolean);
    const message = !numbers.length ? text.fixSection : numbers.length === 1 ? text.fixOne : text.fixMany;
    notify(message.replace("{x}", numbers.join(text.and)), "error");
    showTab("questions");
    open(faulty[0]);
    faulty[0].scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function renumber() {
    let number = 0;
    cards().forEach((card, index) => {
      field(card, "position").value = index + 1;
      if (card.dataset.type !== "section_header") card.querySelector(".q-number").textContent = ++number;
    });
    recheckAll(); // "same text as question 3" follows the numbers
  }

  const isExpanded = (card) => !card.querySelector(".q-body").hidden;
  function expand(card, on) {
    card.querySelector(".q-body").hidden = !on;
    card.querySelector(".q-toggle").setAttribute("aria-expanded", on);
  }

  /** Stop editing the current card: its properties go back inside it. */
  function release() {
    if (!openCard) return;
    openCard.dataset.checked = "1"; // left: its problems may be shown now
    recheck(openCard);
    openCard.querySelector(".q-body").append(openCard.propsNode);
    openCard.classList.remove("is-open");
    openCard = null;
    propsEmpty.hidden = false;
    closeSheet();
  }

  function closeCard() {
    const card = openCard;
    release();
    if (card) expand(card, false);
  }

  /**
   * Fold the cards that are no longer edited, without moving what is on screen.
   * A card above the anchor shortens the page: the scroll position makes up for
   * it. Too close to the top for that, the card stays unfolded for now.
   */
  function foldOthers(anchor) {
    for (const card of cards()) {
      if (card === openCard || !isExpanded(card)) continue;
      const above = card.compareDocumentPosition(anchor) & Node.DOCUMENT_POSITION_FOLLOWING;
      const height = card.querySelector(".q-body").offsetHeight;
      if (above && window.scrollY < height) continue;
      const room = document.documentElement.scrollHeight - window.innerHeight - window.scrollY;
      if (!above && room < height) continue; // the page would end too soon and slide down
      const before = anchor.getBoundingClientRect().top;
      expand(card, false);
      const moved = anchor.getBoundingClientRect().top - before;
      if (moved) window.scrollBy({ top: moved, behavior: "instant" });
    }
  }

  function open(card, focus = true) {
    if (openCard === card) return;
    release();
    openCard = card;
    card.classList.add("is-open");
    expand(card, true);
    propsSlot.append(card.propsNode);
    propsEmpty.hidden = true;
    foldOthers(card);
    if (focus) field(card, "label").focus({ preventScroll: true });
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
      card.scrollIntoView({ block: "nearest", behavior: "smooth" });
      markDirty();
    } catch {
      notify(text.addFailed, "error");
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
    if (card.hasAttribute("data-has-answers")) {
      const dialog = document.getElementById("confirm-delete");
      dialog.returnValue = "";
      dialog.addEventListener("close", () => { if (dialog.returnValue === "yes") discard(card); }, { once: true });
      dialog.showModal();
    } else discard(card);
  }

  function discard(card) {
    if (openCard === card) closeCard();
    const flag = field(card, "DELETE");
    card.hidden = true;
    if (flag.type === "checkbox") flag.checked = true;
    flag.value = "on";
    renumber();
    markDirty();
    closeUndo();
    closeUndo = notify(text.deleted, "info", {
      label: text.undo,
      run: () => {
        card.hidden = false;
        if (flag.type === "checkbox") flag.checked = false;
        else flag.value = "";
        renumber();
        markDirty();
      },
    });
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
    onChoose: ({ item }) => { // short rows are easier to sort; the grabbed one stays under the pointer
      release();
      expand(item, false);
      foldOthers(item);
    },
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

  /** Show on the page what the server answered, without reloading it. */
  function applyReply(reply, sentLogo) {
    // From now on this page edits the saved survey.
    if (reply.edit_url) {
      previewButton.dataset.url = reply.preview_url;
      form.dataset.autosave = reply.autosave_url;
      form.setAttribute("action", reply.edit_url); // form.action is the buttons named "action"
      if (location.pathname !== reply.edit_url) history.replaceState(null, "", reply.edit_url + location.hash);
    }
    if (reply.logo && logoInput.files[0] === sentLogo) { logoInput.value = ""; showLogo(reply.logo); }

    list.querySelectorAll(".q-card").forEach((card) => {
      const index = card.dataset.prefix.split("-")[1];
      if (reply.ids && reply.ids[index]) field(card, "id").value = reply.ids[index];
      // Normally the page has already found the problem; otherwise show the answer of the server.
      const errors = reply.question_errors[index] || [];
      if (errors.length && card.dataset.checked && !problemsOf(card, true).length) {
        showProblems(card, errors.map((message) => [message]));
      }
    });
    document.querySelectorAll("[data-survey-error]").forEach((p) => {
      p.textContent = (reply.survey_errors[p.dataset.surveyError] || [""])[0];
    });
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

    applyReply(reply, sentLogo);
    savedVersion = sentVersion;
    allSaved = reply.status === "saved";
    if (version !== sentVersion) { setStatus("dirty"); schedule(1500); }
    else setStatus(allSaved ? "saved" : Object.keys(reply.question_errors).length ? "incomplete" : "titleProblem");
  }

  form.addEventListener("input", (event) => {
    if (event.target.closest(".opt-items")) return; // handled by the list itself
    if (event.target === form.elements.title) showTitle();
    if (event.target === description) fit();
    if (openCard) {
      refreshSummary(openCard);
      // A changed text can also settle the alert of the question it repeated.
      if (event.target.classList.contains("q-label")) recheckAll();
      else recheck(openCard);
    }
    markDirty();
  });
  form.addEventListener("keydown", (event) => {
    // Enter in a one-line field must not submit the survey.
    if (event.key === "Enter" && event.target.tagName === "INPUT") event.preventDefault();
  });

  // Save, preview and publish also go through the background: the page stays still.
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitting) return;
    const button = event.submitter;
    const publishing = button?.value === "publish";
    if (publishing && !cards().some((card) => card.dataset.type !== "section_header")) {
      notify(text.noQuestions, "error");
      showTab("questions");
      return;
    }
    const faulty = checkAll(publishing);
    if (faulty.length) {
      blame(faulty);
      autosave(); // a draft keeps what is complete
      return;
    }
    submitting = true;
    clearTimeout(timer);
    const body = () => {
      const data = new FormData(form);
      if (button) data.set(button.name, button.value);
      return data;
    };
    button?.setAttribute("aria-busy", "true");
    if (running) await running; // it returns ids this save needs
    clearTimeout(timer);
    const sentVersion = version;
    const sentLogo = logoInput.files[0];
    setStatus("saving");
    let leaving = false;
    try {
      const response = await fetch(form.getAttribute("action"), {
        method: "POST", body: body(), headers: { "X-CSRFToken": csrf, Accept: "application/json" },
      });
      if (!response.ok || response.redirected) throw new Error(response.status);
      const reply = await response.json();
      if (reply.status === "redirect") {
        leaving = true;
        savedVersion = version;
        allSaved = true;
        const here = location.href.split("#")[0];
        const target = new URL(reply.url, location.href);
        location.href = target;
        if (target.href.split("#")[0] === here) location.reload();
        return;
      }
      applyReply(reply, sentLogo);
      if (reply.status === "refused") {
        notify(reply.message, "error");
        allSaved = false;
        setStatus("dirty");
        const broken = list.querySelector(".q-card.has-errors:not([hidden])");
        if (broken) { showTab("questions"); open(broken); broken.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
        else if (reply.survey_errors.title) { showTab("questions"); form.elements.title.focus(); }
        else if (Object.keys(reply.survey_errors).length) showTab("settings");
      } else {
        closeUndo();
        savedVersion = sentVersion;
        allSaved = true;
        setStatus(version === sentVersion ? "saved" : "dirty");
        if (version !== sentVersion) schedule(1500);
        reply.messages.forEach((m) => notify(m.text, m.type));
      }
    } catch {
      setStatus("error");
      notify(document.body.dataset.failed, "error");
    } finally {
      button?.removeAttribute("aria-busy");
      if (!leaving) submitting = false;
    }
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

  // ----------------------------------------------------------------- preview
  // A draft is saved first; a published survey shows what respondents see now.
  previewButton.addEventListener("click", async () => {
    if (!cards().length) return notify(text.noQuestions, "error");
    if (form.dataset.autosave) {
      if (running) await running;
      await autosave();
      if (statusBox.dataset.state === "error") return notify(document.body.dataset.failed, "error");
      if (!allSaved) notify(text.partialPreview, "warning");
    } else if (version !== savedVersion) notify(text.savedVersion, "warning");
    if (previewButton.dataset.url) openPreview(previewButton.dataset.url);
  });

  // ------------------------------------------------------------------- start
  cards().forEach((card) => { setupCard(card); card.dataset.checked = "1"; }); // what is stored is complete
  list.classList.remove("invisible");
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
