// Inspire — four practices, three actions per horizon, and a note for what you did.
const el = (id) => document.getElementById(id);
const ACTOR = "urn:app:inspire";
const ui = {
  state: el("state"), tabs: el("tabs"), view: el("view"),
  views: el("views"), generate: el("generate"),
  sheet: el("sheet"), action: el("action"), horizon: el("horizon"),
  report: el("report"), save: el("save"), saved: el("saved"), close: el("close"),
};

let practices = [];
let reports = [];
let active = null;
let view = "actions";        // actions · history · notes
let chosen = null;
let busy = false;

const say = (text, bad) => {
  ui.state.textContent = text;
  ui.state.className = "label" + (bad ? " bad" : "");
};

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/ld+json", "X-Actor": ACTOR },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });
  if (res.status === 401) { location.href = "/login?next=/inspire/"; throw new Error("signed out"); }
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) throw new Error(data.msg || data.error || ("HTTP " + res.status));
  return data;
}

async function load() {
  const [graph, notes] = await Promise.all([
    api("GET", "/objects?type=Practice&full=1"),
    api("GET", "/objects?type=Note&tag=report"),
  ]);
  practices = (graph["@graph"] || []).sort((a, b) => (a.order || 0) - (b.order || 0) ||
    String(a.title).localeCompare(String(b.title)));
  reports = (notes["@graph"] || []).sort((a, b) =>
    String(b.updated || b.created || "").localeCompare(String(a.updated || a.created || "")));
  if (!active || !practices.find((p) => p["@id"] === active["@id"])) active = practices[0] || null;
  renderTabs();
  render();
}

function renderTabs() {
  ui.tabs.innerHTML = "";
  for (const p of practices) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = p.title || p.slug;
    b.className = p === active ? "tab on" : "tab";
    b.onclick = () => {
      active = p;
      view = "actions";
      setViewButtons();
      renderTabs();
      render();
    };
    ui.tabs.appendChild(b);
  }
}

function latestBatch(p) {
  return (p.batches || [])[0] || null;
}

// one builder for a horizon block, used by the live list and by every batch in the
// history — so the past looks like the present by construction, not by imitation
function spanSection(span, actions) {
  const section = document.createElement("section");
  section.className = "span";
  section.dataset.span = span.key;

  const h = document.createElement("h2");
  const pill = document.createElement("span");
  pill.className = "pill";
  pill.textContent = span.label;
  h.appendChild(pill);
  section.appendChild(h);

  for (const action of actions) {
    const row = document.createElement("div");
    row.className = "action-row";
    const text = document.createElement("span");
    text.className = "text";
    text.textContent = action.text;
    row.appendChild(text);
    const b = document.createElement("button");
    b.type = "button";
    b.className = "do";
    b.textContent = "did it";
    b.onclick = () => openReport(action, span);
    row.appendChild(b);
    section.appendChild(row);
  }
  if (!actions.length) {
    const p = document.createElement("p");
    p.className = "label";
    p.textContent = "nothing for this horizon in this batch";
    section.appendChild(p);
  }
  return section;
}

function actionsOf(batch, span) {
  return (batch.actions || []).filter((a) => a.timespan === span.key);
}

function render() {
  ui.view.innerHTML = "";
  if (!active) { say("no practices"); return; }
  if (view === "history") { renderHistory(); return; }
  if (view === "notes") { renderNotes(); return; }

  const batch = latestBatch(active);
  if (!batch) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "Nothing generated yet. Press “3 new” and they will be written for you.";
    ui.view.appendChild(p);
    say(`${active.title} · no batches`);
    return;
  }

  for (const span of active.timespans || []) {
    ui.view.appendChild(spanSection(span, actionsOf(batch, span)));
  }

  const foot = document.createElement("p");
  foot.className = "label";
  foot.textContent = `batch of ${(batch.at || "").slice(0, 16).replace("T", " ")} · ${(active.batches || []).length} kept` +
    (batch.model ? ` · ${batch.model}` : "");
  ui.view.appendChild(foot);
  say(`${active.title} · ${(batch.actions || []).length} actions`);
}

function renderHistory() {
  const batches = active.batches || [];
  if (!batches.length) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "No batches yet.";
    ui.view.appendChild(p);
  }

  batches.forEach((batch, index) => {
    const wrap = document.createElement("details");
    wrap.className = "batch";
    if (index === 0) wrap.open = true;

    const summary = document.createElement("summary");
    const when = document.createElement("span");
    when.className = "when";
    when.textContent = (batch.at || "").slice(0, 16).replace("T", " ");
    summary.appendChild(when);
    const facts = document.createElement("span");
    facts.className = "facts";
    facts.textContent = `${(batch.actions || []).length} actions` +
      (batch.tokens ? ` · ${batch.tokens} tokens` : "") +
      (index === 0 ? " · latest" : "");
    summary.appendChild(facts);
    wrap.appendChild(summary);

    for (const span of active.timespans || []) {
      wrap.appendChild(spanSection(span, actionsOf(batch, span)));
    }
    ui.view.appendChild(wrap);
  });

  say(`${active.title} · ${batches.length} batch${batches.length === 1 ? "" : "es"}`);
}

function renderNotes() {
  if (!reports.length) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "No reports yet. Press “did it” beside an action and write what happened.";
    ui.view.appendChild(p);
    say(`${active.title} · 0 reports`);
    return;
  }
  reports.forEach((note, index) => {
    const block = document.createElement("details");
    block.className = "report";
    if (index === 0) block.open = true;
    const summary = document.createElement("summary");
    const when = document.createElement("span");
    when.className = "when";
    when.textContent = (note.updated || note.created || "").slice(0, 10);
    summary.appendChild(when);
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = note.title;
    summary.appendChild(title);
    block.appendChild(summary);
    const body = document.createElement("div");
    body.className = "report-body";
    body.textContent = (note.body || "").replace(/\*\*/g, "");
    block.appendChild(body);
    ui.view.appendChild(block);
  });
  say(`${active.title} · ${reports.length} report${reports.length === 1 ? "" : "s"}`);
}

function setViewButtons() {
  for (const b of ui.views.querySelectorAll("button")) {
    b.classList.toggle("on", b.dataset.view === view);
  }
}

function openReport(action, span) {
  chosen = { action, span };
  ui.sheet.hidden = false;
  ui.action.textContent = action.text;
  ui.horizon.textContent = span.label;
  ui.horizon.dataset.span = span.key;
  ui.report.value = "";
  ui.saved.textContent = "";
  ui.report.focus();
}

function closeSheet() {
  chosen = null;
  ui.sheet.hidden = true;
}

ui.close.onclick = closeSheet;
ui.sheet.addEventListener("click", (e) => { if (e.target === ui.sheet) closeSheet(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !ui.sheet.hidden) closeSheet(); });

ui.views.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-view]");
  if (!button) return;
  view = button.dataset.view;
  setViewButtons();
  render();
});

ui.generate.onclick = async () => {
  if (!active || busy) return;
  busy = true;
  ui.generate.disabled = true;
  say("thinking…");
  try {
    const out = await api("POST", `/objects/${active["@id"]}/hooks/generate`, {});
    if (out && out.error) throw new Error(out.error);
    await load();
    say("three new · " + (out.batch.actions || []).length + " actions");
  } catch (err) {
    say("could not generate — " + err.message, true);
  } finally {
    busy = false;
    ui.generate.disabled = false;
  }
};

ui.save.onclick = async () => {
  if (!chosen) return;
  const report = ui.report.value.trim();
  if (!report) { ui.saved.textContent = "write something first"; return; }
  ui.save.disabled = true;
  try {
    const out = await api("POST", `/objects/${active["@id"]}/hooks/record`, {
      action: chosen.action.text, timespan: chosen.span.label, report,
    });
    if (out.error) throw new Error(out.error);
    ui.saved.textContent = "written · " + out.note.split("/").pop();
    await load();
  } catch (err) {
    ui.saved.textContent = "failed — " + err.message;
  } finally {
    ui.save.disabled = false;
  }
};

load().catch((err) => say("cannot load — " + err.message, true));
