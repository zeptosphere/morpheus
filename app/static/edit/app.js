// Edit — the publication's words, as objects.
//
// The Morpheus space is the working copy: every page is a Document object holding the Markdown
// file exactly as it sits in the repository. Saving writes the object (versioned and reversible);
// queueing asks for the site to be rebuilt from the objects, which is a separate, deliberate step.

const ACTOR = 'urn:app:edit';
const state = document.getElementById('state');
const listEl = document.getElementById('list');
const editor = document.getElementById('editor');
const preview = document.getElementById('preview');
const docTitle = document.getElementById('docTitle');
const docRoute = document.getElementById('docRoute');
const dirtyFlag = document.getElementById('dirty');
const main = document.querySelector('main');
const tabs = [...document.querySelectorAll('.tabs [data-tab]')];
const saveButton = document.getElementById('save');
const queueButton = document.getElementById('queue');

let documents = [];
let sections = [];          // DocumentSection objects, each a part of a longer document
const edited = new Set();   // ids changed since they were loaded or last saved
let current = null;
let original = '';

const api = async (method, path, body) => {
  const response = await fetch(path, {
    method,
    headers: { 'content-type': 'application/json', 'X-Actor': ACTOR },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  if (response.status === 401 || response.redirected) throw new Error('not signed in');
  if (!response.ok) throw new Error(text.slice(0, 200));
  return text ? JSON.parse(text) : null;
};

/* ---------------- a small renderer: enough for the page's own Markdown ---------------- */

const escape = (text) => text.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

function inline(text) {
  return escape(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>');
}

function render(markdown) {
  // frontmatter is shown as a small block rather than rendered as prose
  let body = markdown;
  let front = '';
  const match = markdown.match(/^---\n([\s\S]*?)\n---\n?/);
  if (match) {
    front = `<pre class="front">${escape(match[1])}</pre>`;
    body = markdown.slice(match[0].length);
  }
  const lines = body.split('\n');
  const out = [];
  let inCode = false;
  let para = [];
  let list = null;

  const flushPara = () => {
    if (!para.length) return;
    const html = para.map((line) => inline(line)).join(' ').replace(/\u0000/g, '<br>');
    out.push(`<p>${html}</p>`);
    para = [];
  };
  const flushList = () => { if (list) { out.push(`<${list.tag}${list.tag === 'ul' ? '' : ''}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.tag}>`); list = null; } };

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (inCode) { out.push('</code></pre>'); inCode = false; }
      else { flushPara(); flushList(); out.push('<pre><code>'); inCode = true; }
      continue;
    }
    if (inCode) { out.push(escape(line) + '\n'); continue; }

    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      flushPara(); flushList();
      const level = heading[1].length;
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }
    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+\.\s+(.*)$/);
    if (bullet || numbered) {
      flushPara();
      const tag = bullet ? 'ul' : 'ol';
      if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
      list.items.push((bullet || numbered)[1]);
      continue;
    }
    if (!line.trim()) { flushPara(); flushList(); continue; }
    if (line.startsWith('> ')) { flushPara(); flushList(); out.push(`<blockquote>${inline(line.slice(2))}</blockquote>`); continue; }
    // two trailing spaces are a hard break in Markdown, and these documents use them for banners
    para.push(line.endsWith('  ') ? line.trim() + '\u0000' : line.trim());
  }
  if (inCode) out.push('</code></pre>');
  flushPara(); flushList();
  return front + out.join('\n');
}

/* ---------------- tabs ---------------- */

function setTab(name, { focus = false } = {}) {
  main.dataset.active = name;
  for (const tab of tabs) {
    const active = tab.dataset.tab === name;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
  }
  if (name === 'preview') preview.innerHTML = render(editor.value);
  if (focus) tabs.find((tab) => tab.dataset.tab === name)?.focus();
}

for (const tab of tabs) {
  tab.addEventListener('click', () => setTab(tab.dataset.tab));
  tab.addEventListener('keydown', (event) => {
    const index = tabs.indexOf(tab);
    if (event.key === 'ArrowRight') setTab(tabs[(index + 1) % tabs.length].dataset.tab, { focus: true });
    if (event.key === 'ArrowLeft') setTab(tabs[(index - 1 + tabs.length) % tabs.length].dataset.tab, { focus: true });
  });
}

/* ---------------- loading ---------------- */

async function load() {
  const graph = await api('GET', '/objects?type=Document');
  documents = (graph['@graph'] || []).sort((a, b) => (a.section || '').localeCompare(b.section || '') || a.route.localeCompare(b.route));

  // A long document can be stored as a preamble plus ordered sections. The editor shows the
  // sections under their document, so a part can be opened and edited on its own.
  const sectionGraph = await api('GET', '/objects?type=DocumentSection');
  sections = (sectionGraph['@graph'] || []).sort((a, b) => (a.order || 0) - (b.order || 0));
  const byParent = new Map();
  for (const section of sections) {
    if (!byParent.has(section.parent)) byParent.set(section.parent, []);
    byParent.get(section.parent).push(section);
  }

  const bySection = new Map();
  for (const doc of documents) {
    const section = doc.section || 'Other';
    if (!bySection.has(section)) bySection.set(section, []);
    bySection.get(section).push(doc);
  }

  listEl.innerHTML = '';
  for (const [section, docs] of bySection) {
    const group = document.createElement('div');
    group.className = 'group';
    const heading = document.createElement('p');
    heading.className = 'label';
    heading.textContent = section;
    group.appendChild(heading);
    for (const doc of docs) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = doc.title;
      button.dataset.id = doc['@id'];
      button.addEventListener('click', () => open(doc));
      group.appendChild(button);
      for (const section of byParent.get(doc['@id']) || []) {
        const sub = document.createElement('button');
        sub.type = 'button';
        sub.className = 'sub';
        sub.textContent = section.title;
        sub.dataset.id = section['@id'];
        sub.addEventListener('click', () => open(section));
        group.appendChild(sub);
      }
    }
    listEl.appendChild(group);
  }

  state.textContent = `${documents.length} pages${sections.length ? ` · ${sections.length} sections` : ''}`;
  if (documents.length) open(documents[0], { moveToSource: false });
}

function open(doc, { moveToSource = true } = {}) {
  if (dirtyFlag.hidden === false && !confirm('Discard unsaved changes?')) return;
  current = doc;
  original = doc.body;
  editor.value = doc.body;
  docTitle.textContent = doc.title;
  docRoute.textContent = doc.parent ? `${doc.route} · section ${doc.order}` : doc.route;
  dirtyFlag.hidden = true;
  preview.innerHTML = render(doc.body);
  for (const button of listEl.querySelectorAll('button')) {
    button.setAttribute('aria-current', button.dataset.id === doc['@id'] ? 'true' : 'false');
  }
  document.getElementById('previewTitle').textContent = doc.title;
  // Choosing a page on a phone means wanting to read or edit it; arriving at the app does not.
  if (moveToSource && window.matchMedia('(max-width: 1000px)').matches) setTab('source');
  else editor.focus();
}

/* ---------------- editing ---------------- */

let timer = 0;
editor.addEventListener('input', () => {
  dirtyFlag.hidden = editor.value === original;
  if (current) edited.add(current['@id']);
  clearTimeout(timer);
  timer = setTimeout(() => { preview.innerHTML = render(editor.value); }, 250);
});

async function save() {
  if (!current) return;
  state.textContent = 'saving…';
  const object = { ...current, body: editor.value, fileModified: new Date().toISOString() };
  try {
    await api('PUT', `/objects/${encodeURI(current['@id'])}`, object);
    current.body = editor.value;
    original = editor.value;
    edited.delete(current['@id']);
    dirtyFlag.hidden = true;
    state.textContent = `saved ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    state.textContent = `save failed: ${error.message}`;
  }
}

async function queue() {
  const pool = [...documents, ...sections];
  const changed = pool.filter((item) => edited.has(item['@id']));
  const request = {
    '@context': 'https://sodea.org/context/1',
    '@id': `publish/request-${Date.now()}`,
    '@type': 'PublishRequest',
    status: 'queued',
    requestedAt: new Date().toISOString(),
    documents: changed.map((doc) => ({ id: doc['@id'], route: doc.route })),
  };
  state.textContent = 'queueing…';
  try {
    await api('PUT', `/objects/${encodeURI(request['@id'])}`, request);
    state.textContent = `queued ${changed.length} page${changed.length === 1 ? '' : 's'} · ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    state.textContent = `queue failed: ${error.message}`;
  }
}

saveButton.addEventListener('click', save);
queueButton.addEventListener('click', queue);
document.addEventListener('keydown', (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key === 's') { event.preventDefault(); save(); }
});

load().catch((error) => { state.textContent = error.message; });
