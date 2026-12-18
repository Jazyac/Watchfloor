import unittest

from pipeline.run import (
    band_for, batch_timestamps, build_incidents, iso_country,
    parse_event, parse_lastupdate, safe_url,
)


def event_row(**overrides):
    row = [""] * 61
    values = {
        0: "123", 6: "UKRAINE", 7: "UP", 16: "RUSSIA", 17: "RS",
        26: "190", 28: "19", 29: "4", 30: "-10", 31: "40", 32: "12",
        33: "20", 34: "-4.5", 51: "3", 52: "Kharkiv, Ukraine", 53: "UP",
        54: "UP63", 56: "49.99", 57: "36.23", 59: "20261218000000",
        60: "https://example.com/story",
    }
    values.update(overrides)
    for idx, value in values.items():
        row[idx] = value
    return row


class PipelineTests(unittest.TestCase):
    def test_parse_lastupdate(self):
        text = (
            "91845 abc http://data.gdeltproject.org/gdeltv2/20261217114500.export.CSV.zip\n"
            "107896 def http://data.gdeltproject.org/gdeltv2/20261217114500.mentions.CSV.zip\n"
            "4224272 ghi http://data.gdeltproject.org/gdeltv2/20261217114500.gkg.csv.zip\n"
        )
        parsed = parse_lastupdate(text)
        self.assertEqual(parsed["export"]["batch"], "20261217114500")
        self.assertEqual(parsed["gkg"]["size"], 4224272)

    def test_batch_timestamps(self):
        self.assertEqual(
            batch_timestamps("20261218003000", 3),
            ["20261218000000", "20261218001500", "20261218003000"],
        )

    def test_fips_country_mapping(self):
        self.assertEqual(iso_country("UP"), "UA")
        self.assertEqual(iso_country("AS"), "AU")
        self.assertEqual(iso_country("NZ"), "NZ")

    def test_safe_url_rejects_javascript(self):
        self.assertIsNone(safe_url("javascript:alert(1)"))
        self.assertEqual(safe_url("https://example.com/a"), "https://example.com/a")

    def test_parse_and_cluster_event(self):
        event = parse_event(event_row())
        self.assertEqual(event["country"], "UA")
        self.assertEqual(event["rootCode"], "19")
        mentions = [
            {"eventId": "123", "mentionTime": "20261218000000", "source": "a.com",
             "url": "https://a.com/1", "confidence": 90, "docTone": -3.0},
            {"eventId": "123", "mentionTime": "20261218000000", "source": "b.com",
             "url": "https://b.com/2", "confidence": 80, "docTone": -5.0},
        ]
        incidents = build_incidents([event], mentions)
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0]["counts"]["independentDomains"], 3)
        self.assertIn("Fighting reported near Kharkiv", incidents[0]["title"])

    def test_low_volume_cannot_be_high(self):
        self.assertNotEqual(band_for(95, domains=2, mentions=3), "high")


if __name__ == "__main__":
    unittest.main()


class LayerTests(unittest.TestCase):
    def test_corroboration_and_rss(self):
        from pipeline.layers import build_brief, build_rss, corroborate, haversine_km
        self.assertLess(haversine_km(0, 0, 0, 1), 112)
        incident = {
            "id": "x1", "title": "Fighting in Testland", "statusBand": "elevated",
            "location": {"lat": 10.0, "lon": 20.0, "name": "Testland"},
            "scores": {"rank": 55}, "reasons": ["test"],
        }
        corroborate([incident],
                    [{"title": "Flood", "source": "GDACS", "lat": 10.1,
                      "lon": 20.1, "url": "https://example.org"}],
                    [{"flight": "ABC1", "registration": "", "type": "C17",
                      "lat": 10.2, "lon": 20.2}],
                    [], [{"country": "Testland", "events": 5,
                          "latestEventDate": "2026-10-01"}])
        self.assertEqual(len(incident["corroboration"]), 3)
        rss = build_rss([incident], "2026-12-18T00:00:00Z")
        self.assertIn("[ELEVATED]", rss)
        brief = build_brief([incident], [], "t", "d")
        self.assertIn("1 elevated", brief["headline"])


class Phase2Tests(unittest.TestCase):
    def _incident(self):
        return {
            "id": "inc_test", "title": "Fighting reported in Testland",
            "statusBand": "watch",
            "location": {"name": "Testland", "countryCode": "TS", "lat": 1.0,
                         "lon": 2.0, "precision": "country"},
            "actors": ["Actor A"], "themes": ["ARMEDCONFLICT"],
            "entities": {"people": ["Person One"], "organisations": ["Org One"]},
            "counts": {"mentions": 50, "independentDomains": 4},
            "scores": {"anomaly": 40, "impact": 60, "corroboration": 50,
                       "recency": 90, "rank": 52},
            "reasons": ["test", "Anomaly score is provisional"],
            "caveats": ["Machine-coded"],
            "sources": [{"domain": "bbc.com", "url": "https://bbc.com/x", "tone": -2.0},
                        {"domain": "stuff.co.nz", "url": "https://stuff.co.nz/y", "tone": -4.0}],
        }

    def test_baselines_graph_framing(self):
        from pipeline.history import (add_framing, apply_baselines_and_persistence,
                                      build_graph, validate_incidents)
        snapshots = [{"countryMentions": {"TS": 10 + i},
                      "incidents": [{"id": "inc_test", "mentions": 40,
                                     "band": "watch"}]} for i in range(10)]
        incident = self._incident()
        result = apply_baselines_and_persistence(
            [incident], {"snapshots": snapshots, "tracked": {}},
            "2026-12-18T00:00:00Z")
        self.assertTrue(result["baselineReady"])
        self.assertIn("countryZ", incident["baseline"])
        self.assertEqual(incident["persistence"]["mentionChange"], 10)
        add_framing([incident])
        self.assertEqual({f["country"] for f in incident["framing"]}, {"GB", "NZ"})
        graph = build_graph([incident])
        self.assertGreaterEqual(len(graph["nodes"]), 3)
        self.assertTrue(graph["edges"])
        validate_incidents([incident])

    def test_firms_without_key_degrades(self):
        import os
        from unittest.mock import patch
        from pipeline.layers import fetch_firms
        with patch.dict(os.environ, {}, clear=True):
            items, health = fetch_firms()
        self.assertEqual(items, [])
        self.assertEqual(health["status"], "degraded")
