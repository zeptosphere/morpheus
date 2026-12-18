// Media — the pictures in the space, and the reference to paste into a note.
const el = (id) => document.getElementById(id);
const ACTOR = "urn:app:library";
const ui = {
  state: el("state"), grid: el("grid"), empty: el("empty"), filter: el("filter"),
  add: el("add"), files: el("files"),
  sheet: el("sheet"), big: el("big"), name: el("name"), facts: el("facts"),
  sizes: el("sizes"), snippet: el("snippet"), copy: el("copy"), used: el("used"),
  close: el("close"), del: el("del"),
};

let media = [];
let notes = [];
let chosen = null;
let width = 0;

const say = (text, bad) => {
  ui.state.textContent = text;
  ui.state.className = "label" + (bad ? " bad" : "");
};
const kb = (n) => (n < 1024 ? n + " B" : Math.round(n / 1024) + " kB");

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/ld+json", "X-Actor": ACTOR },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });
  if (res.status === 401) { location.href = "/login?next=/library/"; throw new Error("signed out"); }
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) throw new Error(data.msg || ("HTTP " + res.status));
  return data;
}

// bringing a picture in: the bytes go to the space, the record follows, and the grid
// is read again so what you see is what is stored
async function uploadOne(file) {
  const res = await fetch("/media", {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream",
               "X-Filename": file.name, "X-Actor": ACTOR },
    body: file,
    credentials: "same-origin",
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) throw new Error(file.name + ": " + (data.msg || ("HTTP " + res.status)));
  return data;
}

async function upload(files) {
  const list = [...files].filter((f) => f.size > 0);
  if (!list.length) return;
  say("uploading " + list.length + " picture" + (list.length === 1 ? "" : "s") + "…");
  const done = [];
  for (const file of list) {
    try {
      done.push(await uploadOne(file));
    } catch (err) {
      say(err.message, true);
    }
  }
  await load();
  say("added " + done.length + " · " + kb(done.reduce((n, d) => n + (d.bytes || 0), 0)));
  if (done.length === 1) {
    const fresh = media.find((m) => m.url === done[0].url);
    if (fresh) open(fresh);
  }
}

ui.add.onclick = () => ui.files.click();
ui.files.onchange = async () => {
  const files = [...(ui.files.files || [])];
  ui.files.value = "";
  await upload(files);
};

// dropping files on the grid does the same thing
for (const type of ["dragenter", "dragover"]) {
  document.addEventListener(type, (event) => {
    if (!event.dataTransfer || ![...event.dataTransfer.types].includes("Files")) return;
    event.preventDefault();
    document.body.classList.add("dropping");
  });
}
for (const type of ["dragleave", "drop"]) {
  document.addEventListener(type, () => document.body.classList.remove("dropping"));
}
document.addEventListener("drop", (event) => {
  if (!event.dataTransfer || !event.dataTransfer.files.length) return;
  event.preventDefault();
  upload(event.dataTransfer.files);
});

async function load() {
  const [graph, notegraph] = await Promise.all([
    api("GET", "/objects?type=Media&full=1"),
    api("GET", "/objects?type=Note"),
  ]);
  media = (graph["@graph"] || []).sort((a, b) =>
    String(b.uploaded || "").localeCompare(String(a.uploaded || "")));
  notes = notegraph["@graph"] || [];
  render();
}

function matches(m) {
  const needle = ui.filter.value.trim().toLowerCase();
  if (!needle) return true;
  return [m.originalName, m.file, m.mime, (m.tags || []).join(" "), m.slug]
    .join(" ").toLowerCase().includes(needle);
}

function usesOf(m) {
  const name = String(m.file || "").split(".")[0];
  return notes.filter((n) => String(n.body || "").includes(name)).map((n) => n.title || n["@id"]);
}

function render() {
  const shown = media.filter(matches);
  ui.grid.innerHTML = "";
  for (const m of shown) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "card";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.src = m.url;
    img.alt = m.originalName || m.slug;
    card.appendChild(img);
    const meta = document.createElement("span");
    meta.className = "label";
    const uses = usesOf(m).length;
    meta.textContent = kb(m.bytes || 0) + " · " + (uses ? uses + " use" + (uses === 1 ? "" : "s") : "unused");
    card.appendChild(meta);
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = m.originalName || m.file.slice(0, 12) + "…";
    card.appendChild(name);
    card.onclick = () => open(m);
    ui.grid.appendChild(card);
  }
  ui.empty.hidden = shown.length > 0;
  const total = media.reduce((n, m) => n + (m.bytes || 0), 0);
  say(`${shown.length} of ${media.length} · ${kb(total)}`);
}

function snippetFor(m) {
  const base = (m.originalName || "picture").replace(/\.[a-z0-9]+$/i, "").replace(/[[\]]/g, "");
  return "![" + base + "](" + m.url + ")" + (width ? "{w=" + width + "}" : "");
}

function open(m) {
  chosen = m;
  width = 0;
  ui.sheet.hidden = false;
  ui.big.src = m.url;
  ui.big.alt = m.originalName || m.slug;
  ui.name.value = m.originalName || m.file;
  ui.facts.textContent = [m.mime, kb(m.bytes || 0), (m.sha256 || "").slice(0, 12) + "…",
                          (m.uploaded || "").slice(0, 16)].join(" · ");
  const uses = usesOf(m);
  ui.used.textContent = uses.length
    ? "used in " + uses.slice(0, 2).join(", ") + (uses.length > 2 ? " +" + (uses.length - 2) : "")
    : "not used anywhere yet";
  for (const b of ui.sizes.querySelectorAll("button")) b.classList.toggle("on", b.dataset.w === "0");
  ui.snippet.value = snippetFor(m);
  ui.snippet.focus();
  ui.snippet.select();
}

function close() {
  chosen = null;
  ui.sheet.hidden = true;
}

ui.filter.oninput = render;
ui.close.onclick = close;
ui.sheet.addEventListener("click", (event) => { if (event.target === ui.sheet) close(); });
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !ui.sheet.hidden) close();
});

ui.sizes.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button || !chosen) return;
  width = Number(button.dataset.w) || 0;
  for (const b of ui.sizes.querySelectorAll("button")) b.classList.toggle("on", b === button);
  ui.snippet.value = snippetFor(chosen);
  ui.snippet.focus();
  ui.snippet.select();
});

ui.copy.onclick = async () => {
  const text = ui.snippet.value;
  try {
    await navigator.clipboard.writeText(text);
    say("copied");
  } catch (err) {
    // a page served over http is not a secure context, so the clipboard API may refuse
    ui.snippet.focus();
    ui.snippet.select();
    document.execCommand("copy");
    say("copied — paste it into a note");
  }
};

ui.del.onclick = async () => {
  if (!chosen) return;
  const uses = usesOf(chosen);
  const warning = uses.length
    ? `That picture is used in ${uses.length} note(s): ${uses.join(", ")}.\n\nDelete it anyway? The notes will show a broken image.`
    : "Delete this picture?";
  if (!confirm(warning)) return;
  try {
    await api("DELETE", "/media/" + chosen.file);
    media = media.filter((m) => m.file !== chosen.file);
    close();
    render();
    say("deleted");
  } catch (err) {
    say("delete failed — " + err.message, true);
  }
};

load().catch((err) => say("cannot load — " + err.message, true));
