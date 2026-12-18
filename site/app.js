const state = {
  incidents: [], watchlists: [], localWatchlists: [], selectedId: null,
  map: null, markers: [], layers: { disasters: [], aircraft: [], gpsInterference: [], satellites: [], thermal: [] },
  health: null, brief: null, history: null, graph: null, wiki: { source: null, counts: new Map() }, bsky: { socket: null, matches: [] }, simpleWatchlist: '', simpleLimit: 10, mode: 'simple',
};
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

function allWatchlists() { return [...state.watchlists, ...state.localWatchlists]; }

function matchesWatchlist(incident, watchlist) {
  if (!watchlist) return true;
  const countries = new Set((watchlist.countries || []).map((c) => c.toUpperCase()));
  const themes = watchlist.themes || [];
  const keywords = (watchlist.keywords || []).map((k) => k.toLowerCase());
  if (countries.size && (countries.has(incident.location.countryCode) ||
      incident.actorCountries.some((c) => countries.has(c)))) return true;
  if (themes.length && incident.themes.some((t) => themes.some((w) => t.includes(w)))) return true;
  if (keywords.length) {
    const haystack = [incident.title, incident.location.name, ...incident.actors,
      ...incident.themes].join(" ").toLowerCase();
    if (keywords.some((k) => haystack.includes(k))) return true;
  }
  return !countries.size && !themes.length && !keywords.length;
}

function filteredIncidents() {
  const watchlist = allWatchlists().find((w) => w.id === $("watchlist").value);
  const q = $("search").value.trim().toLowerCase();
  const band = $("band-filter").value;
  const minDomains = Number($("min-domains").value || 0);
  const corroboratedOnly = $("corroborated-only").checked;
  return state.incidents.filter((incident) => {
    if (!matchesWatchlist(incident, watchlist)) return false;
    if (band && incident.statusBand !== band) return false;
    if (incident.counts.independentDomains < minDomains) return false;
    if (corroboratedOnly && !(incident.corroboration || []).length) return false;
    if (!q) return true;
    const haystack = [incident.title, incident.eventFamily, incident.location.name,
      incident.location.countryCode, ...incident.actors, ...incident.themes,
      ...incident.entities.people, ...incident.entities.organisations].join(" ").toLowerCase();
    return haystack.includes(q);
  });
}

function renderFeed() {
  const incidents = filteredIncidents();
  $("incidents").innerHTML = incidents.length ? incidents.map((i) => `
    <button class="incident ${i.id === state.selectedId ? "selected" : ""}" data-id="${esc(i.id)}">
      <span class="rank">${i.scores.rank}</span>
      <span class="band band-${esc(i.statusBand)}">${esc(i.statusBand)}</span>
      ${(i.corroboration || []).length ? `<span class="band band-corroborated">${i.corroboration.length} signals</span>` : ""}
      <h3>${esc(i.title)}</h3>
      <div class="meta">${esc(i.eventFamily)} · ${i.counts.mentions} mentions · ${i.counts.independentDomains} domains · tone ${i.tone.average}</div>
    </button>`).join("") : `<p class="muted" style="padding:1rem">No incidents match these filters in the published snapshot.</p>`;
  document.querySelectorAll(".incident").forEach((el) =>
    el.addEventListener("click", () => selectIncident(el.dataset.id, true)));
  renderMarkers(incidents);
}

function scoreBar(label, value) {
  return `<div class="score"><span>${label}</span><span class="bar"><i style="width:${value}%"></i></span><strong>${value}</strong></div>`;
}

function nextSatellitePass(incident) {
  if (!window.satellite || !state.layers.satellites.length ||
      incident.location.lat === null) return null;
  const observer = {
    latitude: satellite.degreesToRadians(incident.location.lat),
    longitude: satellite.degreesToRadians(incident.location.lon),
    height: 0,
  };
  let best = null;
  for (const sat of state.layers.satellites.slice(0, 80)) {
    try {
      const rec = satellite.json2satrec(sat.omm);
      for (let minutes = 0; minutes <= 24 * 60; minutes += 4) {
        const when = new Date(Date.now() + minutes * 60000);
        const pv = satellite.propagate(rec, when);
        if (!pv.position) continue;
        const gmst = satellite.gstime(when);
        const ecf = satellite.eciToEcf(pv.position, gmst);
        const look = satellite.ecfToLookAngles(observer, ecf);
        const elevation = satellite.radiansToDegrees(look.elevation);
        if (elevation > 15 && (!best || when < best.when)) {
          best = { name: sat.name, when, elevation: Math.round(elevation) };
          break;
        }
      }
    } catch { /* skip bad element sets */ }
  }
  return best;
}

function selectIncident(id, fly, openDetail = true) {
  const i = state.incidents.find((x) => x.id === id);
  if (!i) return;
  state.selectedId = id;
  const signals = i.corroboration || [];
  const pass = nextSatellitePass(i);
  const wikiCount = [...state.wiki.counts.entries()]
    .filter(([title]) => i.entities.people.concat(i.entities.organisations)
      .some((e) => title.toLowerCase().includes(e.toLowerCase())))
    .reduce((sum, [, n]) => sum + n, 0);
  $("detail").innerHTML = `
    <span class="band band-${esc(i.statusBand)}">${esc(i.statusBand)}</span>
    <h2>${esc(i.title)}</h2>
    <p class="meta">${esc(i.location.name)} · ${esc(i.location.countryCode)} · precision: ${esc(i.location.precision)}</p>
    <p><strong>Actors:</strong> ${esc(i.actors.join(" / ") || "Not identified")}</p>
    ${scoreBar("Anomaly", i.scores.anomaly)}
    ${scoreBar("Impact", i.scores.impact)}
    ${scoreBar("Corroboration", i.scores.corroboration)}
    ${scoreBar("Recency", i.scores.recency)}
    <h3>Corroborating open signals</h3>
    ${signals.length ? `<ul>${signals.map((s) => `<li>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.label)}</a>` : esc(s.label)}</li>`).join("")}</ul>`
      : `<p class="muted">No matching disaster, aircraft or GPS signal in available feeds. Absence is not evidence nothing happened.</p>`}
    ${pass ? `<p><strong>Next Earth-observation satellite pass:</strong> ${esc(pass.name)} at ${esc(pass.when.toLocaleString())}, max elevation about ${pass.elevation}°.</p>` : ""}
    ${wikiCount ? `<p><strong>Wikipedia attention:</strong> ${wikiCount} related edits since you opened this page. Attention is not evidence.</p>` : ""}
    ${i.persistence ? `<p class="meta">First seen ${esc(new Date(i.persistence.firstSeen).toLocaleString())} · peak rank ${i.persistence.peakRank}${i.persistence.isNew ? " · new this snapshot" : ` · mentions ${i.persistence.mentionChange >= 0 ? "+" : ""}${i.persistence.mentionChange} since last snapshot`}</p>` : ""}
    ${(i.framing || []).length ? `<h3>Source-country framing</h3><p>${i.framing.map((f) => `${esc(f.country)}: ${f.sources} source(s), tone ${f.averageTone}`).join(" · ")}</p>` : ""}
    <h3>Why it was flagged</h3>
    <ul>${i.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
    <h3>Themes & entities</h3>
    <p>${esc([...i.themes, ...i.entities.people, ...i.entities.organisations].slice(0, 18).join(" · ") || "No matched GKG entities in this snapshot.")}</p>
    <h3>Representative sources</h3>
    <ul>${i.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.domain)}</a> <span class="meta">tone ${s.tone}</span></li>`).join("")}</ul>
    <h3>Caveats</h3>
    <ul>${i.caveats.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`;
  renderFeed();
  if (openDetail) {
    $("detail-panel").classList.add("open");
    $("detail-panel").scrollTop = 0;
  }
  if (fly && state.map && i.location.lat !== null) {
    state.map.flyTo({ center: [i.location.lon, i.location.lat], zoom: Math.max(state.map.getZoom(), 4) });
  }
}

function markerEl(colour, size, label, onClick, shape = "50%") {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "map-marker";
  el.title = label;
  el.setAttribute("aria-label", label);
  el.innerHTML = `<span style="width:${size}px;height:${size}px;background:${colour};border-radius:${shape}"></span>`;
  el.addEventListener("click", (event) => { event.stopPropagation(); onClick(); });
  return el;
}

function showLayerDetail(title, bodyHtml) {
  $("detail").innerHTML = `<h2>${esc(title)}</h2>${bodyHtml}`;
  $("detail-panel").classList.add("open");
  $("detail-panel").scrollTop = 0;
}

function renderMarkers(incidents) {
  if (!state.map || !window.maplibregl) return;
  state.markers.forEach((m) => m.remove());
  state.markers = [];
  if ($("layer-incidents").checked) {
    for (const i of incidents.filter((x) => x.location.lat !== null).slice(0, 150)) {
      const colour = i.statusBand === "high" ? "#ff5d5d" : i.statusBand === "elevated" ? "#ffb454" : "#57c7ff";
      const el = markerEl(colour, Math.round(12 + i.scores.rank / 6),
        `Open incident: ${i.title}`, () => selectIncident(i.id, false));
      state.markers.push(new maplibregl.Marker({ element: el })
        .setLngLat([i.location.lon, i.location.lat]).addTo(state.map));
    }
  }
  if ($("layer-disasters").checked) {
    for (const d of state.layers.disasters.slice(0, 200)) {
      const colour = d.alertLevel === "Red" ? "#ff2d78" : d.alertLevel === "Orange" ? "#ff7a45" : "#c792ff";
      const el = markerEl(colour, 13, `${d.source}: ${d.title}`, () =>
        showLayerDetail(d.title, `<p class="meta">${esc(d.source)} · ${esc(d.category || d.eventType || "")} ${esc(d.alertLevel || "")}</p>
          <p>${esc(d.country || "")}</p>
          ${d.url ? `<p><a href="${esc(d.url)}" target="_blank" rel="noopener noreferrer">Source report</a></p>` : ""}`), "3px");
      state.markers.push(new maplibregl.Marker({ element: el })
        .setLngLat([d.lon, d.lat]).addTo(state.map));
    }
  }
  if ($("layer-aircraft").checked) {
    for (const a of state.layers.aircraft.slice(0, 300)) {
      const el = markerEl("#7CFC9A", 10,
        `Military aircraft ${a.flight || a.registration} ${a.type}`, () =>
        showLayerDetail(`Military aircraft ${a.flight || a.registration || a.hex}`,
          `<p class="meta">adsb.lol snapshot · ODbL</p>
           <p>Type ${esc(a.type)} · altitude ${a.altitudeFt} ft · speed ${a.groundSpeedKt} kt · track ${a.track}° · squawk ${esc(a.squawk)}</p>
           <p class="muted">Coverage depends on receivers and transponders; absence proves nothing.</p>`), "2px");
      state.markers.push(new maplibregl.Marker({ element: el })
        .setLngLat([a.lon, a.lat]).addTo(state.map));
    }
  }
  if ($("layer-gps").checked) {
    for (const g of state.layers.gpsInterference.slice(0, 800)) {
      const el = markerEl("#ffe14d", 11,
        `GPS interference ${g.percentBad}% bad`, () =>
        showLayerDetail("GPS interference cell",
          `<p class="meta">GPSInterference.com · ${esc(g.date)} · ODbL</p>
           <p>${g.percentBad}% of sampled aircraft reported low navigation accuracy (${g.badAircraft} bad / ${g.goodAircraft} good).</p>
           <p class="muted">Low accuracy does not prove jamming or attribution. Ukraine/Russia/Iran/Israel are withheld upstream.</p>`), "50%");
      state.markers.push(new maplibregl.Marker({ element: el })
        .setLngLat([g.lon, g.lat]).addTo(state.map));
    }
  }
  if ($("layer-thermal").checked) {
    for (const t of state.layers.thermal.slice(0, 1500)) {
      const el = markerEl("#ff8c42", 9,
        `FIRMS thermal detection FRP ${t.frp}`, () =>
        showLayerDetail("NASA FIRMS thermal detection",
          `<p class="meta">${esc(t.acqDate)} ${esc(t.acqTime)} UTC · ${esc(t.satellite)} · confidence ${esc(t.confidence)}</p>
           <p>Fire radiative power ${t.frp} MW · brightness ${t.brightness}K · ${esc(t.dayNight)}</p>
           <p class="muted">Thermal detection is not proof of cause; fires, industry and strikes can look similar.</p>`), "50%");
      state.markers.push(new maplibregl.Marker({ element: el })
        .setLngLat([t.lon, t.lat]).addTo(state.map));
    }
  }
}

function renderWatchlistOptions(selected) {
  $("watchlist").innerHTML = `<option value="">All incidents</option>` +
    allWatchlists().map((w) => `<option value="${esc(w.id)}">${esc(w.name)}${w.local ? " (local)" : ""}</option>`).join("");
  if (selected) $("watchlist").value = selected;
}

function saveLocalWatchlists() {
  localStorage.setItem("watchfloor-watchlists", JSON.stringify(state.localWatchlists));
}

function renderBrief() {
  if (!state.brief) return;
  const b = state.brief;
  $("brief").innerHTML = `
    <p class="meta">Generated ${esc(new Date(b.generatedAt).toLocaleString())} · data as of ${esc(new Date(b.dataAsOf).toLocaleString())}</p>
    <p><strong>${esc(b.headline)}</strong></p>
    <h3>Top incidents</h3>
    <ol>${b.topIncidents.map((i) => `<li><button class="linklike" data-brief-id="${esc(i.id)}">${esc(i.title)}</button>
      <span class="band band-${esc(i.band)}">${esc(i.band)}</span> rank ${i.rank}
      <div class="meta">${esc(i.reasons.join(" · "))}</div></li>`).join("")}</ol>
    <h3>Most reported countries</h3>
    <p>${b.topCountries.map((c) => `${esc(c.countryCode)} (${c.events})`).join(" · ")}</p>
    <p class="muted">${esc(b.caveat)}</p>`;
  document.querySelectorAll("[data-brief-id]").forEach((el) =>
    el.addEventListener("click", () => { switchView("console"); selectIncident(el.dataset.briefId, true); }));
}

function renderMethod() {
  const sources = state.health ? Object.entries(state.health.sources) : [];
  $("method").innerHTML = `
    <p>Watchfloor groups machine-coded GDELT news events from the last 30 minutes into reported activity clusters and ranks them by anomaly, impact, corroboration and recency. Bands: Watch below 45, Elevated 45–69, High 70+ with minimum source thresholds. Scores are signals, not probabilities or confirmation.</p>
    <p>Corroboration checks each cluster against GDACS/NASA EONET disasters within 250km, adsb.lol military aircraft within 300km, GPSInterference cells within 250km, and UCDP organised-violence history by country. Satellite passes use CelesTrak Earth-observation elements propagated in your browser.</p>
    <h3>Source health</h3>
    <div class="table-wrap"><table>
      <thead><tr><th>Source</th><th>Status</th><th>Rows kept</th><th>Licence / attribution</th></tr></thead>
      <tbody>${sources.map(([name, s]) => `<tr><td>${esc(name)}</td><td>${esc(s.status)}${s.error ? ` — ${esc(s.error)}` : ""}</td><td>${s.rowsKept ?? ""}</td><td>${esc(s.licence || "")}</td></tr>`).join("")}</tbody>
    </table></div>
    <p class="muted">Derived aircraft/GPS data is published under ODbL share-alike with attribution. Local watchlists never leave this browser.</p>`;
}

function switchView(view) {
  document.querySelectorAll(".tab[data-view]").forEach((t) =>
    t.classList.toggle("active", t.dataset.view === view));
  $("view-console").hidden = view !== "console";
  $("view-brief").hidden = view !== "brief";
  $("view-timeline").hidden = view !== "timeline";
  $("view-graph").hidden = view !== "graph";
  $("view-method").hidden = view !== "method";
  if (view === "console" && state.map) setTimeout(() => state.map.resize(), 50);
}

function setWikiEnabled(enabled) {
  if (!enabled) {
    if (state.wiki.source) state.wiki.source.close();
    state.wiki.source = null;
    $("wiki-status").textContent = "";
    return;
  }
  const source = new EventSource("https://stream.wikimedia.org/v2/stream/recentchange");
  state.wiki.source = source;
  $("wiki-status").textContent = "Listening for English Wikipedia edits…";
  source.onmessage = (event) => {
    try {
      const change = JSON.parse(event.data);
      if (change.wiki !== "enwiki" || change.namespace !== 0 || change.bot ||
          change.meta?.domain === "canary") return;
      state.wiki.counts.set(change.title, (state.wiki.counts.get(change.title) || 0) + 1);
      const top = [...state.wiki.counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3);
      $("wiki-status").textContent = "Most edited now: " +
        top.map(([title, n]) => `${title} (${n})`).join(" · ");
    } catch { /* ignore malformed stream events */ }
  };
  source.onerror = () => { $("wiki-status").textContent = "Wikipedia stream disconnected."; };
}

function renderTimeline() {
  const snapshots = state.history?.snapshots || [];
  if (!snapshots.length) {
    $("timeline").innerHTML = `<p class="muted">History is accumulating; snapshots appear every pipeline run.</p>`;
    return;
  }
  $("timeline").innerHTML = `
    <p class="meta">${snapshots.length} snapshots · baseline ${esc(state.history.baselineStatus)}</p>
    <input id="timeline-scrub" type="range" min="0" max="${snapshots.length - 1}" value="${snapshots.length - 1}" style="width:100%">
    <div id="timeline-detail"></div>`;
  const show = (index) => {
    const snap = snapshots[index];
    const prev = snapshots[index - 1];
    const prevIds = new Set((prev?.incidents || []).map((i) => i.id));
    $("timeline-detail").innerHTML = `
      <p><strong>${esc(new Date(snap.at).toLocaleString())}</strong> · ${snap.totals.incidents} incidents · ${snap.totals.elevated} elevated/high · ${snap.totals.mentions} mentions</p>
      <ol>${snap.incidents.slice(0, 15).map((i) => `<li>${esc(i.title)}
        <span class="band band-${esc(i.band)}">${esc(i.band)}</span> rank ${i.rank} · ${i.mentions} mentions
        ${prev && !prevIds.has(i.id) ? `<span class="band band-corroborated">new</span>` : ""}</li>`).join("")}</ol>`;
  };
  $("timeline-scrub").addEventListener("input", (e) => show(Number(e.target.value)));
  show(snapshots.length - 1);
}

function renderGraph() {
  const graph = state.graph;
  if (!graph || !graph.nodes.length) {
    $("graph").innerHTML = `<p class="muted">No entity graph in this snapshot yet.</p>`;
    return;
  }
  const nodes = graph.nodes.slice(0, 40);
  const ids = new Set(nodes.map((n) => n.id));
  const size = 720, centre = size / 2, radius = size / 2 - 90;
  const pos = new Map(nodes.map((n, i) => {
    const angle = (i / nodes.length) * Math.PI * 2;
    return [n.id, [centre + radius * Math.cos(angle), centre + radius * Math.sin(angle)]];
  }));
  const colours = { actor: "#ffb454", organisation: "#57c7ff", person: "#7cfc9a", theme: "#c792ff" };
  $("graph").innerHTML = `<svg viewBox="0 0 ${size} ${size}" style="width:100%;height:auto" role="img" aria-label="Entity co-mention graph">
    ${graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => {
      const [x1, y1] = pos.get(e.source), [x2, y2] = pos.get(e.target);
      return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#22314a" stroke-width="${Math.min(4, e.weight)}"/>`;
    }).join("")}
    ${nodes.map((n) => {
      const [x, y] = pos.get(n.id);
      return `<g class="graph-node" data-name="${esc(n.id)}" style="cursor:pointer">
        <circle cx="${x}" cy="${y}" r="${6 + Math.min(14, n.weight * 2)}" fill="${colours[n.kind] || "#93a4bb"}"/>
        <text x="${x}" y="${y - 16}" fill="#e8eef7" font-size="12" text-anchor="middle">${esc(n.id.slice(0, 28))}</text>
      </g>`;
    }).join("")}
  </svg>`;
  document.querySelectorAll(".graph-node").forEach((el) =>
    el.addEventListener("click", () => {
      switchView("console");
      $("search").value = el.dataset.name;
      renderFeed();
    }));
}

function setBskyEnabled(enabled) {
  if (!enabled) {
    if (state.bsky.socket) state.bsky.socket.close();
    state.bsky.socket = null;
    $("bsky-status").textContent = "";
    return;
  }
  const keywords = [...new Set(state.incidents.slice(0, 30).flatMap((i) =>
    [...i.actors, ...i.entities.organisations, i.location.name]
      .filter((k) => k && k.length > 3).map((k) => k.toLowerCase())))].slice(0, 60);
  const socket = new WebSocket(
    "wss://jetstream2.us-east.bsky.network/subscribe?wantedCollections=app.bsky.feed.post");
  state.bsky.socket = socket;
  $("bsky-status").textContent = "Listening to Bluesky firehose for incident keywords…";
  socket.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);
      const text = msg.commit?.record?.text || "";
      const lower = text.toLowerCase();
      const hit = keywords.find((k) => lower.includes(k));
      if (!hit || text.length < 20) return;
      state.bsky.matches.unshift({ hit, text: text.slice(0, 160), did: msg.did });
      state.bsky.matches = state.bsky.matches.slice(0, 5);
      $("bsky-status").innerHTML = "Unverified Bluesky matches:<br>" +
        state.bsky.matches.map((m) => `• [${esc(m.hit)}] ${esc(m.text)}`).join("<br>");
    } catch { /* ignore malformed stream events */ }
  };
  socket.onerror = () => { $("bsky-status").textContent = "Bluesky stream disconnected."; };
}

function simpleLabel(band) {
  if (band === "high" || band === "elevated") return ["Needs attention", "attention"];
  if (band === "watch") return ["Worth watching", "watching"];
  return ["Background", "background"];
}

function renderSimple() {
  const watchlist = allWatchlists().find((w) => w.id === state.simpleWatchlist);
  const incidents = state.incidents.filter((i) => matchesWatchlist(i, watchlist));
  const attention = incidents.filter((i) => i.statusBand !== "watch").length;
  const corroborated = incidents.filter((i) => (i.corroboration || []).length).length;
  const today = new Date().toLocaleDateString(undefined,
    { weekday: "long", day: "numeric", month: "long" });
  $("simple-summary").innerHTML = `
    <p class="simple-date">${esc(today)}</p>
    <h2>${attention ? `${attention} thing${attention === 1 ? "" : "s"} need${attention === 1 ? "s" : ""} your attention.` : "Nothing urgent right now."}</h2>
    <p>${incidents.length} reported activity clusters in the last 30 minutes${watchlist ? ` for ${esc(watchlist.name)}` : ""}. ${corroborated} have corroborating open signals. Reported, not confirmed.</p>`;
  $("simple-chips").innerHTML =
    `<button class="simple-chip ${!state.simpleWatchlist ? "active" : ""}" data-chip="">All</button>` +
    allWatchlists().map((w) =>
      `<button class="simple-chip ${state.simpleWatchlist === w.id ? "active" : ""}" data-chip="${esc(w.id)}">${esc(w.name)}</button>`).join("");
  document.querySelectorAll("[data-chip]").forEach((chip) =>
    chip.addEventListener("click", () => {
      state.simpleWatchlist = chip.dataset.chip;
      state.simpleLimit = 10;
      renderSimple();
    }));
  const shown = incidents.slice(0, state.simpleLimit);
  $("simple-cards").innerHTML = shown.length ? shown.map((i) => {
    const [label, cls] = simpleLabel(i.statusBand);
    const signals = i.corroboration || [];
    return `<button class="simple-card" data-simple-id="${esc(i.id)}">
      <span class="simple-label ${cls}">● ${label}</span>
      <h3>${esc(i.title)}</h3>
      <p>${signals.length ? "Corroborating open signals nearby. " : ""}${i.counts.independentDomains >= 3 ? "Reported by several independent outlets." : "Early reporting; treat with care."} Location is machine-coded and approximate.</p>
      <div class="simple-meta">${i.counts.independentDomains} independent domains · Evidence attached ›</div>
      <div class="simple-detail" hidden>
        <h4>Why flagged</h4>
        <ul>${i.reasons.slice(0, 3).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
        ${signals.length ? `<h4>Corroboration</h4><ul>${signals.map((x) => `<li>${esc(x.label)}</li>`).join("")}</ul>` : ""}
        <h4>Sources</h4>
        <ul>${i.sources.slice(0, 5).map((src) => `<li><a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">${esc(src.domain)}</a></li>`).join("")}</ul>
        <p class="simple-meta">${esc(i.caveats.join(" · "))}</p>
      </div>
    </button>`;
  }).join("") : `<p class="muted">Nothing reported for this watchlist in the current snapshot.</p>`;
  document.querySelectorAll("[data-simple-id]").forEach((card) =>
    card.addEventListener("click", (event) => {
      if (event.target.closest("a")) return;
      const detail = card.querySelector(".simple-detail");
      detail.hidden = !detail.hidden;
    }));
  $("simple-more").hidden = incidents.length <= state.simpleLimit;
}

function setMode(mode) {
  state.mode = mode;
  localStorage.setItem("watchfloor-mode", mode);
  document.body.classList.toggle("simple", mode === "simple");
  document.body.classList.remove("simple-map");
  $("mode-toggle").textContent = mode === "simple" ? "Advanced" : "Simple";
  if (mode === "simple") {
    ["view-console", "view-brief", "view-timeline", "view-graph", "view-method"]
      .forEach((id) => { $(id).hidden = true; });
    $("view-simple").hidden = false;
    renderSimple();
  } else {
    $("view-simple").hidden = true;
    switchView("console");
  }
}

function simpleNav(target) {
  document.querySelectorAll("[data-simple-nav]").forEach((b) =>
    b.classList.toggle("active", b.dataset.simpleNav === target));
  document.body.classList.toggle("simple-map", target === "map");
  if (target === "today" || target === "watchlists") {
    ["view-console", "view-brief", "view-timeline", "view-graph", "view-method"]
      .forEach((id) => { $(id).hidden = true; });
    $("view-simple").hidden = false;
    renderSimple();
    if (target === "watchlists") $("simple-chips").scrollIntoView({ behavior: "smooth" });
  } else if (target === "map") {
    $("view-simple").hidden = true;
    switchView("console");
    if (state.map) setTimeout(() => state.map.resize(), 60);
  } else if (target === "more") {
    $("view-simple").hidden = true;
    switchView("brief");
  }
}

async function init() {
  try {
    const [data, health, watchlists, layers, brief, history, graph] = await Promise.all([
      loadJson("data/incidents.json"), loadJson("data/health.json"),
      loadJson("config/watchlists.json").catch(() => ({ watchlists: [] })),
      loadJson("data/layers.json").catch(() => ({ disasters: [], aircraft: [], gpsInterference: [], satellites: [] })),
      loadJson("data/brief.json").catch(() => null),
      loadJson("data/history.json").catch(() => null),
      loadJson("data/graph.json").catch(() => null),
    ]);
    state.incidents = data.incidents;
    state.watchlists = watchlists.watchlists;
    state.layers = layers;
    state.health = health;
    state.brief = brief;
    state.history = history;
    state.graph = graph;
    try {
      state.localWatchlists = JSON.parse(localStorage.getItem("watchfloor-watchlists") || "[]");
    } catch { state.localWatchlists = []; }
    renderWatchlistOptions();
    const asOf = new Date(data.dataAsOf);
    const ageMinutes = Math.max(0, Math.round((Date.now() - asOf.getTime()) / 60000));
    $("freshness").innerHTML = `Data as of ${esc(asOf.toLocaleString())}<br>${ageMinutes} min old · ${health.counts.incidents} incidents · ${health.counts.disasters ?? 0} disasters · ${health.counts.aircraft ?? 0} aircraft`;
    if (ageMinutes > 90 || health.status === "degraded") {
      $("stale").hidden = false;
      $("stale").textContent = ageMinutes > 90
        ? `Stale data: newest GDELT batch is ${ageMinutes} minutes old. See Method & data health.`
        : "Some sources are degraded in this snapshot. See Method & data health for details.";
    }
    if (window.maplibregl) {
      state.map = new maplibregl.Map({
        container: "map",
        style: "https://tiles.openfreemap.org/styles/dark",
        center: [20, 25], zoom: 1.6,
      });
      state.map.addControl(new maplibregl.NavigationControl(), "top-right");
      state.map.on("load", renderFeed);
    }
    ["watchlist", "band-filter"].forEach((id) => $(id).addEventListener("change", renderFeed));
    ["search", "min-domains"].forEach((id) => $(id).addEventListener("input", renderFeed));
    $("corroborated-only").addEventListener("change", renderFeed);
    ["layer-incidents", "layer-disasters", "layer-aircraft", "layer-gps", "layer-thermal"]
      .forEach((id) => $(id).addEventListener("change", renderFeed));
    $("detail-close").addEventListener("click", () =>
      $("detail-panel").classList.remove("open"));
    $("wl-save").addEventListener("click", () => {
      const name = $("wl-name").value.trim();
      if (!name) return;
      const watchlist = {
        id: `local-${Date.now()}`, name, local: true,
        countries: $("wl-countries").value.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean),
        keywords: $("wl-keywords").value.split(",").map((s) => s.trim()).filter(Boolean),
        themes: [],
      };
      state.localWatchlists.push(watchlist);
      saveLocalWatchlists();
      renderWatchlistOptions(watchlist.id);
      renderFeed();
    });
    $("wl-delete").addEventListener("click", () => {
      const id = $("watchlist").value;
      state.localWatchlists = state.localWatchlists.filter((w) => w.id !== id);
      saveLocalWatchlists();
      renderWatchlistOptions();
      renderFeed();
    });
    $("wiki-toggle").addEventListener("change", (e) => setWikiEnabled(e.target.checked));
    $("bsky-toggle").addEventListener("change", (e) => setBskyEnabled(e.target.checked));
    $("wl-export").addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(state.localWatchlists, null, 2)],
        { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "watchfloor-watchlists.json";
      a.click();
      URL.revokeObjectURL(a.href);
    });
    $("wl-import").addEventListener("change", async (e) => {
      try {
        const imported = JSON.parse(await e.target.files[0].text());
        if (!Array.isArray(imported)) throw new Error("not a watchlist array");
        state.localWatchlists = imported.filter((w) => w && w.name).map((w) => ({
          id: w.id || `local-${Date.now()}-${Math.random()}`,
          name: String(w.name), local: true,
          countries: w.countries || [], keywords: w.keywords || [],
          themes: w.themes || [],
        }));
        saveLocalWatchlists();
        renderWatchlistOptions();
        renderFeed();
      } catch { /* ignore invalid import files */ }
    });
    renderSimple();
    renderBrief();
    renderTimeline();
    renderGraph();
    renderMethod();
    renderFeed();
    if (state.incidents[0]) selectIncident(state.incidents[0].id, false, false);
  } catch (err) {
    $("freshness").textContent = "Data unavailable";
    $("incidents").innerHTML = `<p class="muted" style="padding:1rem">Could not load published data: ${esc(err.message)}. Run the pipeline first.</p>`;
  }
}
document.querySelectorAll(".tab[data-view]").forEach((t) =>
  t.addEventListener("click", () => switchView(t.dataset.view)));
function setTheme(theme) {
  document.body.classList.toggle("quiet-terminal", theme === "quiet-terminal");
  localStorage.setItem("watchfloor-theme", theme);
  $("theme-toggle").textContent = theme === "quiet-terminal" ? "Midnight Ops" : "Quiet Terminal";
}
$("theme-toggle").addEventListener("click", () =>
  setTheme(document.body.classList.contains("quiet-terminal") ? "midnight" : "quiet-terminal"));
setTheme(localStorage.getItem("watchfloor-theme") === "quiet-terminal" ? "quiet-terminal" : "midnight");
$("help-button").addEventListener("click", () => { $("help-overlay").hidden = false; });
$("help-close").addEventListener("click", () => { $("help-overlay").hidden = true; });
$("help-overlay").addEventListener("click", (event) => {
  if (event.target === $("help-overlay")) $("help-overlay").hidden = true;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") $("help-overlay").hidden = true;
});
$("mode-toggle").addEventListener("click", () =>
  setMode(state.mode === "simple" ? "advanced" : "simple"));
$("simple-more").addEventListener("click", () => {
  state.simpleLimit += 20;
  renderSimple();
});
document.querySelectorAll("[data-simple-nav]").forEach((b) =>
  b.addEventListener("click", () => simpleNav(b.dataset.simpleNav)));
setMode(localStorage.getItem("watchfloor-mode") === "advanced" ? "advanced" : "simple");
init();
