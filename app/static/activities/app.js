// Nearby — a form in front of the research object.
//
// Ask: POST the object's `ask` hook and return at once. Then poll the object until
// its status settles, and draw what it holds. Every result gets a Google link built
// from its own title and place, so a claim can be checked against the wider web when
// the object returned no URL of its own.

const el = (id) => document.getElementById(id);
const ACTOR = "apps/nearby";
const OBJECT = "activities/search";

function googleUrl(text) {
  return "https://www.google.com/search?q=" + encodeURIComponent(text);
}

function checkedLink(url, query) {
  const u = String(url || "").trim();
  if (!u) return "";
  return "/activities-api/go?url=" + encodeURIComponent(u) + "&q=" + encodeURIComponent(query || "");
}

function setState(text, kind) {
  const s = el("state");
  s.textContent = text;
  s.className = "hint" + (kind ? " " + kind : "");
}

async function ask(payload) {
  const res = await fetch("/objects/" + OBJECT + "/hooks/ask", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Actor": ACTOR },
    body: JSON.stringify(payload),
  });
  if (res.status === 401) { location.href = "/login?next=/activities/"; throw new Error("signed out"); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok || body.error) throw new Error(body.error || ("the object refused: " + res.status));
  return body;
}

async function read() {
  const res = await fetch("/objects/" + OBJECT, { credentials: "same-origin", cache: "no-store", headers: { "X-Actor": ACTOR } });
  if (!res.ok) throw new Error("cannot read the object: " + res.status);
  return res.json();
}

async function poll(limitSeconds) {
  const started = Date.now();
  while ((Date.now() - started) / 1000 < limitSeconds) {
    const obj = await read();
    if (obj.status === "done") return obj;
    if (obj.status === "failed") throw new Error(obj.error || "the research failed");
    const waited = Math.round((Date.now() - started) / 1000);
    setState("status: " + (obj.status || "?") + " · " + waited + " s — DeepSeek is searching…");
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error("no answer yet — it may still be working; press research again to reload");
}


// ---------------------------------------------------------------- saving a result
//
// A saved result becomes a Note, tagged "activities", so it appears in the notes app
// as well as here. The slug is derived from the result itself: saving the same event
// twice updates one object instead of making two.

function slugify(text) {
  return String(text || "")
    .toLowerCase()
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40) || "activity";
}

function hashOf(text) {
  let h = 5381;
  for (let i = 0; i < text.length; i++) h = ((h * 33) ^ text.charCodeAt(i)) >>> 0;
  return h.toString(16).padStart(6, "0").slice(-6);
}

function noteBody(item, request) {
  const lines = [];
  const whenHasIso = item.whenISO && String(item.when || "").indexOf(item.whenISO) >= 0;
  if (item.when) lines.push("**When** — " + item.when + (item.whenISO && !whenHasIso ? " (until " + item.whenISO + ")" : ""));
  if (item.where) lines.push("**Where** — " + item.where);
  if (item.kind) lines.push("**Kind** — " + item.kind);
  if (item.note) lines.push("", item.note);
  if (item.url) lines.push("", "[" + (item.url.replace(/^https?:\/\//, "").split("/")[0]) + "](" + item.url + ")");
  lines.push("", "Found by the research object: " + (request.topic || "") + " near " +
    (request.location || "") + " (" + (request.radiusKm || "?") + " km), asked " +
    (request.askedAt || "").slice(0, 16) + ".");
  return lines.join("\n");
}

async function saveResult(item, request, button) {
  button.disabled = true;
  button.textContent = "saving…";
  const slug = "notes/activity-" + slugify(item.title) + "-" + hashOf([item.title, item.when, item.where].join("|"));
  const body = {
    "@context": "https://sodea.org/context/1",
    "@type": "Note",
    slug: slug,
    title: item.title || "Activity",
    body: noteBody(item, request || {}),
    format: "markdown",
    tags: ["activities"],
    when: item.when || null,
    whenISO: item.whenISO || null,
    where: item.where || null,
    source: {
      app: "Nearby",
      url: item.url || null,
      query: { topic: (request || {}).topic, location: (request || {}).location, radiusKm: (request || {}).radiusKm },
      foundAt: (request || {}).askedAt || null,
    },
    savedAt: new Date().toISOString(),
  };
  try {
    const res = await fetch("/objects/" + slug, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/ld+json", "X-Actor": ACTOR },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error("save failed: " + res.status);
    button.textContent = "saved";
    button.classList.add("saved");
    loadSaved();
  } catch (err) {
    button.textContent = "save failed";
    button.disabled = false;
  }
}

async function findOrCreatePlace(item, request) {
  const where = String(item.where || "").trim();
  if (!where) return null;
  try {
    const res = await fetch("/objects?type=Place", { credentials: "same-origin", cache: "no-store", headers: { "X-Actor": ACTOR } });
    if (res.ok) {
      const data = await res.json();
      const hit = (data["@graph"] || []).find((p) => String(p.name || "").trim().toLowerCase() === where.toLowerCase());
      if (hit && hit["@id"]) return hit["@id"];
    }
  } catch (_) { /* fall through to creating one */ }
  const slug = "horizon/place/" + slugify(where) + "-" + hashOf(where);
  const body = {
    "@context": "https://sodea.org/context/1",
    "@type": "Place",
    slug,
    name: where,
    address: where,
    source: { app: "Nearby", query: { topic: (request || {}).topic, location: (request || {}).location } },
  };
  const res = await fetch("/objects/" + slug, {
    method: "PUT",
    credentials: "same-origin",
    headers: { "Content-Type": "application/ld+json", "X-Actor": ACTOR },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error("place save failed: " + res.status);
  const saved = await res.json().catch(() => ({}));
  return saved["@id"] || slug;
}

async function addToHorizon(item, request, button) {
  if (button) { button.disabled = true; button.textContent = "adding…"; }
  try {
    const placeId = await findOrCreatePlace(item, request);
    const slug = "horizon/possibility/" + slugify(item.title) + "-" +
      hashOf([item.title, item.when, item.where].join("|"));
    const iso = String(item.whenISO || "");
    const dateMatch = iso.match(/^\d{4}-\d{2}-\d{2}/);
    const askedAt = (request || {}).askedAt || "";
    const sourceLine = "From Nearby: " + ((request || {}).topic || "activity") + " near " +
      ((request || {}).location || "?") + (((request || {}).radiusKm) ? " (" + request.radiusKm + " km)" : "") +
      (askedAt ? ", asked " + askedAt.slice(0, 16) : "") + ".";
    const body = {
      "@context": "https://sodea.org/context/1",
      "@type": "Possibility",
      slug,
      title: item.title || "Activity",
      description: item.note || [item.kind, item.where].filter(Boolean).join(" · ") || "An activity from Nearby.",
      status: "saved",
      sourceUrl: item.url || null,
      openingHours: item.when || null,
      kind: item.kind || null,
      note: sourceLine,
      source: {
        app: "Nearby",
        url: item.url || null,
        query: { topic: (request || {}).topic, location: (request || {}).location, radiusKm: (request || {}).radiusKm },
        foundAt: askedAt || null,
      },
      savedAt: new Date().toISOString(),
    };
    if (placeId) body.place = placeId;
    if (dateMatch) { body.validFrom = dateMatch[0]; body.validTo = dateMatch[0]; }
    const res = await fetch("/objects/" + slug, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/ld+json", "X-Actor": ACTOR },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error("Horizon save failed: " + res.status);
    if (button) {
      button.textContent = "in Horizon ✓";
      button.classList.add("added");
      button.disabled = false;
      button.title = "Saved as a Horizon possibility";
    }
    return slug;
  } catch (err) {
    if (button) {
      button.textContent = "could not add";
      button.disabled = false;
      button.title = err.message || String(err);
    }
    throw err;
  }
}

async function loadSaved() {
  try {
    const res = await fetch("/objects?tag=activities", { credentials: "same-origin", cache: "no-store", headers: { "X-Actor": ACTOR } });
    const data = await res.json();
    const notes = (data["@graph"] || []).filter((o) => o["@type"] === "Note")
      .sort((a, b) => String(b.savedAt || b.lastModified || "").localeCompare(String(a.savedAt || a.lastModified || "")));
    const list = el("saved");
    list.textContent = "";
    el("savedcount").textContent = notes.length ? notes.length : "";
    el("savedempty").hidden = notes.length > 0;

    for (const note of notes) {
      const li = document.createElement("li");
      li.className = "result saved-item";

      const h = document.createElement("h2");
      h.textContent = note.title || "(untitled)";
      li.append(h);

      const when = document.createElement("p");
      when.className = "when";
      when.textContent = [note.whenISO || note.when, note.where].filter(Boolean).join("  ·  ");
      li.append(when);

      const links = document.createElement("p");
      links.className = "links";
      const g = document.createElement("a");
      g.href = googleUrl([note.title, note.where].filter(Boolean).join(" "));
      g.target = "_blank";
      g.rel = "noopener noreferrer";
      g.textContent = "Google";
      g.className = "g";
      links.append(g);
      if (note.source && note.source.url) {
        const a = document.createElement("a");
        a.href = checkedLink(note.source.url, [note.title, note.where].filter(Boolean).join(" "));
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = "the page";
        a.title = "Opens the page, or a Google search if the page is gone";
        links.append(a);
      }
      const open = document.createElement("span");
      open.className = "slug";
      open.textContent = note.slug || "";
      links.append(open);
      li.append(links);

      list.append(li);
    }
  } catch (err) {
    /* the saved list is not worth an error banner */
  }
}

function render(obj) {
  lastObject = obj;
  const results = el("results");
  results.textContent = "";

  const request = obj.request || {};
  const items = obj.results || [];

  el("resultbar").hidden = false;
  el("resultlabel").textContent = (request.topic || "results") + " · near " + (request.location || "?") +
    " · " + (request.radiusKm || "?") + " km · " + items.length + " found";
  el("googleall").href = googleUrl((request.topic || "") + " " + (request.location || ""));

  for (const item of items) {
    const li = document.createElement("li");
    li.className = "result";

    const h = document.createElement("h2");
    h.textContent = item.title || "(untitled)";
    li.append(h);

    const when = document.createElement("p");
    when.className = "when";
    when.textContent = [item.whenISO ? item.whenISO : item.when, item.kind].filter(Boolean).join("  ·  ");
    li.append(when);

    if (item.where) {
      const where = document.createElement("p");
      where.className = "where";
      where.textContent = item.where;
      li.append(where);
    }

    if (item.note) {
      const note = document.createElement("p");
      note.className = "note";
      note.textContent = item.note;
      li.append(note);
    }

    const links = document.createElement("p");
    links.className = "links";
    if (item.url) {
      const a = document.createElement("a");
      const q = [item.title, item.where, item.when].filter(Boolean).join(" ");
      a.href = checkedLink(item.url, q);
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "open the page";
      a.title = "Opens the page, or a Google search if the page is gone";
      links.append(a);
    }
    const g = document.createElement("a");
    g.href = googleUrl([item.title, item.where, item.when].filter(Boolean).join(" "));
    g.target = "_blank";
    g.rel = "noopener noreferrer";
    g.textContent = "Google";
    g.className = "g";
    links.append(g);
    li.append(links);

    const actions = document.createElement("p");
    actions.className = "actions";
    const save = document.createElement("button");
    save.type = "button";
    save.className = "save";
    save.textContent = "save as note";
    save.addEventListener("click", () => saveResult(item, obj.request || {}, save));
    actions.append(save);
    const hz = document.createElement("button");
    hz.type = "button";
    hz.className = "horizon";
    hz.textContent = "to Horizon";
    hz.title = "Add this activity to the Possibilities list in Horizon";
    hz.addEventListener("click", () => { addToHorizon(item, obj.request || {}, hz).catch(() => {}); });
    actions.append(hz);
    li.append(actions);

    if (item.dateUnverified) {
      const flag = document.createElement("p");
      flag.className = "flag";
      flag.textContent = "no date in the source — check before going";
      li.append(flag);
    }

    results.append(li);
  }

  const dropped = obj.droppedPast || [];
  const usage = obj.usage || {};
  el("foot").textContent = "object: " + OBJECT +
    (usage.totalTokens ? " · " + usage.totalTokens + " tokens · " + usage.model : "") +
    (dropped.length ? " · " + dropped.length + " past event(s) dropped" : "");
}


// ---------------------------------------------------------------- the map
//
// The object returns places as text, not coordinates, so they are geocoded with
// OpenStreetMap's Nominatim — one at a time, a second apart, as its usage policy
// asks — and cached in the browser so reopening the map costs nothing. Tiles come
// from OpenStreetMap too; if either is unreachable the list still stands underneath.

const GEO_CACHE_KEY = "nearby.geo.v1";
let mapInstance = null;
const markersLayer = [];

function geoCache() {
  try { return JSON.parse(localStorage.getItem(GEO_CACHE_KEY) || "{}"); } catch (e) { return {}; }
}

function rememberGeo(key, value) {
  try {
    const cache = geoCache();
    cache[key] = value;
    localStorage.setItem(GEO_CACHE_KEY, JSON.stringify(cache));
  } catch (e) {}
}

async function geocode(query) {
  const cache = geoCache();
  if (cache[query]) return cache[query];
  const url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + encodeURIComponent(query);
  const res = await fetch(url, { headers: { "Accept": "application/json" } });
  if (!res.ok) throw new Error("geocoder answered " + res.status);
  const list = await res.json();
  if (!list.length) { rememberGeo(query, null); return null; }
  const hit = { lat: Number(list[0].lat), lon: Number(list[0].lon), label: list[0].display_name };
  rememberGeo(query, hit);
  return hit;
}

async function buildMap(obj) {
  const state = el("mapstate");
  const unplaced = el("unplaced");
  unplaced.textContent = "";
  if (mapInstance) { mapInstance.remove(); mapInstance = null; }

  if (typeof L === "undefined") {
    state.textContent = "the map library could not be loaded — no network to unpkg.com";
    return;
  }

  const items = (obj.results || []).filter((r) => r.where);
  if (!items.length) { state.textContent = "no results with a place to put on a map"; return; }

  mapInstance = L.map("map", { zoomControl: true, scrollWheelZoom: false })
    .setView([20, 0], 2);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "© OpenStreetMap contributors",
  }).addTo(mapInstance);

  const bounds = [];
  let done = 0, placed = 0, approximate = 0, failed = 0;

  for (const item of items) {
    // A gallery's street address is often absent from OpenStreetMap while its
    // district is present. Try the exact thing, then the street, then the town —
    // and say which one we settled for.
    const town = ((obj.request || {}).location || "").trim();
    const parts = String(item.where || "").split(",").map((x) => x.trim()).filter(Boolean);

    // "Van Gogh Museum, Amsterdam" plus the town "Amsterdam" must not become
    // "… Amsterdam, Amsterdam": Nominatim answers that with nothing at all.
    function joined(list) {
      const seen = [];
      for (const piece of list) {
        if (!piece) continue;
        if (seen.some((x) => x.toLowerCase() === piece.toLowerCase())) continue;
        seen.push(piece);
      }
      return seen.join(", ");
    }

    const full = joined(parts.concat([town]));
    const street = joined(parts.slice(0, 2).concat([town]));
    // a gallery is rarely in OSM; its street usually is. Dropping the first segment
    // (the venue's name) turns "Gwen Park, Koninginneweg 245" into an address.
    const address = parts.length > 1 ? joined(parts.slice(1).concat([town])) : "";

    const attempts = [];
    if (full) attempts.push({ q: full, how: "exact" });
    if (street && street !== full) attempts.push({ q: street, how: "street" });
    if (address && address !== full && address !== street) attempts.push({ q: address, how: "address" });
    if (town && town !== full && town !== street && town !== address) attempts.push({ q: town, how: "town" });

    state.textContent = "placing " + (done + 1) + " of " + items.length + " …";
    let hit = null;
    let how = null;
    for (const attempt of attempts) {
      try {
        const found = await geocode(attempt.q);
        if (found) { hit = found; how = attempt.how; break; }
      } catch (err) {
        state.textContent = "geocoder said: " + err.message;
      }
      await new Promise((r) => setTimeout(r, 1100));
    }
    done += 1;

    if (!hit) {
      failed += 1;
      const li = document.createElement("li");
      li.className = "result unplaced-item";
      const h = document.createElement("h2");
      h.textContent = item.title || "(untitled)";
      const where = document.createElement("p");
      where.className = "where";
      where.textContent = (item.where || "") + " — no coordinates found (tried the address, the street, and " +
        (town || "the town") + ")";
      li.append(h, where);
      unplaced.append(li);
      continue;
    }

    placed += 1;
    if (how !== "exact") {
      approximate += 1;
      const approx = document.createElement("li");
      approx.className = "result approx-item";
      const h = document.createElement("h2");
      h.textContent = (item.title || "(untitled)") + "  ·  placed at " + how + " level";
      const w = document.createElement("p");
      w.className = "where";
      w.textContent = (item.where || "") + " → " + (hit.label || "");
      approx.append(h, w);
      unplaced.append(approx);
    }
    bounds.push([hit.lat, hit.lon]);
    const marker = L.marker([hit.lat, hit.lon]).addTo(mapInstance);
    const when = item.whenISO || item.when || "";
    marker.bindPopup(
      "<strong>" + escapeHtml(item.title || "") + "</strong><br>" +
      escapeHtml(when) + "<br>" + escapeHtml(item.where || "") +
      (item.url ? '<br><a target="_blank" rel="noopener noreferrer" href="' + escapeHtml(item.url) + '">the page</a>' : "")
    );
    markersLayer.push(marker);

    if (done < items.length) await new Promise((r) => setTimeout(r, 1100));
  }

  if (bounds.length === 1) {
    mapInstance.setView(bounds[0], 14);
  } else if (bounds.length > 1) {
    mapInstance.fitBounds(bounds, { padding: [30, 30], maxZoom: 15 });
  }

  state.textContent = placed + " of " + items.length + " on the map" +
    (approximate ? " · " + approximate + " placed approximately" : "") +
    (failed ? " · " + failed + " could not be found" : "");
}

function escapeHtml(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

let lastObject = null;

function showTab(tab) {
  for (const b of el("tabs").querySelectorAll("button")) b.classList.toggle("on", b.dataset.tab === tab);
  el("view-search").hidden = tab !== "search";
  el("view-map").hidden = tab !== "map";
  el("view-saved").hidden = tab !== "saved";
  if (tab === "saved") loadSaved();
  if (tab === "map") {
    if (lastObject) buildMap(lastObject);
    else el("mapstate").textContent = "nothing researched yet — search first";
  }
}

el("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-tab]");
  if (b) showTab(b.dataset.tab);
});

el("ask").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = el("go");
  button.disabled = true;
  el("results").textContent = "";
  el("resultbar").hidden = true;
  setState("asking…");

  const payload = {
    location: el("f-location").value.trim(),
    radiusKm: Number(el("f-radius").value) || 25,
    topic: el("f-topic").value.trim(),
    maxResults: Number(el("f-max").value) || 12,
  };

  try {
    localStorage.setItem("nearby.last", JSON.stringify(payload));
    const queued = await ask(payload);
    setState("queued at " + (queued.askedAt || "").slice(11, 19) + " — DeepSeek is searching…");
    const obj = await poll(180);
    render(obj);
    setState("done · " + (obj.resultCount || 0) + " results");
  } catch (err) {
    setState(err.message, "bad");
  } finally {
    button.disabled = false;
  }
});

// remember the last question, and show whatever the object holds right now
try {
  const last = JSON.parse(localStorage.getItem("nearby.last") || "null");
  if (last) {
    el("f-location").value = last.location || "";
    el("f-radius").value = last.radiusKm || 30;
    el("f-topic").value = last.topic || "";
    el("f-max").value = last.maxResults || 12;
  }
} catch (e) {}

loadSaved();

read().then((obj) => {
  lastObject = obj;
  if ((obj.results || []).length) {
    render(obj);
    setState("showing the last answer · " + (obj.researchedAt || "").slice(0, 16));
  }
}).catch(() => {});
