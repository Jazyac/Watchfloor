# Watchfloor

Open-source early-warning console built on GDELT and other open data.
Phase 1 adds corroboration layers to the GitHub Pages + GitHub Actions
architecture: a scheduled pipeline ingests the newest GDELT 2.0 batches,
clusters reported activity, cross-checks it against GDACS/NASA EONET
disasters, adsb.lol military aircraft, GPSInterference cells and UCDP
conflict history, and publishes compact JSON, an evidence-linked brief
and an RSS feed for a static dark operations console. Earth-observation
satellite passes (CelesTrak) and live Wikipedia edit attention are
computed in the browser.

> Scores are explainable signals, not probabilities and not confirmation
> that an event occurred. Incidents are machine-coded reported activity
> clusters with provenance and caveats attached.

## Run locally

```bash
python3 -m pipeline.run --batches 2
python3 scripts/build_site.py
python3 -m http.server 8000 --directory dist
# open http://localhost:8000
```

## Test

```bash
python3 -m unittest discover -s pipeline/tests -v
```

## Architecture

- `pipeline/run.py` — standard-library Python ingestion, clustering and scoring.
- `site/` — static HTML/CSS/JS console using MapLibre GL JS and OpenFreeMap tiles.
- `config/watchlists.json` — seeded watchlists.
- `.github/workflows/pipeline.yml` — scheduled ingestion and Pages deployment.
- `.github/workflows/ci.yml` — tests on push/pull request.

Raw GDELT is processed in memory and discarded. Only compact incident,
aggregate and health JSON is published.

## Data and licences

- News events, mentions and knowledge graph: The GDELT Project, used with citation.
- Disasters: GDACS and NASA EONET, attributed.
- Military aircraft: adsb.lol, ODbL 1.0. GPS interference: GPSInterference.com
  derived from adsb.lol, ODbL 1.0; Ukraine/Russia/Iran/Israel withheld upstream.
- Conflict history: UCDP GED candidate data, CC BY 4.0 (Hegre et al. 2020).
- Orbital elements: CelesTrak, attributed.
- Base map: OpenFreeMap © OpenMapTiles, data from OpenStreetMap (ODbL attribution).
- Code: MIT. See `LICENSE`.

Full product specification: `docs/spec.md`.
Method and caveats: `docs/method.md`.
