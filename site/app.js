const state = { incidents: [], watchlists: [], selectedId: null, map: null, markers: [] };
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

function matchesWatchlist(incident, watchlist) {
  if (!watchlist) return true;
  const countries = new Set(watchlist.countries || []);
  const themes = new Set(watchlist.themes || []);
  if (countries.size && (countries.has(incident.location.countryCode) ||
      incident.actorCountries.some((c) => countries.has(c)))) return true;
  if (themes.size && incident.themes.some((t) => [...themes].some((w) => t.includes(w)))) return true;
  return !countries.size && !themes.size;
}

function filteredIncidents() {
  const watchlist = state.watchlists.find((w) => w.id === $("watchlist").value);
  const q = $("search").value.trim().toLowerCase();
  return state.incidents.filter((incident) => {
    if (!matchesWatchlist(incident, watchlist)) return false;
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
      <h3>${esc(i.title)}</h3>
      <div class="meta">${esc(i.eventFamily)} · ${i.counts.mentions} mentions · ${i.counts.independentDomains} domains · tone ${i.tone.average}</div>
    </button>`).join("") : `<p class="muted" style="padding:1rem">No incidents match this watchlist/search in the published snapshot.</p>`;
  document.querySelectorAll(".incident").forEach((el) =>
    el.addEventListener("click", () => selectIncident(el.dataset.id, true)));
  renderMarkers(incidents);
}

function scoreBar(label, value) {
  return `<div class="score"><span>${label}</span><span class="bar"><i style="width:${value}%"></i></span><strong>${value}</strong></div>`;
}

function selectIncident(id, fly, openDetail = true) {
  const i = state.incidents.find((x) => x.id === id);
  if (!i) return;
  state.selectedId = id;
  $("detail").innerHTML = `
    <span class="band band-${esc(i.statusBand)}">${esc(i.statusBand)}</span>
    <h2>${esc(i.title)}</h2>
    <p class="meta">${esc(i.location.name)} · ${esc(i.location.countryCode)} · precision: ${esc(i.location.precision)}</p>
    <p><strong>Actors:</strong> ${esc(i.actors.join(" / ") || "Not identified")}</p>
    ${scoreBar("Anomaly", i.scores.anomaly)}
    ${scoreBar("Impact", i.scores.impact)}
    ${scoreBar("Corroboration", i.scores.corroboration)}
    ${scoreBar("Recency", i.scores.recency)}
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

function renderMarkers(incidents) {
  if (!state.map || !window.maplibregl) return;
  state.markers.forEach((m) => m.remove());
  state.markers = incidents.filter((i) => i.location.lat !== null).slice(0, 150).map((i) => {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "map-marker";
    el.title = i.title;
    el.setAttribute("aria-label", `Open incident: ${i.title}`);
    const dotSize = Math.round(12 + i.scores.rank / 6);
    const colour = i.statusBand === "high" ? "#ff5d5d" : i.statusBand === "elevated" ? "#ffb454" : "#57c7ff";
    el.innerHTML = `<span style="width:${dotSize}px;height:${dotSize}px;background:${colour}"></span>`;
    el.addEventListener("click", (event) => {
      event.stopPropagation();
      selectIncident(i.id, false);
    });
    return new maplibregl.Marker({ element: el }).setLngLat([i.location.lon, i.location.lat]).addTo(state.map);
  });
}

async function init() {
  try {
    const [data, health, watchlists] = await Promise.all([
      loadJson("data/incidents.json"), loadJson("data/health.json"),
      loadJson("config/watchlists.json").catch(() => ({ watchlists: [] })),
    ]);
    state.incidents = data.incidents;
    state.watchlists = watchlists.watchlists;
    $("watchlist").innerHTML = `<option value="">All incidents</option>` +
      state.watchlists.map((w) => `<option value="${esc(w.id)}">${esc(w.name)}</option>`).join("");
    const asOf = new Date(data.dataAsOf);
    const ageMinutes = Math.max(0, Math.round((Date.now() - asOf.getTime()) / 60000));
    $("freshness").innerHTML = `Data as of ${esc(asOf.toLocaleString())}<br>${ageMinutes} min old · ${health.counts.incidents} incidents · pipeline ${health.durationSeconds}s`;
    if (ageMinutes > 90) {
      $("stale").hidden = false;
      $("stale").textContent = `Stale data: newest GDELT batch is ${ageMinutes} minutes old. Check Data Health / Actions run status.`;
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
    $("watchlist").addEventListener("change", renderFeed);
    $("search").addEventListener("input", renderFeed);
    $("detail-close").addEventListener("click", () =>
      $("detail-panel").classList.remove("open"));
    renderFeed();
    if (state.incidents[0]) selectIncident(state.incidents[0].id, false, false);
  } catch (err) {
    $("freshness").textContent = "Data unavailable";
    $("incidents").innerHTML = `<p class="muted" style="padding:1rem">Could not load published data: ${esc(err.message)}. Run the pipeline first.</p>`;
  }
}
init();
