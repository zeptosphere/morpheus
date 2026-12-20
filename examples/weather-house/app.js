'use strict';

// Fixed identities of the live Weather House ecosystem (see weather-house.json).
const IDS = {
  weather: 'urn:uuid:2e52dfca-526c-421e-af62-7914e64a01cd',
  house: 'urn:uuid:4dc6b515-03f7-449f-94b2-6c3c4ad210b2',
  couple: 'urn:uuid:46bfc34e-43cb-4456-b535-7bbea208dd81',
};
if (window.WEATHER_HOUSE_IDS) Object.assign(IDS, window.WEATHER_HOUSE_IDS);
const PLACES = [
  { key: 'divonne', label: 'Divonne-les-Bains', lat: 46.3571, lon: 6.13494, tz: 'Europe/Paris' },
  { key: 'namur', label: 'Namur', lat: 50.4669, lon: 4.86746, tz: 'Europe/Brussels' },
  { key: 'tannay', label: 'Tannay', lat: 46.30876, lon: 6.17732, tz: 'Europe/Zurich' },
  { key: 'london', label: 'London', lat: 51.50853, lon: -0.12574, tz: 'Europe/London' },
  { key: 'amsterdam', label: 'Amsterdam', lat: 52.37403, lon: 4.88969, tz: 'Europe/Amsterdam' },
  { key: 'saint-jean-cap-ferrat', label: 'Saint-Jean-Cap-Ferrat', lat: 43.68843, lon: 7.33361, tz: 'Europe/Paris' },
  { key: 'puerto-pollensa', label: 'Puerto Pollensa', lat: 39.9075, lon: 3.0814, tz: 'Europe/Madrid' },
  { key: 'sevilla', label: 'Sevilla', lat: 37.38283, lon: -5.97317, tz: 'Europe/Madrid' },
  { key: 'bangkok', label: 'Bangkok', lat: 13.75398, lon: 100.50144, tz: 'Asia/Bangkok' },
];
const POLL_MS = 2000;
const SCENE = {
  rain: ['Rain', 'Drizzle', 'Rain showers', 'Thunderstorm'],
  snow: ['Snow', 'Snow showers'],
};
const state = { weather: null, house: null, couple: null, lastSecond: null, locationBusy: false, phase: 'day', scenePlace: null };
const $ = (id) => document.getElementById(id);

function fmtClock(d) {
  const p = (n) => String(n).padStart(2, '0');
  return {
    h1: p(d.getHours())[0], h2: p(d.getHours())[1],
    m1: p(d.getMinutes())[0], m2: p(d.getMinutes())[1],
    s1: p(d.getSeconds())[0], s2: p(d.getSeconds())[1],
  };
}

function setText(id, value) {
  const el = $(id);
  if (el) el.textContent = value === null || value === undefined ? '—' : String(value);
}

function tickClock() {
  const now = new Date();
  const dateEl = $('date-line');
  if (dateEl) {
    dateEl.textContent = now.toLocaleDateString('en-GB', {
      weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
    });
  }
  const timeEl = $('local-time');
  if (timeEl) timeEl.textContent = placeClock(currentPlaceKey());

  const hour = placeHour(currentPlaceKey());
  let phase = 'night';
  if (hour >= 5 && hour < 7.5) phase = 'dawn';
  else if (hour >= 7.5 && hour < 17) phase = 'day';
  else if (hour >= 17 && hour < 20) phase = 'dusk';
  for (const p of ['dawn', 'day', 'dusk', 'night']) document.body.classList.toggle('phase-' + p, p === phase);
  state.phase = phase;
  applyPlacePalette(phase);
  let x, y;
  if (phase === 'night') {
    const t = (hour >= 20 ? hour - 20 : hour + 4) / 12;
    x = 18 + Math.max(0, Math.min(1, t)) * 64;
    y = 24 - Math.sin(Math.max(0, Math.min(1, t)) * Math.PI) * 12;
  } else {
    const start = phase === 'dawn' ? 5 : 7.5;
    const end = phase === 'dawn' ? 7.5 : phase === 'dusk' ? 20 : 17;
    const t = Math.max(0, Math.min(1, (hour - start) / (end - start)));
    x = 16 + t * 68;
    y = 42 - Math.sin(t * Math.PI) * 30;
  }
  document.documentElement.style.setProperty('--orb-x', x.toFixed(1) + '%');
  document.documentElement.style.setProperty('--orb-y', y.toFixed(1) + '%');
}

function placeClock(key) {
  const place = PLACES.find((p) => p.key === key);
  const now = new Date();
  if (!place || !place.tz) {
    return now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  }
  try {
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: place.tz, hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
    }).formatToParts(now);
    const h = (parts.find((p) => p.type === 'hour') || {}).value || '00';
    const m = (parts.find((p) => p.type === 'minute') || {}).value || '00';
    return h + ':' + m;
  } catch (e) {
    return now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  }
}

function placeHour(key) {
  const place = PLACES.find((p) => p.key === key);
  const now = new Date();
  if (!place || !place.tz) return now.getHours() + now.getMinutes() / 60;
  try {
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: place.tz, hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
    }).formatToParts(now);
    const h = Number((parts.find((p) => p.type === 'hour') || {}).value || 0) % 24;
    const m = Number((parts.find((p) => p.type === 'minute') || {}).value || 0);
    return h + m / 60;
  } catch (e) {
    return now.getHours() + now.getMinutes() / 60;
  }
}

function conditionIcon(code) {
  const c = Number(code);
  if (c === 0 || c === 1) return '☀';
  if (c === 2 || c === 3) return '☁';
  if (c === 45 || c === 48) return '≋';
  if ((c >= 51 && c <= 67) || (c >= 80 && c <= 82)) return '☂';
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return '❄';
  if (c >= 95) return '⚡';
  return '☁';
}

function sceneClass(w) {
  if (!w) return 'wx-cloudy';
  const code = Number(w.weatherCode);
  const cond = String(w.condition || '');
  const precip = Number(w.precipitation || 0);
  if (code >= 95 || cond === 'Thunderstorm') return 'wx-storm';
  if (SCENE.snow.includes(cond) || (code >= 71 && code <= 77) || code === 85 || code === 86) return 'wx-snow';
  if (SCENE.rain.includes(cond) || (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || precip > 0.2) return 'wx-rain';
  if (code === 45 || code === 48 || cond === 'Fog') return 'wx-fog';
  if (code === 3 || code === 2 || cond === 'Overcast' || cond === 'Partly cloudy') return 'wx-cloudy';
  if (code === 0 || code === 1 || cond === 'Clear sky') return 'wx-clear';
  return 'wx-cloudy';
}

function shortTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}

function hourLabel(iso) {
  const s = String(iso || '');
  const m = s.match(/T(\d{2}:\d{2})/);
  return m ? m[1] : s.slice(-5);
}

function formatAge(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return s + ' s ago';
  const m = Math.round(s / 60);
  if (m < 60) return m + ' min ago';
  const h = Math.floor(m / 60);
  return h + ' h ' + (m % 60) + ' min ago';
}

function renderWeather(w) {
  const weather = w || {};
  const available = weather.available === true;
  const stale = weather.stale !== false;
  const temp = weather.temperature;
  const code = weather.weatherCode;

  setText('w-temp', temp === null || temp === undefined ? '—' : Number(temp).toFixed(1));
  const condEl = $('w-condition');
  if (!available) condEl.textContent = 'Waiting for the first observation';
  else condEl.textContent = weather.condition || 'Weather';

  const metrics = [];
  if (weather.apparentTemperature !== null && weather.apparentTemperature !== undefined) {
    metrics.push(['Feels like', Number(weather.apparentTemperature).toFixed(1) + '°']);
  }
  if (weather.windSpeed !== null && weather.windSpeed !== undefined) metrics.push(['Wind', Math.round(weather.windSpeed) + ' km/h']);
  if (weather.precipitation !== null && weather.precipitation !== undefined) metrics.push(['Rain', Number(weather.precipitation).toFixed(1) + ' mm']);
  if (weather.todayHigh !== null && weather.todayHigh !== undefined && weather.todayLow !== null && weather.todayLow !== undefined) {
    metrics.push(['Today', Math.round(weather.todayHigh) + '° / ' + Math.round(weather.todayLow) + '°']);
  }
  const detailEl = $('w-detail');
  if (detailEl) {
    detailEl.innerHTML = metrics.length
      ? metrics.map(([label, value]) => '<span class="metric"><b>' + value + '</b><em>' + label + '</em></span>').join('')
      : '<span class="metric"><b>—</b><em>waiting</em></span>';
  }

  const forecast = $('forecast');
  forecast.innerHTML = '';
  let items = Array.isArray(weather.forecast) ? weather.forecast : [];
  const currentKey = weather.currentTime ? String(weather.currentTime).slice(0, 13) + ':00' : '';
  if (currentKey) {
    const future = items.filter((it) => String(it.time || '') > currentKey);
    if (future.length) items = future;
  }
  items = items.slice(0, 5);
  for (const item of items) {
    const box = document.createElement('div');
    box.className = 'fc-item';
    const t = document.createElement('div'); t.className = 'fc-time'; t.textContent = hourLabel(item.time);
    const ic = document.createElement('div'); ic.className = 'fc-icon'; ic.textContent = conditionIcon(item.weatherCode);
    const val = document.createElement('div'); val.className = 'fc-temp';
    val.textContent = item.temperature === null || item.temperature === undefined ? '—' : Math.round(item.temperature) + '°';
    box.title = item.condition || '';
    box.append(t, ic, val);
    forecast.appendChild(box);
  }
  if (!items.length) {
    const none = document.createElement('div'); none.className = 'fc-item';
    none.style.color = 'var(--faint)'; none.style.minWidth = '130px';
    none.textContent = 'forecast after first update';
    forecast.appendChild(none);
  }

  const fresh = $('freshness');
  if (!available) {
    fresh.textContent = stale ? 'No observation yet' : '';
    fresh.className = 'freshness stale';
  } else if (stale) {
    fresh.textContent = 'Stale — last good ' + shortTime(weather.lastSuccessAt);
    fresh.className = 'freshness stale';
  } else {
    fresh.textContent = 'Observed ' + shortTime(weather.lastSuccessAt) +
      (weather.mode === 'simulated' ? ' · simulated' : '') +
      (weather.mode === 'live' ? ' · Open-Meteo' : '');
    fresh.className = 'freshness';
  }
  setText('source-stamp', weather.mode === 'simulated' ? 'weather · simulated demo' : weather.mode === 'offline' ? 'weather · offline test' : 'weather · Open-Meteo');

  const select = $('location-select');
  if (select && document.activeElement !== select && !state.locationBusy) {
    let key = weather.place;
    if (!PLACES.some((p) => p.key === key)) {
      const found = PLACES.find((p) => p.label === weather.location);
      key = found ? found.key : '';
    }
    if (key && select.value !== key) select.value = key;
  }

  for (const cls of ['wx-clear', 'wx-cloudy', 'wx-rain', 'wx-snow', 'wx-fog', 'wx-storm']) {
    document.body.classList.remove(cls);
  }
  const wx = sceneClass(weather);
  document.body.classList.add(wx);

  const wind = Number(weather.windSpeed || 0);
  document.body.classList.toggle('wind-on', wind >= 28);
  document.body.classList.toggle('wind-strong', wind >= 45);
  document.body.classList.toggle('wind-lines-on', wind >= 28);

  ensureScene();
  applyPlacePalette(state.phase || 'day');
}

function currentPlaceKey() {
  const w = state.weather || {};
  let key = w.place;
  if (!PLACES.some((p) => p.key === key)) {
    const found = PLACES.find((p) => p.label === w.location);
    key = found ? found.key : 'divonne';
  }
  return key;
}

function ensureScene() {
  const key = currentPlaceKey();
  const host = $('scene-svg');
  if (!host || !window.WEATHER_HOUSE_SCENES) return;
  if (state.scenePlace === key && host.firstChild) return;
  host.innerHTML = window.WEATHER_HOUSE_SCENES.build(key);
  state.scenePlace = key;
  for (const p of PLACES) document.body.classList.toggle('place-' + p.key, p.key === key);
  host.setAttribute('aria-label', (window.WEATHER_HOUSE_SCENES.scenes[key] || {}).caption || 'A little house in the landscape');
}

function applyPlacePalette(phase) {
  const key = currentPlaceKey();
  const defs = window.WEATHER_HOUSE_SCENES && window.WEATHER_HOUSE_SCENES.scenes[key];
  if (!defs || !defs.sky) return;
  const sky = defs.sky[phase] || defs.sky.day;
  const root = document.documentElement.style;
  root.setProperty('--sky-top', sky[0]);
  root.setProperty('--sky-mid', sky[1]);
  root.setProperty('--sky-low', sky[2]);
}

function latestDeparture(house, couple) {
  const currentId = house && house.currentDepartureId;
  const history = (house && Array.isArray(house.history)) ? house.history : [];
  if (currentId) {
    for (let i = history.length - 1; i >= 0; i -= 1) {
      if (history[i] && history[i].id === currentId) return history[i];
    }
  }
  if (history.length) return history[history.length - 1];
  const last = couple && couple.lastSelection;
  if (last) return last;
  return null;
}

function applyClothingVisual(departure) {
  const items = (departure && Array.isArray(departure.items)) ? departure.items.join(' ').toLowerCase() : '';
  const outfits = departure && departure.outfits ? Object.values(departure.outfits).join(' ').toLowerCase() : '';
  const text = items + ' ' + outfits;
  const band = departure && departure.band ? departure.band : '';
  for (const c of ['clothed-summer', 'clothed-casual', 'clothed-jackets', 'clothed-winter']) document.body.classList.remove(c);
  if (band) document.body.classList.add('clothed-' + band);
  document.body.classList.toggle('has-umbrella', /raincoat|umbrella/.test(text));
  document.body.classList.toggle('has-sunglasses', /sunglasses/.test(text));
  const colors = {
    summer: ['#d9b06a', '#6f9fae'],
    casual: ['#8f9a6d', '#5f7488'],
    jackets: ['#9a644d', '#40546b'],
    winter: ['#7a3f37', '#344a5c'],
  };
  const pair = colors[band] || ['#9a5a4c', '#42556b'];
  document.documentElement.style.setProperty('--lea-coat', pair[0]);
  document.documentElement.style.setProperty('--tomas-coat', pair[1]);
}

function renderHouse(house, couple) {
  const h = house || {};
  const outside = h.occupancy === 'outdoors';
  document.body.classList.toggle('outside', outside);

  const placeKey = currentPlaceKey();
  const sceneDef = window.WEATHER_HOUSE_SCENES && window.WEATHER_HOUSE_SCENES.scenes ? window.WEATHER_HOUSE_SCENES.scenes[placeKey] : null;
  setText('house-name', (sceneDef && sceneDef.houseName) || h.name || 'The little chalet');

  const where = h.occupancy === 'outdoors' ? 'out in the fresh air' :
    h.occupancy === 'leaving' ? 'stepping onto the porch' : ((sceneDef && sceneDef.indoor) || 'indoors');
  const caption = (sceneDef && sceneDef.caption) || h.location || '';
  const qs = Number(h.quietStartHour !== undefined && h.quietStartHour !== null ? h.quietStartHour : 23);
  const qe = Number(h.quietEndHour !== undefined && h.quietEndHour !== null ? h.quietEndHour : 7);
  const hourNow = placeHour(placeKey);
  const quietNow = qs > qe ? (hourNow >= qs || hourNow < qe) : (hourNow >= qs && hourNow < qe);
  let stateText = caption ? (caption + ' · ' + where) : where;
  if (!outside && quietNow && !h.lastSkipReason) stateText += ' · night — staying in';
  setText('house-state', stateText);

  const dep = latestDeparture(h, couple);
  applyClothingVisual(dep);

  const count = Number(h.departureCount || 0);
  setText('outing-count', count ? 'Outing ' + count : 'No outings yet');
  const nextEl = $('outing-next');
  if (outside) {
    const returnAt = Number(h.returnAtEpoch || 0);
    const left = Math.max(0, Math.round(returnAt - Date.now() / 1000));
    nextEl.textContent = 'back indoors in ' + left + ' s';
  } else if (quietNow) {
    nextEl.textContent = 'resting until morning';
  } else if (h.mode === 'accelerated') {
    const next = Number(h.nextDepartureEpoch || 0);
    const left = Math.max(0, Math.round(next - Date.now() / 1000));
    nextEl.textContent = 'accelerated demo · next outing in ' + left + ' s';
  } else {
    const next = Number(h.nextDepartureEpoch || 0);
    const left = Math.max(0, Math.round(next - Date.now() / 1000));
    nextEl.textContent = left > 0 ? 'next outing in ' + Math.floor(left / 60) + ' min ' + (left % 60) + ' s' : 'first outing imminent';
  }

  if (h.lastSkipReason) {
    const el = $('house-state');
    el.textContent = el.textContent + ' · ' + h.lastSkipReason;
  }
  setText('foot-entity', 'House ' + String(h['@id'] || IDS.house).slice(-6) + ' · Weather ' + IDS.weather.slice(-6) + ' · refreshed ' + new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
}

function buildParticles() {
  const stars = $('stars');
  for (let i = 0; i < 54; i += 1) {
    const s = document.createElement('i');
    s.style.left = (Math.random() * 100).toFixed(2) + '%';
    s.style.top = (Math.random() * 58).toFixed(2) + '%';
    s.style.animationDelay = (-Math.random() * 5).toFixed(2) + 's';
    s.style.opacity = (0.3 + Math.random() * 0.7).toFixed(2);
    stars.appendChild(s);
  }
  const rain = $('rain');
  for (let i = 0; i < 90; i += 1) {
    const d = document.createElement('span');
    d.className = 'drop';
    d.style.left = (Math.random() * 108 - 4).toFixed(2) + '%';
    d.style.animationDuration = (0.55 + Math.random() * 0.55).toFixed(2) + 's';
    d.style.animationDelay = (-Math.random() * 2).toFixed(2) + 's';
    d.style.opacity = (0.35 + Math.random() * 0.55).toFixed(2);
    rain.appendChild(d);
  }
  const snow = $('snow');
  for (let i = 0; i < 48; i += 1) {
    const f = document.createElement('span');
    f.className = 'flake';
    f.style.left = (Math.random() * 104 - 2).toFixed(2) + '%';
    const size = (3 + Math.random() * 3).toFixed(1);
    f.style.width = size + 'px'; f.style.height = size + 'px';
    f.style.animationDuration = (6 + Math.random() * 7).toFixed(2) + 's';
    f.style.animationDelay = (-Math.random() * 10).toFixed(2) + 's';
    f.style.opacity = (0.45 + Math.random() * 0.5).toFixed(2);
    snow.appendChild(f);
  }
}

async function fetchObject(id) {
  const res = await fetch('/objects/' + encodeURIComponent(id), {
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { Accept: 'application/json' },
  });
  if (res.status === 401 || res.redirected) {
    window.location.href = '/login?next=' + encodeURIComponent('/weather-house/');
    throw new Error('Sign in required');
  }
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}

let loading = false;
async function refresh() {
  if (loading) return;
  loading = true;
  try {
    const [weather, house, couple] = await Promise.all([
      fetchObject(IDS.weather), fetchObject(IDS.house), fetchObject(IDS.couple),
    ]);
    state.weather = weather; state.house = house; state.couple = couple;
    renderWeather(weather);
    renderHouse(house, couple);
    const status = $('live-status');
    const stale = weather.stale !== false || weather.available !== true;
    status.className = 'live-status ' + (stale ? 'warn' : 'ok');
    status.innerHTML = '<i></i>' + (stale ? 'stale weather' : 'live');
  } catch (err) {
    const status = $('live-status');
    status.className = 'live-status warn';
    status.innerHTML = '<i></i>reconnecting';
  } finally {
    loading = false;
  }
}

function populateLocations() {
  const select = $('location-select');
  if (!select) return;
  for (const place of PLACES) {
    const opt = document.createElement('option');
    opt.value = place.key;
    opt.textContent = place.label;
    select.appendChild(opt);
  }
  select.addEventListener('change', () => chooseLocation(select.value));
}

async function chooseLocation(key) {
  const place = PLACES.find((p) => p.key === key);
  if (!place || state.locationBusy) return;
  state.locationBusy = true;
  const select = $('location-select');
  select.disabled = true;
  const status = $('live-status');
  status.className = 'live-status';
  status.innerHTML = '<i></i>changing place';
  try {
    const ops = [
      { op: 'add', path: '/location', value: place.label },
      { op: 'add', path: '/place', value: place.key },
      { op: 'add', path: '/latitude', value: place.lat },
      { op: 'add', path: '/longitude', value: place.lon },
      { op: 'add', path: '/timezone', value: place.tz },
      { op: 'add', path: '/mode', value: 'live' },
      { op: 'add', path: '/simulation', value: null },
    ];
    const res = await fetch('/objects/' + encodeURIComponent(IDS.weather), {
      method: 'PATCH',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json-patch+json', Accept: 'application/json' },
      body: JSON.stringify(ops),
    });
    if (res.status === 401 || res.redirected) {
      window.location.href = '/login?next=' + encodeURIComponent('/weather-house/');
      return;
    }
    if (!res.ok) throw new Error('Could not change place (HTTP ' + res.status + ')');
    const tick = await fetch('/objects/' + encodeURIComponent(IDS.weather) + '/hooks/onTick', {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: '{}',
    });
    if (tick.status === 401 || tick.redirected) {
      window.location.href = '/login?next=' + encodeURIComponent('/weather-house/');
      return;
    }
    await refresh();
  } catch (err) {
    const s = $('live-status');
    s.className = 'live-status warn';
    s.innerHTML = '<i></i>place change failed';
  } finally {
    state.locationBusy = false;
    select.disabled = false;
  }
}

populateLocations();
buildParticles();
tickClock();
setInterval(tickClock, 250);
refresh();
setInterval(refresh, POLL_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
