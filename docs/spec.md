# Watchfloor — GitHub Pages MVP Specification

**Version:** 0.1 draft  
**Date:** 18 December 2026  
**Status:** For review before build  
**Working name:** Watchfloor (not final)  
**Hosting:** GitHub Pages + GitHub Actions, public repository  
**Core data:** GDELT 2.0 Events, Mentions and Global Knowledge Graph (GKG)

## 1. Product summary

Watchfloor is a free, open-source early-warning console that helps a user see where global activity is changing unusually fast, why the system flagged it, and what independent open signals corroborate or contradict it.

It is not a news aggregator and not a prediction engine. Its value is:

1. **Detection:** coverage, tone, actor and theme anomalies from GDELT.
2. **Compression:** hundreds of articles and machine-coded events clustered into a small number of incident cards.
3. **Corroboration:** disasters, thermal detections, military aircraft, GPS interference, historical conflict context and satellite-pass information shown beside the news signal.
4. **Provenance:** every claim links back to source records, timestamps, licence and method.
5. **Uncertainty:** scores are explainable components, never presented as probabilities that an event occurred.

### One-line pitch

> See a crisis forming across news, aircraft, satellites and open sensors — with the evidence attached.

## 2. Goals and non-goals

### MVP goals

- Publish a useful public site with **zero hosting cost** on GitHub Pages.
- Refresh precomputed data about every **30 minutes**, with visible freshness and stale-data warnings.
- Show the top global anomalies and incidents on a map and in a ranked feed.
- Support seeded watchlists plus user-created local watchlists stored only in the browser.
- Explain each incident with component scores and representative source links.
- Generate an RSS feed of newly elevated incidents.
- Keep the repository and published site small enough for GitHub Pages limits.
- Make the pipeline observable: source health, row counts, durations, failures and data age.
- Use only data and software whose licences permit this use, with attribution in the product.

### Non-goals for MVP

- User accounts, synced watchlists, comments or saved investigations on a server.
- Email, SMS or push alerts. RSS only.
- Full-text article storage, scraping article bodies, or republishing copyrighted text.
- Real-time streaming ingestion when no visitor has the site open.
- Historical search over raw GDELT.
- Automated conclusions such as “attack confirmed” or probability forecasts.
- Commercial SaaS operation on GitHub Pages.
- Non-commercial-only datasets in the core product. They may become clearly labelled optional modules later.

## 3. Users and primary jobs

### Primary user

A technically literate person who follows geopolitics, security, space or OSINT and wants a fast situational picture without reading hundreds of headlines.

### Jobs to be done

- “What changed in the last few hours that I should look at?”
- “Is this spike real activity, media repetition, or one source being syndicated?”
- “Which countries, actors and themes are heating up versus their normal baseline?”
- “What else is happening near this incident: aircraft, fires, disasters, GPS interference, prior conflict?”
- “Can I follow New Zealand/Pacific, a conflict, a chokepoint or cyber activity and get an RSS alert when it spikes?”

## 4. MVP scope

### 4.1 Core release

1. **Global anomaly map**
   - Country-level heat from recent GDELT event volume and conflict-weighted activity.
   - Incident markers clustered at low zoom.
   - Toggleable layers for disasters, military aircraft and GPS interference.

2. **Ranked incident feed**
   - Top incidents from the last 24 hours, ranked by explainable anomaly/impact/corroboration components.
   - Filters for region, country, theme, event class, minimum source count and time window.
   - Search over published incident titles, actors, places, themes and source domains.

3. **Incident detail**
   - Template-generated title from actors, CAMEO event label and place.
   - First seen, last updated, event count, mention count, independent source domains.
   - Goldstein scale, average tone and tone by source group where available.
   - Top people, organisations, locations and themes from matched GKG records.
   - Up to eight representative source links, diversified by domain.
   - Nearby corroborating signals within configurable radius/time windows.
   - Next predicted Earth-observation satellite pass over the incident location, if coordinates are precise enough.
   - Explicit caveats: machine-coded, location precision, source concentration and missing corroboration.

4. **Watchlists**
   - Seeded watchlists: New Zealand & Pacific; Ukraine/Russia; Middle East; Taiwan/China; India/Pakistan; energy chokepoints; cyber; space and satellites.
   - User watchlists created from countries, actors, organisations, themes and keywords, stored in `localStorage`.
   - Important limitation shown in UI: local watchlists filter published incidents and aggregates; they do not create new server-side ingestion.

5. **Brief**
   - A generated “last 6 hours / last 24 hours” brief listing top changes, largest tone shifts and incidents with multi-signal corroboration.
   - Extractive and template-based in MVP. No LLM-generated factual claims.

6. **RSS**
   - Feed items for incidents newly crossing the Elevated threshold.
   - Stable GUIDs so feed readers do not duplicate items on every refresh.

7. **Method, licences and data health pages**
   - Source table with licence, update cadence, last successful fetch and known limitations.
   - Score definitions and worked example.
   - Pipeline status: last run, data age, rows processed, source errors.

### 4.2 Layers in MVP

| Layer | Source | Delivery | Purpose |
|---|---|---|---|
| News events | GDELT Events + Mentions | Actions snapshot | Detection, actors, CAMEO class, tone, source spread |
| Entities/themes | GDELT GKG, filtered | Actions snapshot | People, organisations, places, themes for top incidents |
| Natural events | NASA EONET | Browser live fetch, cached fallback | Cyclones, volcanoes, wildfires and other open events |
| Disaster alerts | GDACS | Actions snapshot | Alert level and disaster context |
| Military aircraft | adsb.lol | Actions snapshot | Nearby military/emergency aircraft context |
| GPS interference | GPSInterference / adsb.lol-derived | Daily Actions snapshot | GNSS degradation hexagons |
| Conflict history | UCDP GED candidate + aggregates | Monthly Actions snapshot | Prior organised-violence context by country/area |
| Satellite passes | CelesTrak orbital elements + SGP4 in browser | Cached TLE/OMM snapshot | Next imaging-satellite pass over an incident |
| Wikipedia attention | Wikimedia EventStreams | Browser live stream while page open | Edit bursts for watched entities; clearly labelled attention, not evidence |

### 4.3 Deferred

- Bluesky eyewitness velocity, until moderation/noise controls are designed.
- NASA FIRMS thermal layer, unless a free MAP_KEY is supplied for Actions secrets.
- IMF PortWatch chokepoints, Global Fishing Watch dark vessels, OpenSanctions screening and ACLED, because their terms are not suitable for an unrestricted open core.
- Entity graph visualisation beyond top co-mentioned entities.
- Timeline replay beyond 14 days of published aggregates.
- Cloudflare Workers proxy/cache, accounts and push alerts.

## 5. Architecture

```text
                         ┌────────────────────────────┐
GDELT 15-min files ─────►│                            │
GDACS / adsb.lol ───────►│ GitHub Actions pipeline    │
GPS interference ───────►│ every 30 min, odd minutes  │
UCDP / CelesTrak ───────►│ Python, streaming parsers  │
                         └─────────────┬──────────────┘
                                       │
                    compact state      │      published snapshot
              ┌────────────────────────▼────────────────────────┐
              │ orphan `data` branch, force-pushed each run     │
              │ baselines, incident history, health, manifests  │
              └────────────────────────┬────────────────────────┘
                                       │
                         ┌─────────────▼──────────────┐
                         │ Build static site artifact │
                         │ React + MapLibre + JSON    │
                         └─────────────┬──────────────┘
                                       │
                              GitHub Pages
                                       │
              ┌────────────────────────┼────────────────────────┐
              │                        │                        │
        NASA EONET live       Wikimedia SSE live       SGP4 in browser
```

### 5.1 Why this shape

- GitHub Pages serves static files only; all heavy ingestion and secret-bearing calls happen in Actions.
- A public repository keeps standard Actions runners free and makes the product genuinely open-source.
- Publishing a Pages artifact avoids committing generated data to `main` every 30 minutes.
- An orphan `data` branch with one force-pushed commit stores pipeline state without growing Git history indefinitely.
- The browser only receives compact, purpose-built JSON/GeoJSON. Raw GDELT is never published.

### 5.2 Repository layout

```text
watchfloor/
  .github/workflows/
    pipeline.yml          # schedule, ingest, build, deploy
    ci.yml                # tests on pull requests
  config/
    watchlists.json       # seeded watchlists
    themes.json           # GKG theme groups used by the product
    sources.json          # source metadata, licences, cadence
    cameo-labels.json     # human-readable CAMEO labels
  pipeline/
    ingest_gdelt.py
    ingest_layers.py
    cluster.py
    score.py
    publish.py
    schemas.py
    tests/
  src/
    app/
    components/
    map/
    data/
    watchlists/
  public/
    favicon.svg
    manifest.webmanifest
  docs/
    method.md
    licences.md
    operations.md
  README.md
  LICENSE
```

### 5.3 Frontend stack

- **Vite + React + TypeScript** for the application.
- **MapLibre GL JS** for the map. OpenStreetMap-derived tiles from a provider whose terms permit the expected use; tile provider is a Phase 0 decision and must be load-tested against its policy.
- **deck.gl only if needed** for large point/hex layers; avoid it in the first build if MapLibre clustering is sufficient, to control bundle size.
- Custom lightweight SVG charts for sparklines and timelines; no heavy charting dependency unless a clear need appears.
- `satellite.js` or equivalent SGP4 implementation for pass prediction in the browser.
- No analytics by default. No third-party trackers.

### 5.4 Pipeline stack

- **Python 3.12**, standard library first: `urllib`, `zipfile`, `csv`, `json`, `sqlite3` if needed.
- Streaming parsers only. GKG must never be loaded whole into memory as text.
- Optional DuckDB only if aggregation complexity justifies the install time in Actions.
- Deterministic outputs: sorted keys, stable IDs, explicit schema version in every file.

## 6. Data pipeline

### 6.1 Schedule and idempotency

- Workflow cron: `7,37 * * * *` UTC. Odd minutes reduce contention with on-the-hour schedules.
- Each run determines the newest GDELT batch from `lastupdate.txt`, then processes every unprocessed batch since the last successful run, up to a cap of **8 batches (2 hours)**.
- If the gap is larger than 2 hours, process the newest 8 batches, record the gap in `health.json`, and show a degraded-data banner. Do not silently pretend coverage is continuous.
- Processing is idempotent by `(batch_timestamp, GlobalEventID)` for events and `(GlobalEventID, MentionIdentifier, MentionTimeDate)` for mentions.
- A failed source must not block publication of other sources. Publish partial data with per-source health and age.
- If GDELT itself fails, keep the previous Pages deployment live and fail the workflow visibly. Never publish an empty incident set over a good one.

### 6.2 GDELT ingestion

GDELT 2.0 publishes tab-delimited, headerless files every 15 minutes. The Event file has 61 fields, including actors, CAMEO codes, QuadClass, GoldsteinScale, NumMentions, NumSources, NumArticles, AvgTone, actor/action geography, DATEADDED and SOURCEURL. The Mentions file links each event to source documents with source name, identifier/URL, confidence, document length and document tone. GKG records contain source, document identifier, themes, locations, persons, organisations and tone.

Measured on 18 December 2026 NZ time, one batch was approximately:

- Events: 92KB zipped
- Mentions: 108KB zipped
- GKG: 4.2MB zipped

Therefore:

- Always ingest Events and Mentions for the batches in scope.
- Stream GKG and retain only records that either:
  - match a seeded watchlist theme/entity, or
  - join to a candidate top incident by document URL, or
  - contribute to country/theme aggregates.
- Discard GCAM, quotations, images and other large GKG fields in MVP.
- Cap retained GKG-derived entity lists per incident and per aggregate.
- Verify file size and MD5 from `lastupdate.txt` where provided; reject truncated downloads and retry once with backoff.

### 6.3 Normalisation rules

- Parse all timestamps as UTC. Display in the user’s local timezone with UTC available on hover/detail.
- Normalise actor and organisation names for matching, but preserve a display form.
- Validate coordinates: latitude in [-90, 90], longitude in [-180, 180], reject null-island `(0,0)` unless explicitly justified.
- Keep `ActionGeo_Type` as location precision. Country-centroid locations must not be drawn as precise incident points.
- Accept only `http`/`https` source URLs. Strip credentials from URLs. Render links with `rel="noopener noreferrer"`.
- Deduplicate syndicated sources by registrable domain for source-diversity counts, while keeping representative links.
- Treat `AvgTone` and `MentionDocTone` as coverage tone, not public sentiment and not event severity.
- Treat GoldsteinScale as a theoretical conflict/cooperation weight, not measured impact.

### 6.4 Incident clustering

MVP clustering is deterministic and explainable:

1. Start from events in the last 24 hours with valid action geography or country.
2. Group by:
   - normalised actor pair, allowing missing Actor2;
   - CAMEO base/root code family;
   - geography cell: country + ADM1 where available, otherwise 0.5° grid cell;
   - rolling 6-hour window.
3. Merge groups when they share a source document and are within the same geography/time window.
4. Attach mentions and matched GKG entities/themes.
5. Generate a template title, for example:  
   `Military force reported near Kharkiv, Ukraine`  
   `Protests reported in Tbilisi, Georgia`  
   `Cyberattack coverage spikes involving [organisation]`
6. Keep the top **300 incidents** for publication, ranked by score, with diversity caps so one country/theme cannot fill the entire feed unless its scores dominate by a large margin.

Known limitation: the same real-world incident may split into multiple clusters, and separate incidents may merge. The UI must say “reported activity cluster”, not assert a verified incident.

### 6.5 Aggregates and baselines

Maintain rolling aggregates for:

- country of action;
- actor country pair;
- CAMEO root code and QuadClass;
- seeded theme groups;
- seeded watchlists.

Time bins:

- hourly for 14 days;
- daily for 90 days.

Baseline for anomaly detection:

- Use median and median absolute deviation (MAD) over the same hour-of-day for the previous 14 days where available; otherwise use the full 14-day hourly distribution.
- Robust z-score: `0.6745 * (current - median) / MAD`, with MAD floored to avoid division blow-ups on low-volume series.
- Require minimum absolute volume before an anomaly can reach Elevated, so a jump from 1 to 4 articles is not treated like a crisis.
- Show the baseline window and sample count in the method page and incident detail.

Cold start: for the first 14 days, label anomaly scores as **provisional** and rely more on absolute volume, source diversity and impact components. Optionally backfill aggregates from GDELT master file lists during Phase 0 if download volume and Actions time remain acceptable.

### 6.6 Scoring

Each incident publishes component scores from 0–100:

| Component | Inputs | Interpretation |
|---|---|---|
| Anomaly | Robust z-score of event/mention volume versus baseline; tone shift | How unusual coverage is |
| Impact | QuadClass, CAMEO family, negative GoldsteinScale, disaster alert level if matched | How serious the reported activity class is |
| Corroboration | Independent domains, NumSources, mention growth, nearby physical/digital signals | How broadly and independently it is reported |
| Recency | Age of latest mention, decay over 24 hours | How current it is |

Overall rank is a weighted blend, initially:

```text
rank = 0.35*anomaly + 0.25*impact + 0.30*corroboration + 0.10*recency
```

Bands:

- **Watch:** rank < 45
- **Elevated:** 45–69
- **High:** ≥ 70, plus minimum independent-source and volume thresholds

The UI shows the four components as bars with plain-English reasons, e.g. “Coverage 3.4σ above baseline; 38 independent domains; GPS interference elevated within 250km; no disaster-feed match.”

Weights are configuration, versioned in the repo, and changes are recorded in the changelog. Scores must be reproducible from published inputs.

### 6.7 Corroboration matching

For each incident with usable coordinates, match:

- EONET/GDACS events within 250km and 72 hours;
- FIRMS thermal detections within 50km and 24 hours, if enabled;
- military/emergency aircraft within 300km and 6 hours of the snapshot;
- GPS interference hexagons intersecting a 250km radius on the latest daily map;
- UCDP events/aggregates for the same country and, where precision allows, within 100km in the previous 12 months.

Absence of a match is displayed as “no matching signal in available feeds”, never as evidence that nothing happened. Coverage bias must be stated for aircraft and GPS layers.

## 7. Published data contracts

All files include `schemaVersion`, `generatedAt`, `dataAsOf` and `sources` metadata.

```text
data/
  manifest.json
  incidents.json
  aggregates.json
  brief.json
  health.json
  feed.xml
  layers/
    country-heat.geojson
    disasters.geojson
    aircraft.geojson
    gps-interference.geojson
    conflict-context.geojson
  satellites/
    orbital-elements.json
```

### 7.1 Incident object

```json
{
  "id": "inc_20261218_...",
  "title": "Military force reported near ...",
  "statusBand": "elevated",
  "firstSeenAt": "2026-12-18T00:00:00Z",
  "lastMentionAt": "2026-12-18T00:30:00Z",
  "location": {
    "name": "...",
    "countryCode": "UA",
    "admin1": "...",
    "lat": 49.99,
    "lon": 36.23,
    "precision": "city"
  },
  "actors": ["...", "..."],
  "eventFamilies": ["military-force"],
  "themes": ["ARMEDCONFLICT"],
  "counts": {
    "events": 42,
    "mentions": 318,
    "independentDomains": 37
  },
  "tone": { "average": -4.2, "shiftVsBaseline": -2.1 },
  "goldstein": -8.5,
  "scores": {
    "anomaly": 78,
    "impact": 84,
    "corroboration": 71,
    "recency": 92,
    "rank": 79
  },
  "reasons": ["Coverage 3.4σ above baseline", "37 independent domains"],
  "entities": {
    "people": [],
    "organisations": [],
    "places": []
  },
  "sources": [
    { "domain": "example.com", "url": "https://...", "seenAt": "...", "tone": -3.1 }
  ],
  "corroboration": [],
  "caveats": ["Machine-coded from news coverage", "Location precision: city"]
}
```

### 7.2 Size budgets

- Initial page data, compressed: **≤ 750KB** target, excluding map tiles.
- `incidents.json`: top 300 incidents, **≤ 600KB** uncompressed target.
- Each GeoJSON layer: **≤ 500KB** uncompressed target; simplify geometries and cap features.
- Published site total: **≤ 50MB** in MVP, far below the 1GB Pages limit.
- Repository `main`: code and docs only; no generated snapshots.
- `data` branch: one commit, state files capped and pruned every run.

If budgets are exceeded, the pipeline must trim lowest-ranked incidents/features and record the trim in `health.json`, rather than failing silently or publishing an oversized site.

## 8. User experience

### 8.1 Layout

Desktop:

- Top bar: product name, data-as-of time, freshness status, search, watchlists, method/health links.
- Left panel: ranked incident feed with filters and watchlist tabs.
- Centre: map with layer toggles and legend.
- Right panel: selected incident detail, score components, timeline sparkline, corroboration and sources.

Mobile:

- Map first with a draggable incident sheet.
- Feed and detail as full-screen panels.
- Filters in a single sheet; no hover-dependent interactions.

### 8.2 Visual design

- Dark operations-console theme by default, with a light theme toggle.
- Colour is never the only encoding: bands also have labels and icons/shapes.
- Dense but readable typography; tabular numbers for scores and timestamps.
- No decorative globe animation that delays the data. The map and top incidents are the first paint.

### 8.3 Accessibility

- Keyboard navigation for feed, filters and incident selection.
- Visible focus states, sufficient contrast, reduced-motion support.
- Map has a list equivalent; every mapped incident is reachable from the feed.
- Timestamps include timezone; scores include text labels.

### 8.4 Empty, stale and failure states

- If data is older than 90 minutes, show an amber stale banner with the exact age.
- If a layer fails, hide that layer and show its last successful time in Data Health; do not break the map.
- If no incident matches filters, explain which filter excluded results and offer one-click reset.
- If the browser cannot reach live EONET/Wikimedia feeds, fall back to snapshot data and label it.

## 9. Operations and reliability

### 9.1 Workflow

`pipeline.yml` runs on schedule and manual dispatch:

1. Check out `main` and the `data` branch state.
2. Restore state and validate its schema version.
3. Ingest sources with per-source timeouts and one retry for transient failures.
4. Cluster, score and generate published files.
5. Validate schemas, size budgets, URL safety and licence metadata.
6. Build the frontend and copy data files into the artifact.
7. Force-push updated state to the orphan `data` branch.
8. Deploy to GitHub Pages.
9. Write a workflow summary: batches processed, rows in/out, incidents published, source failures, duration.

Concurrency: one pipeline run at a time; newer scheduled runs queue rather than race state updates.

Permissions, least privilege:

```yaml
permissions:
  contents: write      # data branch state only
  pages: write
  id-token: write
```

### 9.2 Freshness objectives

- Target: published data no more than **60 minutes** old in normal operation.
- Alert in UI after **90 minutes**.
- Pipeline duration target: **under 5 minutes** per run.
- Success target: **≥ 95%** of scheduled runs publish or correctly retain previous data with a visible failure.

These are objectives, not guarantees: GitHub scheduled workflows can be delayed or dropped under load, and schedules in public repositories are disabled after 60 days without repository activity. The data-health page must make gaps visible.

### 9.3 Observability

`health.json` records per source:

- last attempted and last successful fetch;
- records received, retained and rejected;
- duration and error class;
- upstream data timestamp;
- licence and attribution string.

The site header shows overall freshness. The Data Health page shows the full table. No external monitoring service is required for MVP; a weekly manual check is recorded in `docs/operations.md` until automated alerting exists.

### 9.4 Backfill and recovery

- Pipeline can be run manually for a specified GDELT batch range within the 2-hour cap.
- State files are versioned; a schema migration must include a fixture test.
- If state is corrupt, the pipeline rebuilds from the newest batches and marks baselines provisional rather than crashing permanently.
- Previous Pages deployment remains live until a new artifact passes validation.

## 10. Security and privacy

- No secrets in frontend code or published JSON. FIRMS or similar keys live only in Actions secrets.
- Treat all upstream text as untrusted: escape HTML, validate URLs, cap string lengths, strip control characters.
- Content Security Policy restricts scripts to self; map tile and live-feed origins are allow-listed explicitly.
- No user accounts, no cookies for tracking, no analytics by default.
- Watchlists and theme preferences stay in `localStorage`; provide export/import as JSON and a clear-data button.
- Do not publish precise locations of private individuals. Incident locations are news-reported public places; aircraft data is limited to broadcast ADS-B fields already public, with military/emergency filtering.
- Dependencies are pinned, Dependabot is enabled, and CI runs tests plus a production build on pull requests.
- Licence and attribution data are part of the published manifest, not buried only in the README.

## 11. Licensing and attribution

Core rule: if a source cannot be redistributed in a free public product with attribution, it is not in the core.

| Source | MVP use | Licence/terms handling |
|---|---|---|
| GDELT | Events, Mentions, filtered GKG aggregates | Use with citation and link to the GDELT Project |
| UCDP GED | Conflict context aggregates | CC BY 4.0 with required citations |
| NASA EONET | Natural events | Public NASA data with source attribution |
| GDACS | Disaster alerts | Verify current reuse terms in Phase 0; attribute and link |
| adsb.lol | Military/emergency aircraft snapshot | ODbL attribution and share-alike for derived database |
| GPSInterference | GPS degradation hexagons | ODbL attribution; retain adsb.lol credit |
| CelesTrak | Orbital elements | Attribute; cache and respect update cadence |
| Wikimedia | Live edit attention | CC BY-SA for wiki content; link to pages, do not republish article text |
| OpenStreetMap tiles/data | Base map | ODbL attribution; obey tile provider policy |
| MapLibre GL JS | Map rendering | BSD 3-Clause |
| React/Vite and other libraries | Frontend | MIT/BSD/Apache as applicable; retain notices |

The product code licence is a decision for the owner before first public release. Recommendation: **MIT** for maximum reuse, with data licences remaining as above. If ODbL-derived databases are published, their share-alike obligations must be honoured regardless of the code licence.

## 12. Testing and quality gates

### Pipeline tests

- Fixture batches for Events, Mentions and GKG, including malformed rows, missing actors, invalid coordinates and duplicate mentions.
- Parser tests for tab-delimited headerless files and nested GKG fields.
- Clustering tests: same incident merges, distinct incidents do not, syndicated domains count once for diversity.
- Scoring tests: low-volume spikes cannot reach High; stale incidents decay; missing corroboration is explicit.
- Idempotency test: processing the same batch twice produces identical published files except timestamps.
- Failure tests: one source down, GDELT down, corrupt state, oversized output trimming.

### Frontend tests

- Component tests for filters, watchlist storage, score display and stale banner.
- Playwright smoke test: load site, select top incident, toggle a layer, create a local watchlist, open RSS link.
- Accessibility check on main views.
- Bundle and data-size budget checks in CI.

### Data quality checks every run

- Batch timestamps are monotonic and gaps are recorded.
- Incident count, source-domain count and country distribution are within sanity ranges versus recent runs; large deviations flag health as degraded.
- No incident has an unsafe URL, invalid coordinate or missing provenance.
- Published files validate against schemas before deployment.

## 13. Delivery plan

### Phase 0 — Spike and decisions

- Confirm name, repository owner/name and code licence.
- Create public repo; owner grants access. Note: workflow files may need to be added by the owner through the GitHub web UI if the Muse GitHub App lacks workflows permission.
- Verify tile provider terms and performance.
- Prototype GDELT parsing on two real batches; measure runtime and output size.
- Decide whether to backfill 14 days of aggregates or start provisional.
- Confirm seeded watchlists and whether FIRMS key will be provided.

**Exit criteria:** a scheduled workflow publishes a static page with real GDELT-derived JSON and a health timestamp.

### Phase 1 — Core MVP

- Pipeline: GDELT Events/Mentions/filtered GKG, clustering, scoring, aggregates, RSS, health.
- Frontend: map, feed, incident detail, filters, seeded/local watchlists, brief, method/licences/health pages.
- Layers: EONET live, GDACS, adsb.lol military snapshot, GPS interference, UCDP context, satellite pass for selected incident.
- Tests, size budgets, accessibility pass, README with screenshots and method summary.

**Exit criteria:** acceptance criteria in Section 14 pass on the live Pages URL.

### Phase 2 — Analyst depth

- Entity co-mention graph, source-country framing comparison, timeline replay.
- Bluesky attention layer with noise controls.
- FIRMS thermal layer if key and terms are sorted.
- Optional non-commercial modules behind explicit licence labels.
- Cloudflare Workers proxy/cache if freshness, alerts or accounts become necessary.

## 14. Acceptance criteria

The MVP is done when all of the following are true on the public GitHub Pages URL:

1. The site loads with top incidents, map and data-as-of timestamp without requiring login.
2. A scheduled Actions run refreshes data about every 30 minutes; manual dispatch also works.
3. Each incident shows score components, reasons, caveats, source links and provenance.
4. Filters and seeded watchlists work; a user-created watchlist persists after reload and can be exported/deleted.
5. Map layers toggle independently and a failed layer does not break the site.
6. RSS validates and does not duplicate unchanged incidents.
7. Data Health shows per-source last success, age, row counts and errors.
8. Stale data over 90 minutes produces a visible banner.
9. Initial data payload meets the size budget; published site is under 50MB.
10. No secret appears in the repository, frontend bundle or published JSON.
11. Licence/attribution page lists every source and library notice required.
12. Pipeline and frontend tests pass in CI; a Playwright smoke test passes against the built site.
13. The README explains what the product is, what it is not, how scoring works and how to run it locally.
14. A fresh clone can run the pipeline against fixtures and build the site using documented commands.

## 15. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| GDELT machine-coding errors | False incidents, wrong actors/places | Label as reported clusters, show confidence/caveats, require source diversity for High |
| Media repetition looks like corroboration | Inflated scores | Independent-domain counting, syndication deduplication, mention-growth analysis |
| Mentioned place mistaken for event place | Wrong map location | Use ActionGeo, keep precision, avoid precise markers for country-level data |
| English/source-country bias | Uneven global coverage | Show source mix, avoid global rankings without coverage context |
| Actions delays or dropped runs | Stale data | Odd-minute schedule, backfill cap, stale banner, health page |
| Repository/data bloat | Pages limits, slow clones | Raw data discarded, orphan data branch, size budgets and trimming |
| CORS or upstream rate limits | Broken live layers | Snapshot through Actions where needed; browser-live only where permitted |
| Tile provider policy | Map unavailable or terms breach | Phase 0 provider decision, attribution, cache headers, fallback style |
| Licence change upstream | Module must be removed | Source metadata in config, modular layers, licence review in operations doc |
| Alert fatigue | Users ignore RSS | Elevated threshold with volume/source minimums, stable GUIDs, daily brief option |
| Scope creep | MVP never ships | Phase gates; deferred list is explicit |

## 16. Decisions needed before build

1. **Name and repo:** keep Watchfloor, or choose another name? Repository under `Jazyac` or `jazynaukar`?
2. **Code licence:** MIT recommended.
3. **Seeded watchlists:** confirm the eight proposed, or swap any for topics you personally follow.
4. **FIRMS:** register for a free NASA FIRMS MAP_KEY for the thermal layer, or defer it?
5. **Look:** dark operations console as default, or cleaner light intelligence briefing style?
6. **Bluesky:** defer as recommended, or include an unverified eyewitness ticker in MVP?
7. **Backfill:** start provisional and let baselines mature over 14 days, or spend Phase 0 backfilling aggregates first?

## 17. References

- GDELT Event Database Codebook V2.0: http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf
- GitHub Pages limits: https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits?utm_source=creativedevjobs.com&utm_medium=referral&utm_campaign=framer-vs-webflow-vs-code-creative-developer-portfolio
- MapLibre GL JS: https://github.com/maplibre/maplibre-gl-js

## Appendix A — Example incident reasons

Good:

- “Coverage is 3.4σ above the 14-day baseline for this country/theme.”
- “37 independent domains reported this cluster in 6 hours.”
- “Average coverage tone fell 2.1 points versus baseline.”
- “GPS interference is elevated within 250km on the latest daily map.”
- “No matching disaster or thermal signal was found in available feeds.”

Not allowed:

- “Attack confirmed.”
- “78% probability of escalation.”
- “Public sentiment has collapsed.”
- “No casualties occurred” based on absence in feeds.

## Appendix B — Local development commands to provide

```bash
npm install
npm run dev
npm test
npm run build

python -m pipeline.run --fixtures
python -m pipeline.run --latest
python -m pytest pipeline/tests
```

The exact commands may change during implementation, but the README must always contain a working path from fresh clone to local site and fixture pipeline run.
