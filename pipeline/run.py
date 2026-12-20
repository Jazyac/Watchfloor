#!/usr/bin/env python3
"""Watchfloor Phase 0 pipeline.

Ingests the newest GDELT 2.0 batches, clusters reported activity into
incident cards, and publishes compact JSON for the static site.
Standard library only; raw GDELT is processed in memory and discarded.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
# GDELT GKG rows can carry fields far beyond csv's 128 KiB default;
# without this, one oversized field fails the whole ingestion and the
# previous snapshot is republished. layers.py sets this too, but it is
# only imported after GDELT ingestion, so it must be set here as well.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
LASTUPDATE_URL = "https://data.gdeltproject.org/gdeltv2/lastupdate.txt"
BATCH_URL = "https://data.gdeltproject.org/gdeltv2/{ts}.{kind}.zip"
USER_AGENT = "Watchfloor/0.1 (+https://github.com/Jazyac/watchfloor)"
SCHEMA_VERSION = 1
MAX_INCIDENTS = 300

# GDELT geography uses FIPS country codes; map the common ones to ISO 3166.
FIPS_TO_ISO = {
    "AS": "AU", "UP": "UA", "RS": "RU", "BO": "BY", "CH": "CN", "IS": "IL",
    "WE": "PS", "LE": "LB", "SY": "SY", "IR": "IR", "IZ": "IQ", "YM": "YE",
    "SA": "SA", "EG": "EG", "PM": "PA", "MU": "OM", "DJ": "DJ", "MY": "MY",
    "SN": "SG", "TU": "TR", "JA": "JP", "RP": "PH", "IN": "IN", "PK": "PK",
    "TW": "TW", "NZ": "NZ", "FJ": "FJ", "PP": "PG", "BP": "SB", "TN": "TO",
    "WS": "WS", "NH": "VU", "US": "US", "UK": "GB", "FR": "FR", "GM": "DE",
    "SP": "ES", "IT": "IT", "PL": "PL", "KS": "KR", "KN": "KP", "VM": "VN",
    "TH": "TH", "ID": "ID", "MX": "MX", "BR": "BR", "AR": "AR", "CA": "CA",
    "SF": "ZA", "NI": "NG", "KE": "KE", "ET": "ET", "SU": "SD", "LY": "LY",
    "AG": "DZ", "MO": "MA", "AF": "AF", "MM": "MM", "BM": "MM", "CE": "LK",
    "NP": "NP", "BG": "BD", "KZ": "KZ", "UZ": "UZ", "TX": "TM", "TI": "TJ",
}

CAMEO_ROOT_LABELS = {
    "01": "Public statement", "02": "Appeal", "03": "Intent to cooperate",
    "04": "Consultation", "05": "Diplomatic cooperation",
    "06": "Material cooperation", "07": "Aid", "08": "Yielding",
    "09": "Investigation", "10": "Demand", "11": "Disapproval",
    "12": "Rejection", "13": "Threat", "14": "Protest",
    "15": "Force posture", "16": "Reduced relations", "17": "Coercion",
    "18": "Assault", "19": "Fighting", "20": "Mass violence",
}
CONFLICT_ROOTS = {"13", "14", "15", "16", "17", "18", "19", "20"}


def fetch(url: str, timeout: int = 60, attempts: int = 5) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                chunks = []
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                data = b"".join(chunks)
                expected = resp.headers.get("Content-Length")
                if expected and len(data) != int(expected):
                    raise RuntimeError(
                        f"incomplete download: {len(data)} of {expected} bytes")
                if resp.headers.get("Content-Encoding") == "gzip":
                    import gzip
                    data = gzip.decompress(data)
                return data
        except Exception as err:  # transient upstream failures are expected
            last_err = err
            if attempt < attempts - 1:
                time.sleep(2 + attempt * 3)
    raise RuntimeError(f"fetch failed for {url}: {last_err}")


def parse_lastupdate(text: str) -> dict:
    """Return {kind: {size, md5, url, batch}} from lastupdate.txt."""
    out = {}
    for line in text.strip().splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        size, md5, url = parts
        name = url.rsplit("/", 1)[-1]
        batch = name.split(".")[0]
        if name.endswith(".export.CSV.zip"):
            kind = "export"
        elif name.endswith(".mentions.CSV.zip"):
            kind = "mentions"
        elif name.endswith(".gkg.csv.zip"):
            kind = "gkg"
        else:
            continue
        out[kind] = {"size": int(size), "md5": md5, "url": url, "batch": batch}
    if not {"export", "mentions", "gkg"} <= out.keys():
        raise ValueError(f"unexpected lastupdate.txt contents: {text[:200]!r}")
    return out


def batch_timestamps(newest: str, count: int) -> list[str]:
    dt = datetime.strptime(newest, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return [
        (dt - timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S")
        for i in reversed(range(count))
    ]


def read_zip_rows(data: bytes, expected_md5: str | None = None):
    if expected_md5 and hashlib.md5(data).hexdigest() != expected_md5:
        raise ValueError("MD5 mismatch on downloaded GDELT file")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as fh:
            text = io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline="")
            yield from csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE)


def safe_float(value: str, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: str, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def clean_text(value: str, limit: int = 160) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value or "").strip()
    return value[:limit]


def safe_url(value: str) -> str | None:
    value = (value or "").strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value[:500]


def domain_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def iso_country(fips: str) -> str:
    fips = (fips or "").strip().upper()
    return FIPS_TO_ISO.get(fips, fips)


def parse_event(row: list[str]) -> dict | None:
    if len(row) < 61:
        return None
    lat = safe_float(row[56], float("nan"))
    lon = safe_float(row[57], float("nan"))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        lat = lon = None
    return {
        "id": row[0],
        "actor1": clean_text(row[6].title(), 80),
        "actor1Country": iso_country(row[7]),
        "actor2": clean_text(row[16].title(), 80),
        "actor2Country": iso_country(row[17]),
        "eventCode": row[26],
        "rootCode": row[28].zfill(2),
        "quadClass": safe_int(row[29]),
        "goldstein": safe_float(row[30]),
        "numMentions": safe_int(row[31]),
        "numSources": safe_int(row[32]),
        "numArticles": safe_int(row[33]),
        "avgTone": safe_float(row[34]),
        "geoType": safe_int(row[51]),
        "place": clean_text(row[52], 100),
        "country": iso_country(row[53]),
        "admin1": clean_text(row[54], 40),
        "lat": lat,
        "lon": lon,
        "dateAdded": row[59],
        "sourceUrl": safe_url(row[60]),
    }


def parse_mention(row: list[str]) -> dict | None:
    if len(row) < 16:
        return None
    url = safe_url(row[5])
    return {
        "eventId": row[0],
        "mentionTime": row[2],
        "source": clean_text(row[4], 80),
        "url": url,
        "confidence": safe_int(row[11]),
        "docTone": safe_float(row[13]),
    }


def split_gkg_list(value: str, limit: int = 12) -> list[str]:
    items = []
    for part in (value or "").split(";"):
        item = clean_text(part.split(",")[0], 80)
        if item and item not in items:
            items.append(item)
        if len(items) >= limit:
            break
    return items


def cluster_key(event: dict) -> tuple:
    actors = tuple(sorted(a for a in (event["actor1"], event["actor2"]) if a))
    if event["lat"] is not None:
        cell = (round(event["lat"] * 2) / 2, round(event["lon"] * 2) / 2)
    else:
        cell = (event["country"], event["admin1"])
    return (actors, event["rootCode"], cell)


def score_cluster(cluster: dict) -> dict:
    mentions = cluster["mentionCount"]
    domains = len(cluster["domains"])
    anomaly = min(100, round(18 * math.log10(mentions + 1) + 6 * math.log10(domains + 1)))
    impact = 35
    if cluster["quadClass"] >= 4:
        impact += 35
    elif cluster["quadClass"] == 3:
        impact += 20
    impact += min(25, max(0, -cluster["goldstein"]) * 2.5)
    if cluster["rootCode"] in {"18", "19", "20"}:
        impact += 10
    impact = min(100, round(impact))
    corroboration = min(100, round(22 * math.log10(domains + 1) + 10 * math.log10(mentions + 1)))
    recency = 90  # Phase 0 publishes only the newest batches.
    rank = round(0.35 * anomaly + 0.25 * impact + 0.30 * corroboration + 0.10 * recency)
    return {"anomaly": anomaly, "impact": impact, "corroboration": corroboration,
            "recency": recency, "rank": rank}


def band_for(rank: int, domains: int, mentions: int) -> str:
    if rank >= 70 and domains >= 5 and mentions >= 20:
        return "high"
    if rank >= 45 and domains >= 3:
        return "elevated"
    return "watch"


def build_incidents(events: list[dict], mentions: list[dict]) -> list[dict]:
    mentions_by_event: dict[str, list[dict]] = defaultdict(list)
    for mention in mentions:
        mentions_by_event[mention["eventId"]].append(mention)

    clusters: dict[tuple, dict] = {}
    for event in events:
        if event["rootCode"] not in CONFLICT_ROOTS and event["goldstein"] > -5:
            continue
        key = cluster_key(event)
        cluster = clusters.setdefault(key, {
            "events": [], "domains": set(), "sources": [],
            "mentionCount": 0, "tones": [],
        })
        cluster["events"].append(event)
        cluster["mentionCount"] += max(event["numMentions"], 1)
        cluster["tones"].append(event["avgTone"])
        for mention in mentions_by_event.get(event["id"], []):
            if mention["url"]:
                cluster["domains"].add(domain_of(mention["url"]))
                cluster["sources"].append(mention)
        if event["sourceUrl"]:
            cluster["domains"].add(domain_of(event["sourceUrl"]))

    incidents = []
    for key, cluster in clusters.items():
        rep = max(cluster["events"], key=lambda e: (e["numSources"], e["numMentions"]))
        domains = cluster["domains"]
        if len(domains) < 2 and cluster["mentionCount"] < 5:
            continue
        reported_sources = max(e["numSources"] for e in cluster["events"])
        effective_domains = max(len(domains), reported_sources)
        merged = {
            "quadClass": max(e["quadClass"] for e in cluster["events"]),
            "goldstein": min(e["goldstein"] for e in cluster["events"]),
            "rootCode": rep["rootCode"],
            "mentionCount": cluster["mentionCount"],
            "domains": set(range(effective_domains)),
        }
        scores = score_cluster(merged)
        label = CAMEO_ROOT_LABELS.get(rep["rootCode"], "Reported activity")
        place = rep["place"] or rep["country"] or "unknown location"
        actors = [a for a in (rep["actor1"], rep["actor2"]) if a]
        precision = {1: "country", 2: "state", 3: "city", 4: "city", 5: "exact"}.get(rep["geoType"], "unknown")
        title = (f"{label} reported near {place}" if precision in {"city", "exact"}
                 else f"{label} reported in {place}")
        seen_domains: set[str] = set()
        sources = []
        for mention in sorted(cluster["sources"], key=lambda m: -m["confidence"]):
            domain = domain_of(mention["url"])
            if domain in seen_domains:
                continue
            seen_domains.add(domain)
            sources.append({"domain": domain, "url": mention["url"],
                            "tone": round(mention["docTone"], 2)})
            if len(sources) >= 8:
                break
        if not sources and rep["sourceUrl"]:
            sources.append({"domain": domain_of(rep["sourceUrl"]),
                            "url": rep["sourceUrl"], "tone": round(rep["avgTone"], 2)})
        incidents.append({
            "id": "inc_" + hashlib.sha1(repr(key).encode()).hexdigest()[:12],
            "title": title,
            "statusBand": band_for(scores["rank"], effective_domains, cluster["mentionCount"]),
            "location": {"name": place, "countryCode": rep["country"],
                         "admin1": rep["admin1"], "lat": rep["lat"], "lon": rep["lon"],
                         "precision": precision},
            "actors": actors,
            "actorCountries": sorted({rep["actor1Country"], rep["actor2Country"]} - {""}),
            "eventFamily": label,
            "rootCode": rep["rootCode"],
            "themes": [],
            "entities": {"people": [], "organisations": []},
            "counts": {"events": len(cluster["events"]),
                       "mentions": cluster["mentionCount"],
                       "independentDomains": len(domains),
                       "reportedSources": reported_sources},
            "tone": {"average": round(sum(cluster["tones"]) / len(cluster["tones"]), 2)},
            "goldstein": rep["goldstein"],
            "scores": scores,
            "reasons": [
                f"{cluster['mentionCount']} mentions; {len(domains)} domains observed in snapshot, {reported_sources} sources reported by GDELT",
                f"CAMEO family: {label}; Goldstein {rep['goldstein']}",
                "Anomaly score is provisional until 14 days of baselines accumulate",
            ],
            "sources": sources,
            "caveats": ["Machine-coded from news coverage",
                        f"Location precision: {precision}"],
            "_sourceUrls": {s["url"] for s in sources},
        })
    incidents.sort(key=lambda i: -i["scores"]["rank"])
    return incidents[:MAX_INCIDENTS]


def enrich_from_gkg(incidents: list[dict], gkg_rows) -> int:
    by_url: dict[str, dict] = {}
    for incident in incidents:
        for url in incident["_sourceUrls"]:
            by_url[url] = incident
    matched = 0
    for row in gkg_rows:
        if len(row) < 27:
            continue
        incident = by_url.get((row[4] or "").strip())
        if not incident:
            continue
        matched += 1
        for theme in split_gkg_list(row[7]):
            if theme not in incident["themes"]:
                incident["themes"].append(theme)
        for person in split_gkg_list(row[11], 8):
            if person.title() not in incident["entities"]["people"]:
                incident["entities"]["people"].append(person.title())
        for org in split_gkg_list(row[13], 8):
            if org.title() not in incident["entities"]["organisations"]:
                incident["entities"]["organisations"].append(org.title())
        incident["themes"] = incident["themes"][:12]
        incident["entities"]["people"] = incident["entities"]["people"][:8]
        incident["entities"]["organisations"] = incident["entities"]["organisations"][:8]
    return matched


def country_aggregates(events: list[dict]) -> list[dict]:
    counts: Counter = Counter()
    conflict: Counter = Counter()
    tones: defaultdict[str, list[float]] = defaultdict(list)
    for event in events:
        if not event["country"]:
            continue
        counts[event["country"]] += 1
        if event["quadClass"] >= 3:
            conflict[event["country"]] += 1
        tones[event["country"]].append(event["avgTone"])
    return [
        {"countryCode": country, "events": count,
         "conflictEvents": conflict[country],
         "averageTone": round(sum(tones[country]) / len(tones[country]), 2)}
        for country, count in counts.most_common(80)
    ]


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")


def run(batches: int, out_dir: Path, state_path: Path) -> dict:
    started = time.time()
    latest = parse_lastupdate(fetch(LASTUPDATE_URL).decode("utf-8", "replace"))
    newest = latest["export"]["batch"]
    timestamps = batch_timestamps(newest, batches)

    events: list[dict] = []
    mentions: list[dict] = []
    health_sources = {}
    for kind, parser, sink in (("export", parse_event, events),
                               ("mentions", parse_mention, mentions)):
        rows_in = rows_kept = 0
        missing = []
        succeeded = []
        errors = {}
        # Step back to older batches when the newest files are not yet
        # published or downloads fail, rather than republishing stale data.
        candidates = list(reversed(batch_timestamps(newest, batches + 8)))
        for ts in candidates:
            if len(succeeded) >= batches:
                break
            url = BATCH_URL.format(ts=ts, kind=f"{kind}.CSV" if kind != "gkg" else "gkg.csv")
            if ts == newest:
                url = latest[kind]["url"]
            url = url.replace("http://", "https://", 1)
            try:
                data = fetch(url)
            except RuntimeError as err:
                # One flaky batch file must not block publishing the rest;
                # health output records the gap explicitly.
                missing.append(ts)
                errors[ts] = str(err)[:200]
                continue
            md5 = latest[kind]["md5"] if ts == newest else None
            try:
                rows = list(read_zip_rows(data, md5))
            except Exception as err:
                missing.append(ts)
                errors[ts] = str(err)[:200]
                continue
            succeeded.append(ts)
            for row in rows:
                rows_in += 1
                parsed = parser(row)
                if parsed:
                    sink.append(parsed)
                    rows_kept += 1
        if not succeeded:
            raise RuntimeError(
                f"all GDELT {kind} batches failed: {missing}; errors: {errors}")
        health_sources[f"gdelt-{kind}"] = {
            "status": "degraded" if missing else "ok",
            "rowsIn": rows_in, "rowsKept": rows_kept,
            "missingBatches": missing,
            "errors": errors,
            "dataAsOf": max(succeeded),
            "licence": "GDELT Project, citation required",
        }

    incidents = build_incidents(events, mentions)

    gkg_matched = 0
    gkg_rows = 0
    gkg_missing = []
    for ts in timestamps:
        url = latest["gkg"]["url"] if ts == newest else BATCH_URL.format(ts=ts, kind="gkg.csv")
        url = url.replace("http://", "https://", 1)
        try:
            data = fetch(url)
        except RuntimeError:
            # GKG enrichment is valuable but optional; a missing older GKG
            # file must not block publishing Events/Mentions incidents.
            gkg_missing.append(ts)
            continue
        md5 = latest["gkg"]["md5"] if ts == newest else None

        def counting(rows):
            nonlocal gkg_rows
            for row in rows:
                gkg_rows += 1
                yield row

        gkg_matched += enrich_from_gkg(incidents, counting(read_zip_rows(data, md5)))
    health_sources["gdelt-gkg"] = {
        "status": "degraded" if gkg_missing else "ok",
        "rowsIn": gkg_rows, "rowsKept": gkg_matched,
        "missingBatches": gkg_missing,
        "dataAsOf": newest, "licence": "GDELT Project, citation required",
    }
    for incident in incidents:
        incident.pop("_sourceUrls", None)

    from pipeline import history as history_module
    from pipeline import layers as layer_module

    disasters, eonet_health = layer_module.fetch_eonet()
    gdacs, gdacs_health = layer_module.fetch_gdacs()
    disasters = gdacs + disasters
    aircraft, aircraft_health = layer_module.fetch_aircraft()
    gps, gps_health = layer_module.fetch_gps_interference()
    satellites, satellite_health = layer_module.fetch_satellites()
    conflict, conflict_health = layer_module.fetch_conflict_context()
    thermal, firms_health = layer_module.fetch_firms()
    health_sources.update({
        "nasa-eonet": eonet_health,
        "gdacs": gdacs_health,
        "adsb-lol": aircraft_health,
        "gps-interference": gps_health,
        "celestrak": satellite_health,
        "ucdp": conflict_health,
        "nasa-firms": firms_health,
    })
    layer_module.corroborate(incidents, disasters, aircraft, gps, conflict, thermal)

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data_as_of = datetime.strptime(newest, "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {"schemaVersion": SCHEMA_VERSION, "generatedAt": generated_at,
            "dataAsOf": data_as_of, "batches": timestamps,
            "attribution": "Data: The GDELT Project (gdeltproject.org)"}

    aggregates = country_aggregates(events)
    previous_state = history_module.load_state(state_path)
    history_state = history_module.apply_baselines_and_persistence(
        incidents, previous_state, generated_at)
    history_module.add_framing(incidents)
    history_module.validate_incidents(incidents)
    snapshot = history_module.make_snapshot(
        incidents, aggregates, generated_at, data_as_of)
    snapshots = (history_state["snapshots"] + [snapshot])[
        -history_module.MAX_SNAPSHOTS:]
    write_json(out_dir / "incidents.json", {**meta, "incidents": incidents})
    write_json(out_dir / "history.json", {
        **meta,
        "baselineStatus": "accumulating" if history_state["baselineReady"]
        else "provisional",
        "snapshotCount": len(snapshots),
        "snapshots": snapshots,
    })
    write_json(out_dir / "graph.json",
               {**meta, **history_module.build_graph(incidents)})
    write_json(out_dir / "aggregates.json", {**meta, "countries": aggregates})
    write_json(out_dir / "layers.json", {
        **meta,
        "disasters": disasters,
        "aircraft": aircraft,
        "gpsInterference": gps,
        "conflictContext": conflict,
        "satellites": satellites,
        "thermal": thermal,
    })
    write_json(out_dir / "brief.json",
               {**meta, **layer_module.build_brief(
                   incidents, aggregates, generated_at, data_as_of)})
    (out_dir / "feed.xml").write_text(
        layer_module.build_rss(incidents, generated_at), encoding="utf-8")
    degraded = any(s.get("status") == "degraded" for s in health_sources.values())
    health = {**meta, "status": "degraded" if degraded else "ok",
              "durationSeconds": round(time.time() - started, 2),
              "sources": health_sources,
              "counts": {"events": len(events), "mentions": len(mentions),
                         "incidents": len(incidents),
                         "disasters": len(disasters), "aircraft": len(aircraft),
                         "gpsCells": len(gps), "satellites": len(satellites),
                         "thermal": len(thermal), "snapshots": len(snapshots)}}
    write_json(out_dir / "health.json", health)
    write_json(out_dir / "manifest.json", {**meta, "files": [
        "incidents.json", "aggregates.json", "layers.json", "brief.json",
        "history.json", "graph.json", "feed.xml", "health.json"]})

    state = {"schemaVersion": SCHEMA_VERSION, "lastBatch": newest,
             "updatedAt": generated_at,
             "baselineStatus": "accumulating" if history_state["baselineReady"]
             else "provisional",
             "snapshots": snapshots, "tracked": history_state["tracked"]}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return health


PREVIOUS_DATA_URL = "https://jazyac.github.io/Watchfloor/data"


def publish_previous(out_dir: Path, error: Exception) -> dict:
    """Republish the last good snapshot when GDELT ingestion fails entirely.

    This keeps site fixes deployable during upstream outages and keeps the
    previous data live, clearly marked degraded/stale in health output.
    """
    payloads = {}
    for name in ("incidents.json", "aggregates.json", "health.json", "manifest.json",
                 "layers.json", "brief.json", "history.json", "graph.json"):
        try:
            payloads[name] = json.loads(
                fetch(f"{PREVIOUS_DATA_URL}/{name}").decode("utf-8"))
        except Exception:
            if name in {"layers.json", "brief.json", "history.json", "graph.json"}:
                continue
            raise
    try:
        feed = fetch(f"{PREVIOUS_DATA_URL}/feed.xml").decode("utf-8")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "feed.xml").write_text(feed, encoding="utf-8")
    except Exception:
        pass
    health = payloads["health.json"]
    health["status"] = "degraded"
    health["fallback"] = {
        "reason": f"GDELT ingestion failed; republished previous snapshot: {error}",
        "previousGeneratedAt": health.get("generatedAt"),
    }
    payloads["health.json"] = health
    for name, payload in payloads.items():
        write_json(out_dir / name, payload)
    return health


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batches", type=int, default=2,
                        help="number of 15-minute GDELT batches to process")
    parser.add_argument("--out", type=Path, default=ROOT / "site" / "data")
    parser.add_argument("--state", type=Path, default=ROOT / "state" / "state.json")
    args = parser.parse_args(argv)
    if not 1 <= args.batches <= 8:
        parser.error("--batches must be between 1 and 8")
    try:
        health = run(args.batches, args.out, args.state)
    except Exception as err:
        import traceback
        traceback.print_exc()
        print(f"Ingestion failed ({err}); republishing previous snapshot",
              file=sys.stderr)
        health = publish_previous(args.out, err)
        args.state.parent.mkdir(parents=True, exist_ok=True)
        if not args.state.exists():
            args.state.write_text(json.dumps({
                "schemaVersion": SCHEMA_VERSION,
                "baselineStatus": "provisional",
                "fallback": True,
            }, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(health, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
