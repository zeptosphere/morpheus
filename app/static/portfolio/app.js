// Portfolio — one book, four views.
//
// Everything is read from the object space: accounts are Portfolio objects, holdings
// are Instrument objects, rates are ExchangeRate objects, markets are Index objects.
// Nothing is hardcoded, so a third broker is a matter of objects, not code.

const ACTOR = "urn:app:portfolio";
const nf = new Intl.NumberFormat("de-CH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf0 = new Intl.NumberFormat("de-CH", { maximumFractionDigits: 0 });
const nf4 = new Intl.NumberFormat("de-CH", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
const nfp = new Intl.NumberFormat("de-CH", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" });

const el = (id) => document.getElementById(id);
const state = { byId: {}, accounts: [], rates: {}, indices: [], total: 0, asOf: null, tab: "ibkr" };

try { state.tab = localStorage.getItem("portfolio.tab") || "ibkr"; } catch (e) {}

function money(value, currency) {
  if (value === null || value === undefined) return "—";
  const sign = value < 0 ? "−" : "";
  return sign + nf.format(Math.abs(value)) + (currency ? " " + currency : "");
}

function pct(value) {
  if (value === null || value === undefined) return "—";
  return nfp.format(value) + "%";
}

function when(iso) {
  if (!iso) return "never";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  // A date with no time is a date: the broker screen did not show the time, and inventing
  // midnight would print an hour that nobody observed.
  if (/^\d{4}-\d{2}-\d{2}$/.test(String(iso))) {
    return d.toLocaleDateString([], { day: "numeric", month: "short" });
  }
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function rateFor(currency, base) {
  if (!currency || currency === base) return 1;
  return state.rates[currency + base] || null;
}

function convert(value, currency, base) {
  const rate = rateFor(currency, base);
  if (rate === null) return null;
  return value * rate;
}

async function load() {
  let data;
  try {
    const res = await fetch("/objects", { credentials: "same-origin", cache: "no-store", headers: { "X-Actor": ACTOR } });
    if (res.status === 401) { location.href = "/login?next=/portfolio/"; return; }
    data = await res.json();
  } catch (err) {
    el("status").textContent = "cannot reach the space";
    return;
  }

  const all = data["@graph"] || [];
  state.byId = {};
  for (const obj of all) state.byId[obj["@id"]] = obj;

  state.rates = {};
  for (const obj of all) {
    if (obj["@type"] === "ExchangeRate" && obj.pair) state.rates[obj.pair] = obj.rate;
  }

  // America, then Europe, then Asia — the way a European reads a market page
  const rank = (region) => region === "United States" ? 0
    : ["Eurozone", "Germany", "France", "Netherlands", "Switzerland", "United Kingdom"].includes(region) ? 1 : 2;
  state.indices = all.filter((o) => o["@type"] === "Index")
    .sort((a, b) => (a.order || 99) - (b.order || 99)
      || rank(a.region) - rank(b.region)
      || (a.title || "").localeCompare(b.title || ""));

  state.accounts = all.filter((o) => o["@type"] === "Portfolio")
    .map((p) => ({
      obj: p,
      key: (p.account && p.account.broker) === "SwissQuote" ? "swissquote" : "ibkr",
      base: p.baseCurrency || "CHF",
      holdings: (p.members || []).map((id) => state.byId[id]).filter(Boolean),
    }));
  state.accounts.sort((a, b) => (b.obj.computedValue || 0) - (a.obj.computedValue || 0));

  const totalObj = all.find((o) => o["@type"] === "PortfolioTotal");
  state.total = totalObj && totalObj.computedValue
    ? totalObj.computedValue
    : state.accounts.reduce((sum, a) => sum + (a.obj.computedValue || 0), 0);
  state.asOf = (totalObj && totalObj.computedAt) || (state.accounts[0] && state.accounts[0].obj.computedAt) || null;
  // the book's own memory: one tick an hour, appended by the portfolio's onTick
  state.trail = (totalObj && totalObj.history) || [];

  render();
}

function render() {
  el("total").textContent = money(state.total, "CHF");
  const pnl = state.accounts.reduce((sum, a) => {
    const r = a.obj.reference || {};
    return sum + (r.unrealizedPnlChf || r.unrealizedPnl || 0);
  }, 0);

  const tabs = { ibkr: "IBKR", swissquote: "SwissQuote", rates: "rates", indices: "indices" };
  let trailNote = "";
  if (state.trail.length >= 2) {
    const first = state.trail[0];
    const last = state.trail[state.trail.length - 1];
    const delta = (last.value || 0) - (first.value || 0);
    if (Math.abs(delta) >= 1) {
      trailNote = " · " + (delta >= 0 ? "+" : "−") + nf.format(Math.abs(delta)) + " since " + when(first.at);
    }
  }

  el("total-sub").textContent = state.tab === "ibkr" || state.tab === "swissquote"
    ? "both accounts · " + (pnl ? "P&L " + money(pnl, "CHF") + " · " : "") + "as of " + when(state.asOf) + trailNote
    : tabs[state.tab] + " · as of " + when(state.asOf);

  for (const button of el("tabs").querySelectorAll("button")) {
    button.classList.toggle("on", button.dataset.tab === state.tab);
  }

  const host = el("accounts");
  host.textContent = "";

  if (state.tab === "rates") return renderRates(host);
  if (state.tab === "indices") return renderIndices(host);
  const account = state.accounts.find((a) => a.key === state.tab) || state.accounts[0];
  if (account) renderAccount(host, account);
  el("status").textContent = "updated " + when(state.asOf);
  el("count").textContent = account ? account.holdings.length + " holdings" : "";
}

function renderAccount(host, account) {
  const section = document.createElement("section");
  section.className = "account";

  const head = document.createElement("div");
  head.className = "account-head";
  const h2 = document.createElement("h2");
  h2.textContent = (account.obj.title || "").replace(" — positions and values", "");
  const amount = document.createElement("div");
  amount.className = "amount";
  amount.textContent = money(account.obj.computedValue, account.base);
  head.append(h2, amount);

  const meta = document.createElement("p");
  meta.className = "account-meta";
  const ref = account.obj.reference || {};
  const bits = [account.holdings.length + " holdings"];
  const pnl = ref.unrealizedPnlChf || ref.unrealizedPnl;
  if (pnl) bits.push("P&L " + money(pnl, "CHF"));
  if (ref.asOf) bits.push("as of " + when(ref.asOf));
  meta.textContent = bits.join(" · ");

  section.append(head, meta);

  const trailPoints = account.obj.history || [];
  const trailValues = trailPoints.map((p) => p.value);
  const trailHasShape = trailPoints.length >= 6 && Math.max(...trailValues) > Math.min(...trailValues);

  if (trailPoints.length >= 2) {
    const trail = document.createElement("div");
    trail.className = "trail";
    const heading = document.createElement("p");
    heading.className = "section-label";
    heading.textContent = "the book, hourly";
    trail.append(heading);
    // a flat line from four ticks teaches nothing; the caption says so until it has shape
    if (trailHasShape) {
      const canvas = document.createElement("div");
      canvas.className = "canvas";
      canvas.append(drawChart(trailPoints.map((p) => ({ t: new Date(p.at).getTime() / 1000, c: p.value }))));
      trail.append(canvas);
    }
    const note = document.createElement("p");
    note.className = "chart-note";
    const first = trailPoints[0];
    const last = trailPoints[trailPoints.length - 1];
    const delta = (last.value || 0) - (first.value || 0);
    note.textContent = trailPoints.length + " tick" + (trailPoints.length === 1 ? "" : "s") + " since " + when(first.at) +
      "  ·  " + (delta >= 0 ? "+" : "−") + nf.format(Math.abs(delta)) + " CHF" +
      (trailHasShape ? "" : "  ·  too few points to draw yet");
    trail.append(note);
    section.append(trail);
  }

  const list = document.createElement("ul");
  list.className = "holdings";

  const weightOf = (i) => convert(i.value || 0, i.currency, account.base) || 0;
  const sorted = account.holdings.slice().sort((a, b) => weightOf(b) - weightOf(a));
  const heaviest = sorted.reduce((m, i) => Math.max(m, weightOf(i)), 0) || 1;

  for (const inst of sorted) list.append(holdingRow(inst, account, heaviest));
  section.append(list);
  host.append(section);

  el("status").textContent = "updated " + when(state.asOf);
  el("count").textContent = account.holdings.length + " holdings";
}

function holdingRow(inst, account, heaviest) {
  const pos = inst.position || {};
  const valueChf = convert(inst.value || 0, inst.currency, account.base);

  const li = document.createElement("li");
  li.className = "holding";
  li.addEventListener("click", () => openSheet(inst, account));

  const tick = document.createElement("div");
  const t = document.createElement("span");
  t.className = "tick";
  t.textContent = inst.ticker || "—";
  const q = document.createElement("span");
  q.className = "qty";
  q.textContent = pos.quantity ? nf0.format(pos.quantity) : "";
  tick.append(t, q);

  const value = document.createElement("div");
  value.className = "value";
  value.textContent = money(valueChf, account.base);

  const name = document.createElement("div");
  name.className = "name";
  name.textContent = (inst.name || "").replace(/ UCITS ETF.*$/, "").replace(/ iShares| Vanguard| WisdomTree/, "");

  const chg = document.createElement("div");
  const pnlPct = pos.pnlPctChf !== undefined ? pos.pnlPctChf : pos.pnlPct;
  // a P&L in CHF is shown only when the broker states one; converting a local P&L at
  // today's rate would leave out the currency, which is part of the result
  const pnlChf = pos.pnlChf !== undefined ? pos.pnlChf : null;
  const pnlLocal = pos.pnlChf === undefined && pos.pnl !== undefined ? pos.pnl : null;
  chg.className = "chg " + (pnlPct > 0 ? "pos" : pnlPct < 0 ? "neg" : "");
  chg.textContent = (pnlPct === undefined || pnlPct === null ? "" : pct(pnlPct)) +
    (pnlChf !== null ? " · " + money(pnlChf, "CHF")
      : pnlLocal !== null ? " · " + money(pnlLocal, inst.currency) : "");

  const bar = document.createElement("div");
  bar.className = "bar";
  const fill = document.createElement("i");
  const relative = heaviest ? ((convert(inst.value || 0, inst.currency, account.base) || 0) / heaviest) * 100 : 0;
  fill.style.width = Math.min(100, Math.max(0, relative)).toFixed(1) + "%";
  bar.append(fill);

  li.append(tick, value, name, chg, bar);
  return li;
}

function renderRates(host) {
  const order = ["EURCHF", "USDCHF", "EURUSD"];
  const rates = Object.values(state.byId)
    .filter((o) => o["@type"] === "ExchangeRate")
    .sort((a, b) => order.indexOf(a.pair) - order.indexOf(b.pair));

  const list = document.createElement("ul");
  list.className = "holdings";

  for (const rate of rates) {
    const li = document.createElement("li");
    li.className = "holding plain";

    const left = document.createElement("div");
    left.className = "left";
    const pair = document.createElement("span");
    pair.className = "tick";
    pair.textContent = rate.base + "/" + rate.quote;
    const sub = document.createElement("span");
    sub.className = "under";
    sub.textContent = rate.title || "";
    left.append(pair, sub);

    const value = document.createElement("div");
    value.className = "value";
    value.textContent = rate.rate === null || rate.rate === undefined ? "—" : nf4.format(rate.rate);

    const chg = document.createElement("div");
    chg.className = "chg " + (rate.changePct > 0 ? "pos" : rate.changePct < 0 ? "neg" : "");
    chg.textContent = (rate.changePct === undefined || rate.changePct === null ? "" : pct(rate.changePct)) +
      (rate.previousClose ? " · prev " + nf4.format(rate.previousClose) : "") +
      (rate.at ? " · " + when(rate.at) : "");

    li.append(left, value, chg);
    li.addEventListener("click", () => openRateSheet(rate));
    list.append(li);
  }

  host.append(list);
  el("status").textContent = "updated " + when(rates[0] && rates[0].at);
  el("count").textContent = rates.length + " pairs";
}

function areaOf(region) {
  if (region === "United States") return "United States";
  if (["Japan", "Hong Kong"].includes(region)) return "Asia";
  return "Europe";
}

function renderIndices(host) {
  let group = null;
  let list = null;

  for (const index of state.indices) {
    const area = areaOf(index.region);
    if (area !== group) {
      group = area;
      const heading = document.createElement("p");
      heading.className = "account-meta group";
      heading.textContent = group;
      host.append(heading);
      list = document.createElement("ul");
      list.className = "holdings";
      host.append(list);
    }

    const li = document.createElement("li");
    li.className = "holding plain";

    const left = document.createElement("div");
    left.className = "left";
    const name = document.createElement("span");
    name.className = "tick";
    name.textContent = index.title;
    const sub = document.createElement("span");
    sub.className = "under";
    sub.textContent = (index.symbol || "") + (index.region ? " · " + index.region : "");
    left.append(name, sub);

    const value = document.createElement("div");
    value.className = "value";
    value.textContent = index.price === null || index.price === undefined
      ? "—" : new Intl.NumberFormat("de-CH", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(index.price);

    const chg = document.createElement("div");
    chg.className = "chg " + (index.changePct > 0 ? "pos" : index.changePct < 0 ? "neg" : "");
    chg.textContent = (index.changePct === undefined || index.changePct === null ? "" : pct(index.changePct)) +
      (index.previousClose ? " · prev " + new Intl.NumberFormat("de-CH", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(index.previousClose) : "");

    li.append(left, value, chg);
    li.addEventListener("click", () => openIndexSheet(index));
    list.append(li);
  }

  el("status").textContent = "updated " + when(state.indices[0] && state.indices[0].at);
  el("count").textContent = state.indices.length + " indices";
}


// ---------------------------------------------------------------- charts
//
// No library: a line, an area under it, and the numbers that matter. History comes
// from the object's own endpoint when the chart is opened, so nothing is stored to
// draw it.

const RANGES = [
  { key: "1d", range: "1d", interval: "5m", label: "1D" },
  { key: "5d", range: "5d", interval: "30m", label: "1W" },
  { key: "1mo", range: "1mo", interval: "1d", label: "1M" },
  { key: "6mo", range: "6mo", interval: "1d", label: "6M" },
  { key: "1y", range: "1y", interval: "1d", label: "1Y" },
  { key: "5y", range: "5y", interval: "1wk", label: "5Y" },
  { key: "max", range: "max", interval: "1mo", label: "Max" },
];

const historyCache = {};

async function loadHistory(id, range, interval) {
  const key = id + "|" + range + "|" + interval;
  if (historyCache[key]) return historyCache[key];
  const res = await fetch("/objects/" + encodeURIComponent(id) + "/history?range=" + range + "&interval=" + interval,
    { credentials: "same-origin", cache: "no-store", headers: { "X-Actor": ACTOR } });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.msg || "history is not available for this object");
  }
  const data = await res.json();
  historyCache[key] = data;
  return data;
}

function svgEl(name, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  return node;
}

function drawChart(points) {
  const w = 300, h = 96, pad = 3;
  const values = points.map((p) => p.c);
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) { min -= 0.5; max += 0.5; }
  const t0 = points[0].t;
  const t1 = points[points.length - 1].t;
  const x = (t) => (t1 === t0 ? 0 : ((t - t0) / (t1 - t0)) * w);
  const y = (v) => h - pad - ((v - min) / (max - min)) * (h - pad * 2);

  let line = "";
  points.forEach((p, i) => {
    line += (i ? "L" : "M") + x(p.t).toFixed(2) + "," + y(p.c).toFixed(2);
  });

  const svg = svgEl("svg", { viewBox: "0 0 " + w + " " + h, class: "chart", preserveAspectRatio: "none" });
  svg.append(svgEl("path", { d: line + "L" + w + "," + h + "L0," + h + "Z", class: "area" }));
  svg.append(svgEl("path", { d: line, class: "line" }));
  svg.append(svgEl("line", { x1: 0, y1: y(values[0]).toFixed(2), x2: w, y2: y(values[0]).toFixed(2), class: "base" }));
  svg.append(svgEl("circle", { cx: x(t1).toFixed(2), cy: y(values[values.length - 1]).toFixed(2), r: 2.2, class: "tip" }));
  return svg;
}

function chartBlock(container, id, digits) {
  const block = document.createElement("div");
  block.className = "chartblock";

  const buttons = document.createElement("div");
  buttons.className = "ranges";
  const canvas = document.createElement("div");
  canvas.className = "canvas";
  const summary = document.createElement("p");
  summary.className = "chart-note";

  let active = "1y";
  const fmt = digits === 4 ? nf4 : nf;      // an exchange rate at two decimals is unreadable

  async function show(key) {
    active = key;
    for (const button of buttons.querySelectorAll("button")) {
      button.classList.toggle("on", button.dataset.key === key);
    }
    canvas.textContent = "";
    summary.textContent = "…";
    const spec = RANGES.find((r) => r.key === key) || RANGES[4];
    try {
      const data = await loadHistory(id, spec.range, spec.interval);
      const points = (data.points || []).filter((p) => p.c !== null);
      if (points.length < 2) {
        summary.textContent = "no series for this listing — " + points.length + " point(s) in " + key;
        return;
      }
      canvas.append(drawChart(points));
      const first = points[0].c;
      const last = points[points.length - 1].c;
      const delta = ((last - first) / first) * 100;
      const lows = points.map((p) => p.c);
      const day = (t) => new Date(t * 1000).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "2-digit" });
      summary.textContent = day(points[0].t) + " → " + day(points[points.length - 1].t) + "  ·  " +
        fmt.format(first) + " → " + fmt.format(last) + "  (" +
        (delta >= 0 ? "+" : "−") + Math.abs(delta).toFixed(2) + "%)  ·  low " +
        fmt.format(Math.min(...lows)) + "  high " + fmt.format(Math.max(...lows)) +
        "  ·  " + points.length + " points" + (data.cached ? " · cached" : "");
    } catch (err) {
      summary.textContent = err.message;
    }
  }

  for (const spec of RANGES) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.key = spec.key;
    button.textContent = spec.label;
    button.addEventListener("click", () => show(spec.key));
    buttons.append(button);
  }

  block.append(buttons, canvas, summary);
  container.append(block);
  show(active);
  return block;
}

function fact(dl, term, value) {
  if (value === undefined || value === null || value === "") return;
  const dt = document.createElement("dt");
  dt.textContent = term;
  const dd = document.createElement("dd");
  dd.textContent = value;
  dl.append(dt, dd);
}

function openSimpleSheet(obj, title, subtitle, facts, digits) {
  const body = el("sheet-body");
  body.textContent = "";

  const h = document.createElement("h3");
  h.textContent = title;
  const sub = document.createElement("p");
  sub.className = "sub2";
  sub.textContent = subtitle;
  body.append(h, sub);

  chartBlock(body, obj["@id"], digits);

  const dl = document.createElement("dl");
  dl.className = "facts";
  for (const [term, value] of facts) fact(dl, term, value);
  body.append(dl);

  el("sheet").hidden = false;
}

function openRateSheet(rate) {
  openSimpleSheet(
    rate,
    rate.base + "/" + rate.quote,
    rate.title || "",
    [
      ["rate", rate.rate === null || rate.rate === undefined ? null : nf4.format(rate.rate)],
      ["previous close", rate.previousClose ? nf4.format(rate.previousClose) : null],
      ["change", rate.changePct === undefined || rate.changePct === null ? null : pct(rate.changePct)],
      ["updated", rate.at ? when(rate.at) : null],
    ],
    4
  );
}

function openIndexSheet(index) {
  openSimpleSheet(
    index,
    index.title,
    [index.region, index.symbol, index.currency].filter(Boolean).join(" · "),
    [
      ["last", index.price === null || index.price === undefined ? null : nf.format(index.price)],
      ["previous close", index.previousClose ? nf.format(index.previousClose) : null],
      ["change", index.change === undefined || index.change === null ? null : money(index.change)],
      ["change %", index.changePct === undefined || index.changePct === null ? null : pct(index.changePct)],
      ["updated", index.at ? when(index.at) : null],
    ],
    2
  );
}

function openSheet(inst, account) {
  const pos = inst.position || {};
  const fund = inst.fund || {};
  const snap = inst.marketSnapshot || {};
  const body = el("sheet-body");
  body.textContent = "";

  const h = document.createElement("h3");
  h.textContent = inst.ticker + " — " + (inst.name || "");
  const sub = document.createElement("p");
  sub.className = "sub2";
  sub.textContent = [inst.exchange, inst.isin, inst.currency].filter(Boolean).join(" · ");
  body.append(h, sub);
  chartBlock(body, inst["@id"]);      // the shape first, the facts underneath

  const dl = document.createElement("dl");
  dl.className = "facts";
  fact(dl, "quantity", pos.quantity ? nf0.format(pos.quantity) + (pos.quantityBasis && pos.quantityBasis !== "exact" ? " (" + pos.quantityBasis + ")" : "") : null);
  fact(dl, "price", inst.price ? nf.format(inst.price) + " " + (inst.currency || "") : null);
  fact(dl, "value", money(inst.value, inst.currency) + "  →  " + money(convert(inst.value || 0, inst.currency, account.base), account.base));
  fact(dl, "average cost", pos.unitCost ? nf.format(pos.unitCost) : null);
  fact(dl, "cost basis", pos.costBasis ? money(pos.costBasis, pos.costBasisCurrency || inst.currency) : null);
  fact(dl, "P&L", pos.pnl !== undefined ? money(pos.pnl, inst.currency) + (pos.pnlPct !== undefined ? "  (" + pct(pos.pnlPct) + ")" : "") : null);
  fact(dl, "P&L in CHF", pos.pnlChf !== undefined ? money(pos.pnlChf, "CHF") + (pos.pnlPctChf !== undefined ? "  (" + pct(pos.pnlPctChf) + ")" : "") : "not stated per holding");
  fact(dl, "share of book", state.total ? pct(((convert(inst.value || 0, inst.currency, "CHF") || 0) / state.total) * 100) : null);
  fact(dl, "52 weeks", snap.low52w ? nf.format(snap.low52w) + " – " + nf.format(snap.high52w) : null);
  fact(dl, "day", snap.dayLow ? nf.format(snap.dayLow) + " – " + nf.format(snap.dayHigh) : null);
  fact(dl, "TER", fund.totalExpenseRatio !== undefined ? fund.totalExpenseRatio + "%" : null);
  fact(dl, "benchmark", fund.benchmark);
  fact(dl, "replication", fund.replication);
  fact(dl, "dividends", fund.dividendTreatment);
  fact(dl, "domicile", fund.domicile);
  fact(dl, "issued", fund.issueDate);
  fact(dl, "quoted", inst.priceAt ? when(inst.priceAt) : null);
  body.append(dl);

  const note = document.createElement("p");
  note.className = "note";
  const bits = [];
  bits.push("Price from the hourly check; figures from " + (inst.account === "ibkr" ? "IBKR" : "SwissQuote") + " are as of " + when(pos.asOf) + ".");
  if (inst.venueNote) bits.push(inst.venueNote);
  if (inst.nameUnverified) bits.push(inst.nameUnverified);
  if ((inst.detailsIncomplete || []).length) bits.push("Fund facts still to come: " + inst.detailsIncomplete.join(", ") + ".");
  note.textContent = bits.join(" ");
  body.append(note);

  el("sheet").hidden = false;
}

function setTab(tab) {
  state.tab = tab;
  try { localStorage.setItem("portfolio.tab", tab); } catch (e) {}
  el("sheet").hidden = true;
  render();
}

el("tabs").addEventListener("click", (e) => {
  const button = e.target.closest("button[data-tab]");
  if (button) setTab(button.dataset.tab);
});
el("sheet-close").addEventListener("click", () => { el("sheet").hidden = true; });
el("sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") el("sheet").hidden = true; });
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });

load();
setInterval(load, 600000);
