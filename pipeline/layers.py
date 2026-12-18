"""Phase 1 corroboration layers for Watchfloor.

Each fetcher returns (items, health) and never raises: a failed layer is
reported degraded in health output and omitted, rather than blocking the
whole publish. Raw upstream payloads are reduced to compact records.
"""
from __future__ import annotations

import csv as _csv
import json
import math
import sys as _sys

_csv.field_size_limit(min(_sys.maxsize, 2**31 - 1))
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from pipeline.run import clean_text, fetch, safe_float, safe_int, safe_url

EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&days=30&limit=100"
GDACS_RSS_URL = "https://www.gdacs.org/xml/rss.xml"
ADSB_MIL_URL = "https://api.adsb.lol/v2/mil"
CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP=resource&FORMAT=csv"
GPS_URL = "https://api.gpsinterference.com/v1/interference/latest"
UCDP_DOWNLOADS_URL = "https://ucdp.uu.se/downloads/"


def _health(status: str, rows_in: int, rows_kept: int, licence: str,
            error: str | None = None) -> dict:
    health = {
        "status": status,
        "rowsIn": rows_in,
        "rowsKept": rows_kept,
        "dataAsOf": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"),
        "licence": licence,
    }
    if error:
        health["error"] = error[:200]
    return health


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def fetch_eonet() -> tuple[list[dict], dict]:
    licence = "NASA EONET public data, attribution required"
    try:
        payload = json.loads(fetch(EONET_URL, timeout=25).decode("utf-8", "replace"))
        items = []
        for event in payload.get("events", []):
            geometries = event.get("geometry") or []
            if not geometries:
                continue
            latest = geometries[-1]
            coords = latest.get("coordinates") or []
            if latest.get("type") == "Point" and len(coords) >= 2:
                lon, lat = coords[0], coords[1]
            elif coords and isinstance(coords[0], list):
                flat = []

                def walk(node):
                    if isinstance(node, list) and node and isinstance(node[0], (int, float)):
                        flat.append(node)
                    elif isinstance(node, list):
                        for child in node:
                            walk(child)

                walk(coords)
                if not flat:
                    continue
                lon = sum(p[0] for p in flat) / len(flat)
                lat = sum(p[1] for p in flat) / len(flat)
            else:
                continue
            categories = [c.get("title", "") for c in event.get("categories", [])]
            items.append({
                "id": event.get("id", ""),
                "title": clean_text(event.get("title", ""), 140),
                "category": clean_text(categories[0] if categories else "", 60),
                "lat": round(float(lat), 4),
                "lon": round(float(lon), 4),
                "date": latest.get("date", ""),
                "url": safe_url((event.get("sources") or [{}])[0].get("url", "")),
                "source": "NASA EONET",
            })
        return items[:200], _health("ok", len(payload.get("events", [])),
                                     len(items), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


GDACS_NS = {
    "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
    "georss": "http://www.georss.org/georss",
    "gdacs": "http://www.gdacs.org",
}


def fetch_gdacs() -> tuple[list[dict], dict]:
    licence = "GDACS (European Commission JRC / UN OCHA), attribution required"
    try:
        root = ET.fromstring(fetch(GDACS_RSS_URL, timeout=25))
        items = []
        entries = root.findall(".//item")
        for entry in entries:
            def text(tag, ns=None):
                node = entry.find(tag, ns or {})
                return clean_text(node.text or "", 160) if node is not None else ""

            point = text("georss:point", GDACS_NS).split()
            if len(point) == 2:
                lat = safe_float(point[0], float("nan"))
                lon = safe_float(point[1], float("nan"))
            else:
                lat = safe_float(text("geo:lat", GDACS_NS), float("nan"))
                lon = safe_float(text("geo:long", GDACS_NS), float("nan"))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            items.append({
                "id": text("gdacs:eventid", GDACS_NS),
                "title": text("title"),
                "eventType": text("gdacs:eventtype", GDACS_NS),
                "alertLevel": text("gdacs:alertlevel", GDACS_NS),
                "country": text("gdacs:country", GDACS_NS),
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "fromDate": text("gdacs:fromdate", GDACS_NS),
                "toDate": text("gdacs:todate", GDACS_NS),
                "url": safe_url(text("link")),
                "source": "GDACS",
            })
        # Orange/red first, then most recent in feed order.
        order = {"Red": 0, "Orange": 1, "Green": 2}
        items.sort(key=lambda i: order.get(i["alertLevel"], 3))
        return items[:150], _health("ok", len(entries), len(items), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


def fetch_aircraft() -> tuple[list[dict], dict]:
    licence = "adsb.lol, ODbL 1.0 attribution and share-alike"
    try:
        payload = json.loads(fetch(ADSB_MIL_URL, timeout=20).decode("utf-8", "replace"))
        aircraft = payload.get("ac") or []
        items = []
        for ac in aircraft:
            lat, lon = ac.get("lat"), ac.get("lon")
            if lat is None or lon is None:
                continue
            items.append({
                "hex": clean_text(str(ac.get("hex", "")), 12),
                "flight": clean_text(str(ac.get("flight", "")).strip(), 20),
                "registration": clean_text(str(ac.get("r", "")), 20),
                "type": clean_text(str(ac.get("t", "")), 12),
                "lat": round(float(lat), 4),
                "lon": round(float(lon), 4),
                "altitudeFt": safe_int(str(ac.get("alt_baro", 0))),
                "groundSpeedKt": round(safe_float(str(ac.get("gs", 0))), 1),
                "track": round(safe_float(str(ac.get("track", 0))), 1),
                "squawk": clean_text(str(ac.get("squawk", "")), 8),
                "emergency": clean_text(str(ac.get("emergency", "none")), 20),
                "source": "adsb.lol",
            })
        items.sort(key=lambda a: a["emergency"] == "none")
        return items[:400], _health("ok", len(aircraft), len(items), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


def fetch_gps_interference() -> tuple[list[dict], dict]:
    licence = ("Source: GPSInterference.com. Contains data from adsb.lol. "
               "ODbL v1.0. Ukraine/Russia/Iran/Israel hexagons withheld upstream")
    try:
        payload = json.loads(fetch(GPS_URL, timeout=30, attempts=2).decode("utf-8", "replace"))
        records = payload.get("hexes") or payload.get("hexagons") or []
        items = []
        for record in records:
            percent = safe_float(str(record.get("p", 0)))
            bad = safe_int(str(record.get("b", 0)))
            # Keep only meaningful interference cells (yellow and above).
            if percent < 10 or bad < 2:
                continue
            poly = record.get("poly") or []
            if not poly:
                continue
            lat = sum(point[0] for point in poly) / len(poly)
            lon = sum(point[1] for point in poly) / len(poly)
            items.append({
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "percentBad": round(percent, 1),
                "badAircraft": bad,
                "goodAircraft": safe_int(str(record.get("g", 0))),
                "level": clean_text(str(record.get("c", "")), 20),
                "date": clean_text(str(payload.get("history_date", "")), 20),
                "source": "GPSInterference",
            })
        items.sort(key=lambda i: -i["percentBad"])
        return items[:1500], _health("ok", len(records), len(items), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


def fetch_satellites() -> tuple[list[dict], dict]:
    licence = "CelesTrak orbital elements (Dr T.S. Kelso), attribution required"
    try:
        # CelesTrak policy: fetch at most once per update, stop on error.
        # Single attempt only, no retry loop.
        import urllib.request
        from pipeline.run import USER_AGENT
        req = urllib.request.Request(
            CELESTRAK_URL, headers={"User-Agent": USER_AGENT,
                                    "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                import gzip
                raw = gzip.decompress(raw)
        import csv
        import io
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))))
        items = []
        for row in rows:
            items.append({
                "name": clean_text(row.get("OBJECT_NAME", ""), 60),
                "noradId": clean_text(row.get("NORAD_CAT_ID", ""), 10),
                "epoch": clean_text(row.get("EPOCH", ""), 32),
                "omm": {k: row.get(k, "") for k in (
                    "OBJECT_NAME", "OBJECT_ID", "EPOCH", "MEAN_MOTION",
                    "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
                    "ARG_OF_PERICENTER", "MEAN_ANOMALY", "EPHEMERIS_TYPE",
                    "CLASSIFICATION_TYPE", "NORAD_CAT_ID", "ELEMENT_SET_NO",
                    "REV_AT_EPOCH", "BSTAR", "MEAN_MOTION_DOT",
                    "MEAN_MOTION_DDOT")},
            })
        if not items:
            return [], _health("degraded", len(rows), 0, licence,
                               "no OMM records parsed")
        return items[:160], _health("ok", len(rows), min(len(items), 160), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


def fetch_conflict_context() -> tuple[list[dict], dict]:
    """UCDP GED candidate events aggregated by country (monthly, preliminary)."""
    licence = "UCDP GED, CC BY 4.0 (Hegre et al. 2020)"
    try:
        import csv
        import io
        import re
        from collections import Counter

        index = fetch(UCDP_DOWNLOADS_URL, timeout=25).decode("utf-8", "replace")
        match = re.search(r'href="([^"]*GEDEvent_v[^"]*\.csv)"', index)
        if not match:
            return [], _health("degraded", 0, 0, licence,
                               "candidate CSV link not found")
        url = match.group(1)
        if url.startswith("/"):
            url = "https://ucdp.uu.se" + url
        elif not url.startswith("http"):
            url = "https://ucdp.uu.se/downloads/" + url
        text = fetch(url, timeout=60).decode("utf-8", "replace")
        counts: Counter = Counter()
        deaths: Counter = Counter()
        latest: dict[str, str] = {}
        rows = 0
        for row in csv.DictReader(io.StringIO(text)):
            rows += 1
            country = clean_text(row.get("country", ""), 80)
            if not country:
                continue
            counts[country] += 1
            deaths[country] += safe_int(row.get("best", "0"))
            date = row.get("date_start", "")
            if date > latest.get(country, ""):
                latest[country] = date
        items = [{
            "country": country,
            "events": count,
            "estimatedDeaths": deaths[country],
            "latestEventDate": latest.get(country, ""),
            "source": "UCDP GED candidate",
        } for country, count in counts.most_common(80)]
        return items, _health("ok", rows, len(items), licence)
    except Exception as err:
        return [], _health("degraded", 0, 0, licence, str(err))


def fetch_firms() -> tuple[list[dict], dict]:
    """NASA FIRMS VIIRS thermal detections; requires FIRMS_MAP_KEY env secret."""
    import csv
    import io
    import os
    licence = "NASA FIRMS active fire/thermal data, attribution required"
    key = os.environ.get("FIRMS_MAP_KEY", "").strip()
    if not key:
        return [], _health("degraded", 0, 0, licence,
                           "FIRMS_MAP_KEY secret not configured")
    last_error = "no rows returned"
    for source in ("VIIRS_NOAA20_NRT", "VIIRS_SNPP_NRT", "MODIS_NRT"):
        url = (f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/"
               f"{source}/world/2")
        try:
            text = fetch(url, timeout=90, attempts=2).decode("utf-8", "replace")
            if "Invalid MAP_KEY" in text:
                return [], _health("degraded", 0, 0, licence,
                                   "FIRMS key rejected")
            rows = list(csv.DictReader(io.StringIO(text)))
            if not rows or "latitude" not in (rows[0] or {}):
                last_error = (f"{source}: unexpected response "
                              f"{text[:120]!r}").replace(key, "***")
                continue
            items = []
            for row in rows:
                try:
                    lat, lon = float(row["latitude"]), float(row["longitude"])
                except (KeyError, TypeError, ValueError):
                    continue
                items.append({
                    "lat": round(lat, 4), "lon": round(lon, 4),
                    "brightness": safe_float(row.get("bright_ti4") or
                                             row.get("brightness") or "0"),
                    "frp": safe_float(row.get("frp", "0")),
                    "confidence": clean_text(row.get("confidence", ""), 10),
                    "acqDate": clean_text(row.get("acq_date", ""), 12),
                    "acqTime": clean_text(row.get("acq_time", ""), 8),
                    "satellite": clean_text(row.get("satellite", ""), 20),
                    "dayNight": clean_text(row.get("daynight", ""), 4),
                    "source": "NASA FIRMS",
                })
            if items:
                items.sort(key=lambda i: -i["frp"])
                return items[:3000], _health("ok", len(rows), len(items), licence)
            last_error = f"{source}: rows present but none parsed"
        except Exception as err:
            last_error = str(err).replace(key, "***")
    return [], _health("degraded", 0, 0, licence, last_error)


def corroborate(incidents: list[dict], disasters: list[dict],
                aircraft: list[dict], gps: list[dict],
                conflict: list[dict], thermal: list[dict] | None = None) -> None:
    """Attach nearby-signal corroboration to each incident in place."""
    conflict_by_country = {c["country"].lower(): c for c in conflict}
    for incident in incidents:
        loc = incident["location"]
        signals = []
        if loc.get("lat") is not None:
            nearby_disasters = [
                d for d in disasters
                if haversine_km(loc["lat"], loc["lon"], d["lat"], d["lon"]) <= 250
            ][:3]
            for disaster in nearby_disasters:
                signals.append({
                    "type": "disaster",
                    "label": f"{disaster['source']}: {disaster['title']}",
                    "distanceKm": round(haversine_km(
                        loc["lat"], loc["lon"], disaster["lat"], disaster["lon"])),
                    "url": disaster.get("url"),
                })
            nearby_aircraft = [
                a for a in aircraft
                if haversine_km(loc["lat"], loc["lon"], a["lat"], a["lon"]) <= 300
            ]
            if nearby_aircraft:
                examples = ", ".join(
                    a["flight"] or a["registration"] or a["type"]
                    for a in nearby_aircraft[:3])
                signals.append({
                    "type": "aircraft",
                    "label": (f"{len(nearby_aircraft)} military aircraft within "
                              f"300km ({examples})"),
                    "count": len(nearby_aircraft),
                })
            nearby_gps = [
                g for g in gps
                if haversine_km(loc["lat"], loc["lon"], g["lat"], g["lon"]) <= 250
            ]
            if nearby_gps:
                signals.append({
                    "type": "gps-interference",
                    "label": (f"GPS interference reported in {len(nearby_gps)} "
                              f"cells within 250km"),
                    "count": len(nearby_gps),
                })
        if thermal and loc.get("lat") is not None:
            nearby_thermal = [
                t for t in thermal
                if haversine_km(loc["lat"], loc["lon"], t["lat"], t["lon"]) <= 50
            ]
            if nearby_thermal:
                signals.append({
                    "type": "thermal",
                    "label": (f"{len(nearby_thermal)} NASA FIRMS thermal "
                              f"detections within 50km"),
                    "count": len(nearby_thermal),
                })
        context = conflict_by_country.get((loc.get("name") or "").lower())
        if context:
            signals.append({
                "type": "conflict-history",
                "label": (f"UCDP candidate data: {context['events']} organised-"
                          f"violence events in {context['country']} "
                          f"(latest {context['latestEventDate']})"),
            })
        incident["corroboration"] = signals
        if signals:
            incident["reasons"].append(
                "Corroborating signals: " + "; ".join(s["label"] for s in signals[:2]))
        else:
            incident["reasons"].append(
                "No matching disaster, aircraft or GPS signal in available feeds")


def build_brief(incidents: list[dict], aggregates: list[dict],
                generated_at: str, data_as_of: str) -> dict:
    elevated = [i for i in incidents if i["statusBand"] in {"elevated", "high"}]
    corroborated = [i for i in incidents if i.get("corroboration")]
    return {
        "generatedAt": generated_at,
        "dataAsOf": data_as_of,
        "headline": (
            f"{len(incidents)} reported activity clusters; "
            f"{len(elevated)} elevated or high; "
            f"{len(corroborated)} with corroborating open signals."
        ),
        "topIncidents": [{
            "id": i["id"], "title": i["title"], "band": i["statusBand"],
            "rank": i["scores"]["rank"], "reasons": i["reasons"][:3],
        } for i in incidents[:10]],
        "topCountries": aggregates[:10],
        "caveat": ("Template-generated from machine-coded news clusters. "
                   "Scores are signals, not confirmation."),
    }


def build_rss(incidents: list[dict], generated_at: str) -> str:
    from xml.sax.saxutils import escape

    items = []
    for incident in incidents:
        if incident["statusBand"] not in {"elevated", "high"}:
            continue
        title = escape(f"[{incident['statusBand'].upper()}] {incident['title']}")
        description = escape(" ".join(incident["reasons"][:3]))
        guid = escape(f"{incident['id']}-{incident['statusBand']}")
        items.append(
            f"<item><title>{title}</title>"
            f"<link>https://jazyac.github.io/Watchfloor/</link>"
            f"<guid isPermaLink=\"false\">{guid}</guid>"
            f"<pubDate>{generated_at}</pubDate>"
            f"<description>{description}</description></item>"
        )
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\"><channel>"
        "<title>Watchfloor elevated incidents</title>"
        "<link>https://jazyac.github.io/Watchfloor/</link>"
        "<description>Elevated reported activity clusters from open data. "
        "Machine-coded signals, not confirmed events.</description>"
        + "".join(items[:50])
        + "</channel></rss>\n"
    )
