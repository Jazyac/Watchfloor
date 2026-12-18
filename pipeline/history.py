"""Phase 2 history, baselines, persistence, graph and framing.

History lives inside state.json on the data branch (the workflow already
restores/saves that one file), capped so it stays small.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

MAX_SNAPSHOTS = 96          # ~48 hours at 30-minute cadence
MAX_TRACKED = 1000

TLD_COUNTRY = {
    "nz": "NZ", "au": "AU", "uk": "GB", "ca": "CA", "in": "IN", "pk": "PK",
    "ua": "UA", "ru": "RU", "cn": "CN", "tw": "TW", "jp": "JP", "kr": "KR",
    "il": "IL", "ir": "IR", "tr": "TR", "de": "DE", "fr": "FR", "es": "ES",
    "it": "IT", "za": "ZA", "ng": "NG", "ke": "KE", "eg": "EG", "sa": "SA",
    "ae": "AE", "qa": "QA", "id": "ID", "my": "MY", "sg": "SG", "ph": "PH",
    "th": "TH", "vn": "VN", "br": "BR", "mx": "MX", "ar": "AR", "cl": "CL",
    "co": "CO", "pl": "PL", "se": "SE", "no": "NO", "fi": "FI", "dk": "DK",
    "nl": "NL", "be": "BE", "ch": "CH", "at": "AT", "ie": "IE", "pt": "PT",
    "gr": "GR", "cz": "CZ", "hu": "HU", "ro": "RO", "bg": "BG", "rs": "RS",
    "hr": "HR", "sk": "SK", "lt": "LT", "lv": "LV", "ee": "EE", "by": "BY",
    "kz": "KZ", "uz": "UZ", "af": "AF", "iq": "IQ", "sy": "SY", "lb": "LB",
    "ye": "YE", "jo": "JO", "kw": "KW", "om": "OM", "bd": "BD", "lk": "LK",
    "np": "NP", "mm": "MM", "kh": "KH", "fj": "FJ", "pg": "PG",
}
KNOWN_DOMAIN_COUNTRY = {
    "bbc.com": "GB", "bbc.co.uk": "GB", "reuters.com": "GB",
    "apnews.com": "US", "nytimes.com": "US", "washingtonpost.com": "US",
    "cnn.com": "US", "foxnews.com": "US", "nbcnews.com": "US",
    "abcnews.go.com": "US", "cbsnews.com": "US", "usatoday.com": "US",
    "aljazeera.com": "QA", "rt.com": "RU", "tass.com": "RU",
    "xinhua.net": "CN", "globaltimes.cn": "CN", "scmp.com": "HK",
    "timesofindia.indiatimes.com": "IN", "dawn.com": "PK",
    "haaretz.com": "IL", "timesofisrael.com": "IL", "kyivpost.com": "UA",
    "pravda.com.ua": "UA", "stuff.co.nz": "NZ", "nzherald.co.nz": "NZ",
    "rnz.co.nz": "NZ", "abc.net.au": "AU", "smh.com.au": "AU",
}


def load_state(state_path: Path) -> dict:
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def domain_country(domain: str) -> str:
    domain = (domain or "").lower()
    if domain in KNOWN_DOMAIN_COUNTRY:
        return KNOWN_DOMAIN_COUNTRY[domain]
    parts = domain.split(".")
    if len(parts) >= 2 and parts[-1] in TLD_COUNTRY:
        return TLD_COUNTRY[parts[-1]]
    if parts and parts[-1] in {"com", "org", "net", "gov", "edu"}:
        return "US/global"
    return "unknown"


def add_framing(incidents: list[dict]) -> None:
    for incident in incidents:
        groups: dict[str, dict] = {}
        for source in incident["sources"]:
            country = domain_country(source["domain"])
            group = groups.setdefault(country, {"country": country, "sources": 0,
                                                "tones": []})
            group["sources"] += 1
            group["tones"].append(source["tone"])
        incident["framing"] = sorted(
            ({"country": g["country"], "sources": g["sources"],
              "averageTone": round(sum(g["tones"]) / len(g["tones"]), 2)}
             for g in groups.values()),
            key=lambda g: -g["sources"])


def build_graph(incidents: list[dict]) -> dict:
    weights: Counter = Counter()
    kinds: dict[str, str] = {}
    edges: Counter = Counter()
    for incident in incidents[:120]:
        names = []
        for actor in incident["actors"]:
            names.append((actor, "actor"))
        for org in incident["entities"]["organisations"][:6]:
            names.append((org, "organisation"))
        for person in incident["entities"]["people"][:6]:
            names.append((person, "person"))
        for theme in incident["themes"][:4]:
            names.append((theme, "theme"))
        unique = []
        seen = set()
        for name, kind in names:
            key = name.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            unique.append(name)
            weights[name] += 1
            kinds[name] = kind
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                edges[tuple(sorted((unique[i], unique[j])))] += 1
    top = {name for name, _ in weights.most_common(60)}
    return {
        "nodes": [{"id": name, "kind": kinds[name], "weight": weights[name]}
                  for name in top],
        "edges": [{"source": a, "target": b, "weight": w}
                  for (a, b), w in edges.most_common(300)
                  if a in top and b in top][:150],
        "caveat": "Co-mention in news coverage, not proven relationships.",
    }


def robust_z(value: float, history: list[float]) -> float | None:
    if len(history) < 8:
        return None
    median = statistics.median(history)
    mad = statistics.median([abs(x - median) for x in history])
    mad = max(mad, 1.0, median * 0.1)
    return 0.6745 * (value - median) / mad


def apply_baselines_and_persistence(incidents: list[dict], state: dict,
                                    generated_at: str) -> dict:
    snapshots = state.get("snapshots", [])
    tracked = state.get("tracked", {})

    country_history: dict[str, list[float]] = defaultdict(list)
    for snapshot in snapshots:
        for country, mentions in snapshot.get("countryMentions", {}).items():
            country_history[country].append(mentions)

    previous = {}
    if snapshots:
        previous = {i["id"]: i for i in snapshots[-1].get("incidents", [])}

    baseline_ready = len(snapshots) >= 8
    for incident in incidents:
        country = incident["location"]["countryCode"]
        z = robust_z(incident["counts"]["mentions"],
                     country_history.get(country, []))
        if z is not None:
            baseline_anomaly = max(0, min(100, round(50 + 14 * z)))
            incident["scores"]["anomaly"] = round(
                0.5 * incident["scores"]["anomaly"] + 0.5 * baseline_anomaly)
            incident["scores"]["rank"] = round(
                0.35 * incident["scores"]["anomaly"]
                + 0.25 * incident["scores"]["impact"]
                + 0.30 * incident["scores"]["corroboration"]
                + 0.10 * incident["scores"]["recency"])
            incident["baseline"] = {"status": "14-day accumulating",
                                    "countryZ": round(z, 2),
                                    "snapshots": len(snapshots)}
            incident["reasons"] = [
                r for r in incident["reasons"]
                if "provisional" not in r] + [
                f"Country mention volume z-score {z:.1f} vs {len(snapshots)} prior snapshots"]
        else:
            incident["baseline"] = {"status": "provisional",
                                    "snapshots": len(snapshots)}

        record = tracked.get(incident["id"])
        if record is None:
            record = {"firstSeen": generated_at, "peakRank": incident["scores"]["rank"]}
            tracked[incident["id"]] = record
        record["lastSeen"] = generated_at
        record["peakRank"] = max(record.get("peakRank", 0), incident["scores"]["rank"])
        prev = previous.get(incident["id"])
        incident["persistence"] = {
            "firstSeen": record["firstSeen"],
            "peakRank": record["peakRank"],
            "isNew": prev is None,
            "mentionChange": (incident["counts"]["mentions"] - prev["mentions"])
            if prev else None,
            "previousBand": prev["band"] if prev else None,
        }

    incidents.sort(key=lambda i: -i["scores"]["rank"])
    if len(tracked) > MAX_TRACKED:
        oldest = sorted(tracked.items(), key=lambda kv: kv[1].get("lastSeen", ""))
        for key, _ in oldest[:len(tracked) - MAX_TRACKED]:
            tracked.pop(key, None)
    return {"snapshots": snapshots, "tracked": tracked,
            "baselineReady": baseline_ready}


def make_snapshot(incidents: list[dict], aggregates: list[dict],
                  generated_at: str, data_as_of: str) -> dict:
    country_mentions: Counter = Counter()
    for incident in incidents:
        country_mentions[incident["location"]["countryCode"]] += \
            incident["counts"]["mentions"]
    return {
        "at": generated_at,
        "dataAsOf": data_as_of,
        "totals": {
            "incidents": len(incidents),
            "elevated": sum(1 for i in incidents
                            if i["statusBand"] in {"elevated", "high"}),
            "mentions": sum(i["counts"]["mentions"] for i in incidents),
        },
        "countryMentions": dict(country_mentions.most_common(60)),
        "topCountries": aggregates[:15],
        "incidents": [{
            "id": i["id"], "title": i["title"], "band": i["statusBand"],
            "rank": i["scores"]["rank"], "mentions": i["counts"]["mentions"],
            "country": i["location"]["countryCode"],
        } for i in incidents[:60]],
    }


def validate_incidents(incidents: list[dict]) -> None:
    for incident in incidents:
        loc = incident["location"]
        if loc["lat"] is not None and not (-90 <= loc["lat"] <= 90
                                           and -180 <= loc["lon"] <= 180):
            raise ValueError(f"invalid coordinates in {incident['id']}")
        for source in incident["sources"]:
            if not source["url"].startswith(("https://", "http://")):
                raise ValueError(f"unsafe source URL in {incident['id']}")
        if not incident["reasons"] or not incident["caveats"]:
            raise ValueError(f"missing provenance in {incident['id']}")
