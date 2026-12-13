// The design register: requirements as objects, revised by intent, assembled into a document.
const el = (id) => document.getElementById(id);
const ui = {
  state: el("state"), kinds: el("kinds"), statuses: el("statuses"), search: el("search"),
  view: el("view"), docbar: el("docbar"), save: el("save"), print: el("print"),
  modes: document.querySelector(".modes"), register: document.querySelector(".register"),
  sheet: el("sheet"), sheetId: el("sheet-id"), sheetStatement: el("sheet-statement"),
  sheetReason: el("sheet-reason"), sheetEvidence: el("sheet-evidence"),
  evidenceRow: el("evidence-row"), newIdRow: el("newid-row"), sheetNewId: el("sheet-newid"),
  sheetCancel: el("sheet-cancel"), sheetSave: el("sheet-save"),
};

let all = [];
let docType = "Requirement";        // Requirement | Clause — what the register is showing
let kind = "all";
let status = "all";
let query = "";
let mode = "list";
let documentText = "";
let editing = null;

const KIND_LABEL = {
  functional: "Functional", interface: "Interface", data: "Data and semantics",
  quality: "Quality attributes", operational: "Operational",
};
const KIND_ORDER = ["functional", "interface", "data", "quality", "operational"];
const KIND_LETTER = { functional: "F", interface: "I", data: "D", quality: "Q", operational: "O" };

// a requirement says what should be true; a clause says what the contract says, and proves it
function idOf(item) { return item.clauseId || item.reqId; }
function textOf(item) { return item.text || item.statement; }
function evidenceOf(item) { return item.tests || item.evidence || []; }
function slugOfItem(item) { return item["@id"]; }
const OPEN_STATUS = ["proposed", "implemented", "suspect"];

async function api(method, path, body) {
  const options = { method, headers: { "Content-Type": "application/json" }, credentials: "same-origin" };
  if (body !== undefined) options.body = JSON.stringify(body);
  const response = await fetch(path, options);
  if (response.status === 401 || response.status === 302) {
    location.href = "/login?next=" + encodeURIComponent(location.pathname);
    throw new Error("not signed in");
  }
  if (!response.ok) throw new Error(path + " → " + response.status + " " + (await response.text()).slice(0, 200));
  return response.json();
}

function say(text) { ui.state.textContent = text; }

function matches(req, needle) {
  if (!needle) return true;
  const hay = [idOf(req), textOf(req), req.rationale, evidenceOf(req).join(" ")]
    .join(" ").toLowerCase();
  return needle.toLowerCase().split(/\s+/).every((word) => hay.includes(word));
}

function filtered() {
  return all.filter((req) =>
    (kind === "all" || req.kind === kind) &&
    (status === "all" || req.status === status) &&
    matches(req, query.trim()));
}

function statusPill(value) {
  const pill = document.createElement("span");
  pill.className = "status " + value;
  pill.textContent = value || "—";
  return pill;
}

function nextId(req) {
  const letter = KIND_LETTER[req.kind] || "X";
  const numbers = all
    .filter((other) => other.kind === req.kind && String(other.reqId || "").indexOf("REQ-" + letter + "-") === 0)
    .map((other) => parseInt(String(other.reqId).split("-").pop(), 10))
    .filter((n) => !isNaN(n));
  const next = (numbers.length ? Math.max.apply(null, numbers) : 0) + 1;
  return "REQ-" + letter + "-" + String(next).padStart(2, "0");
}

function slugOf(reqId) { return "requirements/" + String(reqId).toLowerCase(); }

function renderCard(req) {
  const card = document.createElement("article");
  card.className = "req";
  card.dataset.kind = req.kind;
  card.dataset.status = req.status;

  const top = document.createElement("div");
  top.className = "top";
  const id = document.createElement("span");
  id.className = "id";
  id.textContent = idOf(req);
  top.appendChild(id);
  const rev = document.createElement("span");
  rev.className = "rev";
  rev.textContent = "rev " + (req.rev || 1);
  top.appendChild(rev);
  const kindTag = document.createElement("span");
  kindTag.className = "kind";
  kindTag.textContent = req.kind;
  top.appendChild(kindTag);
  top.appendChild(statusPill(req.status));
  card.appendChild(top);

  const statement = document.createElement("p");
  statement.className = "statement";
  statement.textContent = textOf(req);
  card.appendChild(statement);

  if (req.status === "withdrawn") {
    const note = document.createElement("p");
    note.className = "withdrawn-note";
    note.textContent = "withdrawn " + (req.withdrawnAt || "—") +
      ((req.supersededBy || []).length ? " · superseded by " + req.supersededBy.join(", ") : "");
    card.appendChild(note);
  } else if ((req.supersedes || []).length) {
    const note = document.createElement("p");
    note.className = "supersedes-note";
    note.textContent = "supersedes " + req.supersedes.join(", ");
    card.appendChild(note);
  }

  if (req.rationale) {
    const why = document.createElement("p");
    why.className = "rationale";
    why.textContent = req.rationale;
    card.appendChild(why);
  }

  if (evidenceOf(req).length) {
    const list = document.createElement("ul");
    list.className = "evidence";
    for (const item of evidenceOf(req)) {
      const li = document.createElement("li");
      const code = document.createElement("code");
      code.textContent = item;
      li.appendChild(code);
      list.appendChild(li);
    }
    card.appendChild(list);
  }

  const actions = document.createElement("div");
  actions.className = "card-actions";
  if (req.status !== "withdrawn") {
    const revise = document.createElement("button");
    revise.type = "button";
    revise.textContent = "revise";
    revise.addEventListener("click", () => openSheet(req));
    actions.appendChild(revise);
  }
  if (OPEN_STATUS.indexOf(req.status) >= 0) {
    const verify = document.createElement("button");
    verify.type = "button";
    verify.textContent = "evidence re-run";
    verify.addEventListener("click", () => verifyRequirement(req));
    actions.appendChild(verify);
  }
  if (actions.children.length) card.appendChild(actions);

  const changes = req.changes || [];
  if (changes.length > 1 || (changes.length === 1 && changes[0].was)) {
    const detail = document.createElement("details");
    detail.className = "changes";
    const summary = document.createElement("summary");
    summary.textContent = changes.length + " steps";
    detail.appendChild(summary);
    for (const step of changes.slice().reverse()) {
      const line = document.createElement("p");
      line.className = "change";
      const head = document.createElement("span");
      head.className = "change-head";
      head.textContent = "rev " + step.rev + " · " + step.at;
      line.appendChild(head);
      const text = document.createElement("span");
      text.textContent = " — " + step.reason;
      line.appendChild(text);
      if (step.was) {
        const was = document.createElement("span");
        was.className = "was";
        was.textContent = " was: " + step.was;
        line.appendChild(was);
      }
      detail.appendChild(line);
    }
    card.appendChild(detail);
  }

  return card;
}

function renderList() {
  const rows = filtered();
  ui.view.innerHTML = "";
  ui.docbar.hidden = true;

  if (!rows.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = all.length
      ? `A filter is hiding all ${all.length} requirements — clear the search box or the chips.`
      : "No requirements in the space yet.";
    ui.view.appendChild(empty);
    say(all.length + " requirements");
    return;
  }

  for (const req of rows) ui.view.appendChild(renderCard(req));

  const withdrawn = rows.filter((r) => r.status === "withdrawn").length;
  const suspect = rows.filter((r) => r.status === "suspect").length;
  say(`${docType === "Clause" ? "clauses" : "requirements"}: ${rows.length} of ${all.length} · ${kind === "all" ? "every kind" : kind}` +
      (suspect ? ` · ${suspect} suspect` : "") +
      (withdrawn ? ` · ${withdrawn} withdrawn` : ""));
}

const CLAUSE_LABEL = { contract: "Contract", exclusion: "Defect exclusions", uncertainty: "Uncertainties", incidental: "Incidental" };

// how a set of statements is grouped when it is read as a document
function grouping(rows) {
  if (docType === "Clause") {
    const order = ["contract", "exclusion", "uncertainty", "incidental"];
    return order.filter((name) => rows.some((r) => r.kind === name))
                .map((name) => [CLAUSE_LABEL[name], rows.filter((r) => r.kind === name)]);
  }
  return KIND_ORDER.filter((name) => rows.some((r) => r.kind === name))
                  .map((name) => [KIND_LABEL[name], rows.filter((r) => r.kind === name)]);
}

function buildDocument(rows) {
  const stamp = new Date().toISOString().slice(0, 16).replace("T", " ");
  const noun = docType === "Clause" ? "clause" : "requirement";
  const lines = [
    docType === "Clause" ? "# Specification — section 3, as clauses" : "# Requirements — SODEA and Morpheus",
    "",
    `_${rows.length} ${noun}${rows.length === 1 ? "" : "s"} · ` +
    `${kind === "all" ? "every kind" : kind} · ${status === "all" ? "any status" : status}` +
    `${query.trim() ? " · matching “" + query.trim() + "”" : ""} · built ${stamp}_`,
    "",
  ];

  const groups = grouping(rows);
  for (const [label, members] of groups) {
    lines.push("## " + label, "");
    for (const req of members) {
      const head = `**${idOf(req)}** · rev ${req.rev || 1} · ${req.status}` +
                   (req.level ? ` · ${req.level}` : "");
      lines.push(head, "");
      lines.push(textOf(req), "");
      if (req.status === "withdrawn") {
        lines.push("_withdrawn " + (req.withdrawnAt || "—") +
                   ((req.supersededBy || []).length ? ", superseded by " + req.supersededBy.join(", ") : "") + "_", "");
      }
      if ((req.supersedes || []).length) lines.push("_supersedes " + req.supersedes.join(", ") + "_", "");
      if (req.rationale) lines.push("_" + req.rationale + "_", "");
      for (const step of (req.changes || []).slice(1)) {
        lines.push(`- rev ${step.rev} · ${step.at} · ${step.reason}`);
      }
      for (const item of evidenceOf(req)) lines.push("- `" + item + "`");
      lines.push("");
    }
  }
  if (!groups.length) lines.push("_Nothing in the register matches this filter._", "");
  return lines.join("\n");
}

function renderDocument() {
  const rows = filtered();
  documentText = buildDocument(rows);
  ui.view.innerHTML = "";
  const article = document.createElement("article");
  article.className = "document";
  article.innerHTML = window.mdToHtml(documentText);
  ui.view.appendChild(article);
  ui.docbar.hidden = false;
  say(`${rows.length} requirement${rows.length === 1 ? "" : "s"} in the document`);
}

function render() {
  if (mode === "document") renderDocument();
  else renderList();
}

function chips(nav, attribute, values, current, allLabel) {
  nav.innerHTML = "";
  const make = (value, label) => {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset[attribute] = value;
    button.textContent = label;
    if (value === current) button.classList.add("on");
    nav.appendChild(button);
  };
  make("all", allLabel);
  for (const value of values) make(value, value);
}

function buildChips() {
  const kindOrder = KIND_ORDER.filter((name) => all.some((item) => item.kind === name));
  const otherKinds = [...new Set(all.map((item) => item.kind))]
    .filter((name) => name && !kindOrder.includes(name)).sort();
  const statuses = [...new Set(all.map((item) => item.status))].filter(Boolean).sort();
  chips(ui.kinds, "kind", kindOrder.concat(otherKinds), kind,
        docType === "Clause" ? "every kind" : "all");
  chips(ui.statuses, "status", statuses, status, "any status");
  for (const b of ui.register.querySelectorAll("button")) {
    b.classList.toggle("on", b.dataset.type === docType);
  }
}

function setChips() {
  for (const b of ui.kinds.querySelectorAll("button")) b.classList.toggle("on", b.dataset.kind === kind);
  for (const b of ui.statuses.querySelectorAll("button")) b.classList.toggle("on", b.dataset.status === status);
  for (const b of ui.modes.querySelectorAll("button")) b.classList.toggle("on", b.dataset.mode === mode);
  for (const b of ui.register.querySelectorAll("button")) b.classList.toggle("on", b.dataset.type === docType);
}

function openSheet(req) {
  editing = req;
  ui.sheetId.textContent = idOf(req) + (req.rev ? " rev " + req.rev : "");
  ui.sheetStatement.value = textOf(req) || "";
  ui.sheetReason.value = "";
  ui.sheetEvidence.checked = false;
  document.querySelector('input[name="intent"][value="same"]').checked = true;
  ui.sheetNewId.value = docType === "Clause" ? "" : nextId(req);
  ui.newIdRow.hidden = true;
  ui.evidenceRow.hidden = false;
  ui.sheet.hidden = false;
  ui.sheetStatement.focus();
}

function closeSheet() {
  ui.sheet.hidden = true;
  editing = null;
}

async function saveRevision() {
  if (!editing) return;
  const intent = docType === "Clause" ? "same"
    : document.querySelector('input[name="intent"]:checked').value;
  const payload = {
    statement: ui.sheetStatement.value.trim(),
    reason: ui.sheetReason.value.trim(),
    intent,
  };
  if (intent === "same") payload.evidenceChanged = ui.sheetEvidence.checked;
  else {
    payload.newReqId = (ui.sheetNewId.value.trim() || nextId(editing)).toUpperCase();
    payload.newId = slugOf(payload.newReqId);
  }
  const shownId = idOf(editing);
  const objectId = editing["@id"];
  ui.sheetSave.disabled = true;
  try {
    const result = await api("POST", "/objects/" + objectId + "/hooks/revise", payload);
    if (result.error) { say("could not revise — " + result.error); return; }
    closeSheet();
    await load();
    if (result.newReqId) say(result.superseded + " withdrawn · " + result.newReqId + " created");
    else say(shownId + " now rev " + result.rev + " · " + result.status);
  } catch (error) {
    say("could not revise — " + error.message);
  } finally {
    ui.sheetSave.disabled = false;
  }
}

async function verifyRequirement(req) {
  try {
    const result = await api("POST", "/objects/" + req["@id"] + "/hooks/verify", { note: "re-run from the register" });
    if (result.error) { say(result.error); return; }
    await load();
    say(idOf(req) + " verified");
  } catch (error) {
    say("could not verify — " + error.message);
  }
}

ui.register.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-type]");
  if (!button || button.dataset.type === docType) return;
  docType = button.dataset.type;
  kind = "all";
  status = "all";
  query = "";
  ui.search.value = "";
  mode = "list";
  load().catch((error) => say("could not load — " + error.message));
});

ui.kinds.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-kind]");
  if (!button) return;
  kind = button.dataset.kind;
  setChips();
  render();
});

ui.statuses.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  status = button.dataset.status;
  setChips();
  render();
});

ui.modes.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-mode]");
  if (!button) return;
  mode = button.dataset.mode;
  setChips();
  render();
});

document.querySelectorAll('input[name="intent"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    const isNew = document.querySelector('input[name="intent"]:checked').value === "new";
    ui.newIdRow.hidden = !isNew;
    ui.evidenceRow.hidden = isNew;
  });
});

let searchTimer = null;
ui.search.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { query = ui.search.value; render(); }, 180);
});

ui.print.addEventListener("click", () => { window.print(); });

ui.save.addEventListener("click", async () => {
  const rows = filtered();
  if (!rows.length) return;
  const stamp = new Date().toISOString().slice(0, 16).replace(/[-:]/g, "").replace("T", "-");
  const slug = "notes/requirements-" + stamp;
  ui.save.disabled = true;
  try {
    await api("PUT", "/objects/" + slug, {
      "@context": "https://sodea.org/context/1",
      "@id": slug, "@type": "Note", "slug": slug,
      title: "Requirements — " + (kind === "all" ? "every kind" : kind) + " (" + rows.length + ")",
      body: documentText,
      tags: ["requirement", "sodea", "document"],
      created: new Date().toISOString().slice(0, 19),
    });
    say("saved as " + slug);
  } catch (error) {
    say("could not save — " + error.message);
  } finally {
    ui.save.disabled = false;
  }
});

ui.sheetCancel.addEventListener("click", closeSheet);
ui.sheetSave.addEventListener("click", saveRevision);
ui.sheet.addEventListener("click", (event) => { if (event.target === ui.sheet) closeSheet(); });
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !ui.sheet.hidden) closeSheet();
});

async function load() {
  const data = await api("GET", "/objects?type=" + docType);
  all = (data["@graph"] || []).slice().sort((a, b) =>
    (a.order || 0) - (b.order || 0) ||
    String(idOf(a)).localeCompare(String(idOf(b))));
  buildChips();
  render();
}

(async function start() {
  try {
    setChips();
    await load();
  } catch (error) {
    say("could not load the register — " + error.message);
  }
})();
