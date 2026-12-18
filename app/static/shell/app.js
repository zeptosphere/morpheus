// Shell — the space at once, and one object in focus.
//
// At the root, the space: categories, objects, search. Focus an object with `use`, and the same
// commands read that object's fields. `cd ..` releases the focus. Everything it does is an HTTP
// call the server already answers; nothing here is privileged beyond the session that got you in.

const out = document.getElementById('out');
const input = document.getElementById('input');
const promptEl = document.getElementById('prompt');
const where = document.getElementById('where');
const stateEl = document.getElementById('state');
const form = document.getElementById('line');

let focus = null;          // the object in focus, or null
let place = { kind: 'space' };   // { kind: 'space' } | { kind: 'category', name } | set by focus
let path = [];                   // field names inside the focused object: [] is the object itself
let apiKey = '';                 // held in memory only: never stored, never written to a page
let index = null;          // every object, once loaded
let commandHistory = [];
let historyAt = -1;

/* ---------------- output ---------------- */

function write(text, kind = '') {
  const span = document.createElement('span');
  if (kind) span.className = kind;
  span.textContent = text + '\n';
  out.appendChild(span);
  out.scrollTop = out.scrollHeight;
}

const error = (text) => write(text, 'err');
const ok = (text) => write(text, 'ok');

function setPrompt() {
  if (focus) {
    const at = path.length ? `${shortId(focus['@id'])}/${path.join('/')}` : shortId(focus['@id']);
    promptEl.textContent = `${at} >`;
    where.textContent = path.length ? `${focus['@id']} · ${path.join('.')}` : focus['@id'];
    input.placeholder = path.length ? 'ls · cat <key> · cd ..' : 'ls · cd <field> · cat <field> · history';
    return;
  }
  if (place.kind === 'category') {
    promptEl.textContent = `${place.name} >`;
    where.textContent = `category · ${place.name}`;
    input.placeholder = 'ls · use <@id> · cd ..';
    return;
  }
  promptEl.textContent = '/';
  where.textContent = 'the space';
  input.placeholder = 'ls · cd <category> · use <id> · grep <text> · help';
}

/** The value the shell is standing in: the object itself, or a field (or index) inside it. */
function here() {
  let value = focus;
  for (const step of path || []) {
    if (value === null || value === undefined) return undefined;
    value = Array.isArray(value) ? value[Number(step)] : value[step];
  }
  return value;
}

/** What can be listed at the current place: field names of an object, indices of a list. */
function childrenOf(value) {
  if (Array.isArray(value)) return value.map((_, index) => String(index));
  if (value && typeof value === 'object') return Object.keys(value);
  return [];
}

/** The category a filter names, if it names one: an exact name, or a unique beginning of one. */
function categoryNamed(filter) {
  if (!index || !filter) return null;
  const names = [...new Set(index.map(categoryOf))];
  const exact = names.find((name) => name.toLowerCase() === filter.toLowerCase());
  if (exact) return exact;
  const starts = names.filter((name) => name.toLowerCase().startsWith(filter.toLowerCase()));
  return starts.length === 1 ? starts[0] : null;
}

const shortId = (id) => (id || '').replace(/^urn:uuid:/, '').slice(0, 28);

/**
 * What an object belongs to.
 *
 * Most objects carry no category field: they are filed by their slug — `clocks/now` is in clocks,
 * `notes/spanish-101` in notes — and a few carry an explicit category, which wins. Objects with an
 * urn id and no slug fall into "other".
 */
function categoryOf(object) {
  if (object.category) return object.category;
  const slug = object.slug || '';
  if (slug.includes('/')) return slug.split('/')[0];
  const id = object['@id'] || '';
  if (id.includes('/') && !id.startsWith('urn:')) return id.split('/')[0];
  return 'other';
}

const ACTOR = 'urn:app:shell';

/* ---------------- api ---------------- */

async function api(path) {
  stateEl.textContent = 'working…';
  try {
    const response = await fetch(path, { headers: { 'X-Actor': ACTOR, ...(apiKey ? { 'x-api-key': apiKey } : {}) } });
    if (response.status === 401) throw new Error('not signed in — reload and sign in again');
    const text = await response.text();
    if (!response.ok) throw new Error(`${response.status} ${text.slice(0, 200)}`);
    return text ? JSON.parse(text) : null;
  } finally {
    stateEl.textContent = '';
  }
}

async function space() {
  if (index) return index;
  stateEl.textContent = 'loading the space…';
  const graph = await api('/objects');
  stateEl.textContent = '';
  index = graph['@graph'] || [];
  return index;
}

/* ---------------- helpers ---------------- */

const valueSize = (value) => (typeof value === 'string' ? value.length : JSON.stringify(value ?? '').length);

function describe(value) {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'string') return `string · ${value.length} chars`;
  if (Array.isArray(value)) return `list · ${value.length}`;
  if (typeof value === 'object') return `object · ${Object.keys(value).length} keys`;
  return typeof value;
}

const matches = (text, needle) => String(text ?? '').toLowerCase().includes(needle.toLowerCase());

/** Answers a bare value, honouring `| head -n`. */
function printValue(value, limit) {
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  if (!limit) { write(text); return; }
  const lines = text.split('\n');
  write(lines.slice(0, limit).join('\n'));
  if (lines.length > limit) write(`… ${lines.length - limit} more lines`, 'dim');
}

/* ---------------- commands ---------------- */

const commands = {
  async help() {
    write('The space, and the object in focus.\n', 'head');
    const rows = [
      ['ls [filter]', 'categories with counts; in a category, its objects; in an object, its fields'],
      ['cd <category>', 'enter a category — cd notes, cd clocks, cd "zs site"'],
      ['cd <field>', 'inside an object, descend into a structured field or list'],
      ['use <@id>', 'focus an object — ls then reads that object'],
      ['cd ..', 'up one: object → category → space'],
      ['cat <field> [| head -n]', 'a field of the object in focus'],
      ['cat id', 'the object in focus, as the server holds it'],
      ['grep <text> [--type=T]', 'search every object; reports where each hit lives'],
      ['find <field>=<value>', 'objects whose field contains the value'],
      ['history [@id]', 'version and dates; the space keeps no earlier wordings'],
      ['key <token>', 'the API key, for this tab only — private fields need it'],
      ['lock', 'forget the key'],
      ['get <path>', 'any API path, so the shell is never the limit'],
      ['open <@id>', 'the URL of an object in Iris'],
      ['pwd', 'where you are'],
      ['clear', 'clear the screen'],
    ];
    for (const [name, about] of rows) write(`  ${name.padEnd(30)} ${about}`);
    write('\nAnything else asks the server nothing and says so.', 'dim');
  },

  async ls(args) {
    const filter = args.join(' ').trim();

    if (!focus && place.kind === 'category') {
      const inCategory = index.filter((object) => categoryOf(object) === place.name);
      const shown = filter ? inCategory.filter((object) => matches(object.title, filter) || matches(object['@id'], filter)) : inCategory;
      write(`${place.name} · ${shown.length} object${shown.length === 1 ? '' : 's'}`, 'head');
      for (const object of shown.slice(0, 80)) {
        write(`  ${shortId(object['@id']).padEnd(32)} ${(object['@type'] || '').padEnd(10)} ${object.title || ''}`);
      }
      if (shown.length > 80) write(`  … ${shown.length - 80} more`, 'dim');
      write('\nuse <@id> · cd ..', 'dim');
      return;
    }

    if (focus) {
      const value = here();
      const at = path.length ? `${focus['@id']} › ${path.join('.')}` : focus['@id'];

      if (value === null || value === undefined || typeof value !== 'object') {
        printValue(value, 20);
        return;
      }

      const names = childrenOf(value);
      const shown = filter ? names.filter((name) => matches(name, filter)) : names;
      write(`${at} · ${shown.length} ${Array.isArray(value) ? 'item' : 'key'}${shown.length === 1 ? '' : 's'}`, 'head');
      for (const name of shown.slice(0, 100)) {
        const child = Array.isArray(value) ? value[Number(name)] : value[name];
        const nested = child !== null && typeof child === 'object' ? '  ›' : '';
        const privateMark = String(name).startsWith('_') ? ' (private)' : '';
        write(`  ${String(name).padEnd(24)} ${describe(child)}${nested}${privateMark}`);
      }
      if (shown.length > 100) write(`  … ${shown.length - 100} more`, 'dim');
      if (shown.length) write('\ncd <key> to go deeper · cat <key> to read · cd .. to go up', 'dim');
      return;
    }

    const objects = await space();
    if (filter) {
      const named = categoryNamed(filter);
      const inCategory = named ? objects.filter((object) => categoryOf(object) === named) : [];
      if (inCategory.length) {
        write(`${inCategory.length} objects in "${named}"`, 'head');
        for (const object of inCategory.slice(0, 80)) {
          write(`  ${shortId(object['@id']).padEnd(30)} ${(object['@type'] || '').padEnd(10)} ${object.title || ''}`);
        }
        if (inCategory.length > 80) write(`  … ${inCategory.length - 80} more`, 'dim');
        return;
      }
      const hits = objects.filter((object) =>
        matches(object['@id'], filter) || matches(object.title, filter) || matches(object['@type'], filter));
      write(`${hits.length} object${hits.length === 1 ? '' : 's'} matching "${filter}"`, 'head');
      for (const object of hits.slice(0, 60)) {
        write(`  ${shortId(object['@id']).padEnd(30)} ${(object['@type'] || '').padEnd(10)} ${object.title || ''}`);
      }
      if (hits.length > 60) write(`  … ${hits.length - 60} more`, 'dim');
      return;
    }

    const byCategory = new Map();
    for (const object of objects) {
      const key = categoryOf(object);
      byCategory.set(key, (byCategory.get(key) || 0) + 1);
    }
    const sorted = [...byCategory.entries()].sort((a, b) => b[1] - a[1]);
    write(`${objects.length} objects in ${sorted.length} categories`, 'head');
    for (const [category, count] of sorted) write(`  ${category.padEnd(24)} ${String(count).padStart(4)}`);
    write('\nls "<category>"  ·  use <@id>', 'dim');
  },

  async use(args) {
    const id = args.join(' ').trim();
    if (!id) return error('use <@id> — an object id, or part of one to find it');
    const object = await api(`/shell/object/${encodeURIComponent(id)}`);
    if (!focus && place.kind !== 'category') {
      place = { kind: 'category', name: categoryOf(object) };
    }
    focus = object;
    path = [];
    setPrompt();
    ok(`focused ${object['@id']}`);
    write(`  ${Object.keys(object).filter((k) => !k.startsWith('_')).length} fields · ls to see them`, 'dim');
  },

  async cd(args) {
    const target = args.join(' ').trim();
    if (!target || target === '/' || target === '~') {
      focus = null;
      place = { kind: 'space' };
      setPrompt();
      return ok('the space');
    }
    if (target === '..') {
      if (focus && path.length) {
        path.pop();
        setPrompt();
        return ok(path.length ? `back to ${path.join('.')}` : `back to ${focus['@id']}`);
      }
      if (focus && place.kind === 'category') {
        // leaving an object returns to the category it was found in
        focus = null;
        setPrompt();
        return ok(`back in ${place.name}`);
      }
      focus = null;
      place = { kind: 'space' };
      setPrompt();
      return ok('the space');
    }

    // inside an object, cd means a field of it
    if (focus) {
      const container = here();
      const names = childrenOf(container);
      const hit = names.find((name) => name.toLowerCase() === target.toLowerCase())
        || names.find((name) => name.toLowerCase().startsWith(target.toLowerCase()));
      if (!hit) {
        error(`no field "${target}" here`);
        if (target.startsWith('_')) {
          write('  private fields are stripped from a request made with a session; they need the API key', 'dim');
        }
        if (names.length) write(`  ${names.slice(0, 12).join(', ')}${names.length > 12 ? ', …' : ''}`, 'dim');
        return;
      }
      const child = Array.isArray(container) ? container[Number(hit)] : container[hit];
      if (child === null || typeof child !== 'object') {
        printValue(child, 20);
        return write(`  ${hit} is a value, not a structure — cat reads it`, 'dim');
      }
      path.push(hit);
      setPrompt();
      return ok(`in ${path.join('.')} · ${describe(child)}`);
    }

    await space();
    const category = categoryNamed(target);
    if (category) {
      focus = null;
      place = { kind: 'category', name: category };
      setPrompt();
      ok(`in ${category}`);
      const count = index.filter((object) => categoryOf(object) === category).length;
      write(`  ${count} objects — ls to see them, use <@id> to open one`, 'dim');
      return;
    }
    // not a category: an object id, which is what cd used to mean
    return commands.use([target]);
  },

  async cat(args) {
    if (!focus) return error('nothing in focus — use <@id> first');
    const [field, pipe, headFlag, count] = args;
    const limit = pipe === '|' && headFlag === 'head' ? Number(count) || 10 : 0;

    if (!field || field === 'id' || field === '@id') {
      printValue(here(), limit || 40);
      return;
    }

    // a dotted path reads deeper without moving: cat _private.hooks
    const steps = String(field).split('.').filter(Boolean);
    let container = here();
    for (const step of steps) {
      if (container === null || typeof container !== 'object' || !(step in container)) {
        const near = childrenOf(container).filter((name) => matches(name, step)).slice(0, 5);
        error(`no field "${step}" here`);
        if (near.length) write(`  did you mean: ${near.join(', ')}`, 'dim');
        return;
      }
      container = container[step];
    }
    printValue(container, limit);
  },

  async grep(args) {
    const typeFilter = args.find((arg) => arg.startsWith('--type='));
    const needle = args.filter((arg) => !arg.startsWith('--')).join(' ').trim();
    if (!needle) return error('grep <text> [--type=Document]');

    const objects = await space();
    const pool = typeFilter ? objects.filter((o) => o['@type'] === typeFilter.split('=')[1]) : objects;
    const hits = [];
    for (const object of pool) {
      for (const [field, value] of Object.entries(object)) {
        if (typeof value !== 'string') continue;
        const at = value.toLowerCase().indexOf(needle.toLowerCase());
        if (at === -1) continue;
        const from = Math.max(0, at - 40);
        hits.push({ id: object['@id'], type: object['@type'], field, excerpt: value.slice(from, at + needle.length + 40).replace(/\n/g, ' ') });
      }
    }
    write(`${hits.length} hit${hits.length === 1 ? '' : 's'} for "${needle}" in ${pool.length} objects`, 'head');
    for (const hit of hits.slice(0, 40)) {
      write(`  ${shortId(hit.id)}  ${hit.field}`);
      write(`    …${hit.excerpt}…`, 'dim');
    }
    if (hits.length > 40) write(`  … ${hits.length - 40} more`, 'dim');
  },

  async find(args) {
    const term = args.join(' ').trim();
    const at = term.indexOf('=');
    if (at === -1) return error('find <field>=<value>');
    const field = term.slice(0, at).trim();
    const value = term.slice(at + 1).trim().replace(/^["']|["']$/g, '');

    const objects = await space();
    const hits = objects.filter((object) => matches(object[field], value));
    write(`${hits.length} object${hits.length === 1 ? '' : 's'} with ${field} containing "${value}"`, 'head');
    for (const object of hits.slice(0, 60)) {
      write(`  ${shortId(object['@id']).padEnd(30)} ${(object['@type'] || '').padEnd(10)} ${object.title || ''}`);
    }
    if (hits.length > 60) write(`  … ${hits.length - 60} more`, 'dim');
  },

  async history(args) {
    const id = args.join(' ').trim() || focus?.['@id'];
    if (!id) return error('history [@id] — or focus an object first');
    const object = await api(`/shell/object/${encodeURIComponent(id)}`);
    write(`${object['@id']}`, 'head');
    write(`  version       ${object.version ?? '—'}`);
    write(`  lastModified  ${object.lastModified ?? '—'}`);
    write(`  created       ${object.created ?? '—'}`);
    write('');
    // /objects/<id>/history is the quote history of a market symbol, not this.
    write('  The space keeps the current version of an object, not a list of its earlier wordings.', 'dim');
    write('  Earlier states exist only in the nightly backup.', 'dim');
  },

  async get(args) {
    const path = args.join(' ').trim();
    if (!path) return error('get /objects?type=Document');
    const data = await api(path.startsWith('/') ? path : `/${path}`);
    write(JSON.stringify(data, null, 2).slice(0, 8000));
    const size = JSON.stringify(data).length;
    if (size > 8000) write(`… ${size - 8000} more characters — narrow the request`, 'dim');
  },

  async open(args) {
    const id = args.join(' ').trim() || focus?.['@id'];
    if (!id) return error('open <@id>');
    write(`${location.origin}/iris/?object=${encodeURIComponent(id)}`);
  },

  async key(args) {
    const token = args.join(' ').trim();
    if (!token) {
      return apiKey
        ? ok('a key is set for this session — `lock` forgets it')
        : write('key <token> — the API key from the server configuration (dev_api_key). It is held in this tab only.');
    }
    apiKey = token;
    // prove it before claiming it
    try {
      await api('/objects?limit=1&full=1');
      ok('key accepted — objects are now read in full, including _private');
      if (focus) {
        const id = focus['@id'];
        focus = await api(`/objects/${encodeURIComponent(id)}?full=1`);
        path = [];
        setPrompt();
        write('  the object in focus was reloaded in full', 'dim');
      }
    } catch (problem) {
      apiKey = '';
      error(`key refused: ${problem.message}`);
    }
  },

  async lock() {
    apiKey = '';
    ok('key forgotten — private fields are hidden again');
    if (focus) {
      const id = focus['@id'];
      focus = await api(`/objects/${encodeURIComponent(id)}`);
      path = [];
      setPrompt();
    }
  },

  async pwd() {
    if (focus) {
      const at = path.length ? `${focus['@id']}/${path.join('/')}` : focus['@id'];
      return write(`${at}   (in ${place.kind === 'category' ? place.name : 'the space'})`);
    }
    if (place.kind === 'category') return write(`${place.name}   (a category; cd .. for the space)`);
    write('/   the space');
  },

  async clear() {
    out.textContent = '';
  },
};

/* ---------------- dispatch ---------------- */

function parse(line) {
  // a pipe splits the value from its treatment: cat body | head -20; quotes keep a phrase together
  return line.trim().split('|').map((part) => part.trim()).filter(Boolean);
}

const unquote = (text) => text.replace(/^["']|["']$/g, '');

async function run(line) {
  const parts = parse(line);
  const [name, ...args] = (parts[0].match(/"[^"]*"|'[^']*'|\S+/g) || []).map(unquote);
  const command = commands[name];
  if (!command) {
    error(`command not found: ${name}`);
    write('  try help', 'dim');
    return;
  }
  try {
    await command(args.concat(parts.slice(1).flatMap((part) => ['|', ...part.split(/\s+/)])));
  } catch (problem) {
    error(problem.message);
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const line = input.value;
  if (!line.trim()) return;
  // a key must not be echoed into the transcript, where it would sit in the scrollback
  const shown = /^key\s+\S/.test(line.trim()) ? 'key ••••••••' : line;
  write(`${promptEl.textContent} ${shown}`, 'dim');
  if (!/^key\s/.test(line.trim())) commandHistory.push(line);
  historyAt = commandHistory.length;
  input.value = '';
  await run(line);
});

input.addEventListener('keydown', (event) => {
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    historyAt = Math.max(0, historyAt - 1);
    input.value = commandHistory[historyAt] || '';
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    historyAt = Math.min(commandHistory.length, historyAt + 1);
    input.value = commandHistory[historyAt] || '';
  }
  if (event.key === 'Tab') {
    event.preventDefault();
    const typed = input.value.split(/\s+/).pop();
    const options = input.value.includes(' ')
      ? [...(focus ? Object.keys(focus) : []), ...(index || []).map((o) => o['@id'])]
      : Object.keys(commands);
    const match = options.find((option) => option.startsWith(typed));
    if (match) input.value = input.value.replace(new RegExp(`${typed}$`), match);
  }
  if (event.key === 'l' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    commands.clear();
  }
});

/* ---------------- the opening ---------------- */

write('Shell — the space at once, one object in focus.', 'head');
write('Type help. Everything it shows comes from the server, at the session you are already in.', 'dim');
write('');
setPrompt();
input.focus();
