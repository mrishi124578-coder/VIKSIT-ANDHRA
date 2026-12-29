import io
import os
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.update(
    DB_PATH=os.path.join(tempfile.mkdtemp(), "test_viksit.db"),
    ADMIN_PASSWORD="test-secret-password",
    GEMINI_API_KEY="",
)

import ai_service
import sample_data
from app import app


class ViksitAndhraTests(unittest.TestCase):
    AUTH = {"X-Admin-Password": "test-secret-password"}

    def setUp(self):
        self.client = app.test_client()
        with sqlite3.connect(os.environ["DB_PATH"]) as conn:
            conn.execute("DELETE FROM history")
            conn.execute("DELETE FROM complaints")
            conn.commit()

    def _register(self, token="t1", **overrides):
        payload = {
            "confirmed": True,
            "token": token,
            "description": "Water leakage on main street",
            "category": "water",
            "priority": "Medium",
            "location": "Madhurawada",
            "lat": 17.82,
            "lng": 83.35,
            "language": "en",
        }
        payload.update(overrides)
        return self.client.post("/api/complaints", json=payload)

    def test_all_pages_and_disclaimer(self):
        for route in ("/", "/track", "/dashboard", "/about"):
            res = self.client.get(route)
            html = res.get_data(as_text=True)
            self.assertEqual(res.status_code, 200, route)
            self.assertIn("Your Voice, Your Complaint, Our Responsibility.", html)
            self.assertIn("Not an official Government of Andhra Pradesh service", html)
        self.assertEqual(self.client.get("/static/style.css").status_code, 200)
        self.assertEqual(self.client.get("/static/common.js").status_code, 200)

    def test_bilingual_rule_classification(self):
        cases = [
            ("Water pipe leak near MVP Colony", "water", "Medium", "MVP Colony"),
            ("Huge pothole on road for 5 days", "roads", "High", ""),
            ("Garbage pile not cleared", "garbage", "Medium", ""),
            ("Drainage sewage overflow", "drainage", "High", ""),
            ("Street light not working", "streetlight", "Medium", ""),
            ("Live electric wire sparks danger", "electricity", "Urgent", ""),
            ("మధురవాడ వద్ద నీటి పైప్ లీక్", "water", "Medium", "మధురవాడ"),
            ("రోడ్డు గుంత ప్రమాదం", "roads", "Urgent", ""),
            ("వీధి దీపం వెలగడం లేదు", "streetlight", "Medium", ""),
            ("చెత్త చాలా పేరుకుపోయింది", "garbage", "Medium", ""),
        ]
        for text, exp_cat, exp_pri, exp_loc in cases:
            res = self.client.post("/api/chat", json={"text": text}).json
            self.assertEqual(res["category"], exp_cat, text)
            self.assertEqual(res["priority"], exp_pri, text)
            self.assertEqual(res["source"], "rules", text)
            if exp_loc:
                self.assertIn(exp_loc.lower(), res["location"].lower(), text)

    def test_gemini_success_and_fallback(self):
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '{"category": "roads", "location": "RK Beach", "priority": "High"}'
                    }]
                }
            }]
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}), \
             patch.object(ai_service.requests, "post", return_value=mock_resp):
            r = self.client.post("/api/chat", json={"text": "bad patch near beach"}).json
            self.assertEqual(r["source"], "gemini")
            self.assertEqual(r["category"], "roads")
            self.assertEqual(r["location"], "RK Beach")
            self.assertEqual(r["priority"], "High")

        # Falls back cleanly when Gemini fails
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}), \
             patch.object(ai_service.requests, "post", side_effect=RuntimeError("boom")):
            r = self.client.post("/api/chat", json={"text": "water leak"}).json
            self.assertEqual(r["source"], "rules")
            self.assertEqual(r["category"], "water")

    def test_follow_up_questions(self):
        short = self.client.post("/api/chat", json={"text": "help"}).json
        self.assertEqual(short["missing_field"], "description")

        no_loc = self.client.post("/api/chat", json={"text": "garbage overflowing badly"}).json
        self.assertEqual(no_loc["missing_field"], "location")

        urgent = self.client.post("/api/chat", json={"text": "electric fire near Benz Circle"}).json
        self.assertEqual(urgent["missing_field"], "confirm")
        self.assertIn("112", urgent["follow_up_en"])
        self.assertIn("112", urgent["follow_up_te"])

    def test_voice_corrections(self):
        self.assertEqual(self.client.post("/api/correct", json={"text": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/correct", json={"text": "yes"}).json["action"], "confirm")
        self.assertEqual(self.client.post("/api/correct", json={"text": "అవును"}).json["action"], "confirm")
        self.assertEqual(self.client.post("/api/correct", json={"text": "cancel"}).json["action"], "cancel")
        self.assertEqual(self.client.post("/api/correct", json={"text": "రద్దు"}).json["action"], "cancel")

        u1 = self.client.post("/api/correct", json={"text": "change priority to high"}).json
        self.assertEqual(u1["updates"].get("priority"), "High")

        u2 = self.client.post("/api/correct", json={"text": "change category to roads"}).json
        self.assertEqual(u2["updates"].get("category"), "roads")
        self.assertEqual(u2["department"], "Roads and Buildings / Municipal Authority")

        u3 = self.client.post("/api/correct", json={"text": "location is MVP Colony"}).json
        self.assertEqual(u3["updates"].get("location"), "MVP Colony")

        u4 = self.client.post("/api/correct", json={"text": "ప్రదేశం ఎంవిపి కాలనీ"}).json
        self.assertEqual(u4["updates"].get("location"), "ఎంవిపి కాలనీ")

        u5 = self.client.post("/api/correct", json={"text": "ప్రాధాన్యత ఎక్కువ"}).json
        self.assertEqual(u5["updates"].get("priority"), "High")

        u6 = self.client.post(
            "/api/correct",
            json={"text": "Siripuram Junction", "draft": {"location": ""}},
        ).json
        self.assertEqual(u6["updates"].get("location"), "Siripuram Junction")

        u7 = self.client.post("/api/correct", json={"text": "change description to broken drain cover"}).json
        self.assertEqual(u7["updates"].get("description"), "broken drain cover")

    def test_register_validation_and_idempotency(self):
        self.assertEqual(self._register(confirmed=False).status_code, 400)
        self.assertEqual(self._register(location="").status_code, 400)
        self.assertEqual(self._register(category="unknown").status_code, 400)
        self.assertEqual(self._register(priority="Extreme").status_code, 400)
        self.assertEqual(self._register(lat=999).status_code, 400)

        r1 = self._register(token="idem-1")
        self.assertEqual(r1.status_code, 201)
        data = r1.json
        self.assertRegex(data["cid"], r"^VA-\d{8}-[0-9A-F]{6}$")
        self.assertNotIn("token", data)
        self.assertEqual(len(data["history"]), 2)

        r2 = self._register(token="idem-1")
        self.assertEqual(r2.json["cid"], data["cid"])

    def test_duplicates_and_tracking(self):
        cid = self._register(token="d1", category="water", location="MVP Colony", lat=17.744, lng=83.337).json["cid"]

        # Same location (case-insensitive)
        dup_loc = self.client.post("/api/duplicates", json={"category": "water", "location": "mvp colony"}).json["ids"]
        self.assertIn(cid, dup_loc)

        # Nearby coordinates
        dup_geo = self.client.post("/api/duplicates", json={"category": "water", "location": "", "lat": 17.745, "lng": 83.338}).json["ids"]
        self.assertIn(cid, dup_geo)

        # Empty location and no coordinates should not match
        dup_empty = self.client.post("/api/duplicates", json={"category": "water", "location": ""}).json["ids"]
        self.assertEqual(dup_empty, [])

        # Tracking is case-insensitive
        tracked = self.client.get(f"/api/complaints/{cid.lower()}")
        self.assertEqual(tracked.status_code, 200)
        self.assertEqual(tracked.json["cid"], cid)
        self.assertEqual(self.client.get("/api/complaints/VA-20260101-000000").status_code, 404)

        # Resolved complaints are excluded from duplicate warnings
        self.client.patch(f"/api/admin/complaints/{cid}", json={"status": "Resolved"}, headers=self.AUTH)
        dup_after = self.client.post("/api/duplicates", json={"category": "water", "location": "MVP Colony"}).json["ids"]
        self.assertNotIn(cid, dup_after)

    def test_admin_auth_filters_stats_and_updates(self):
        cid1 = self._register(token="adm1", category="water", priority="Urgent", location="Loc A").json["cid"]
        cid2 = self._register(token="adm2", category="roads", priority="Low", location="Loc B").json["cid"]

        for method, url in (
            ("GET", "/api/admin/complaints"),
            ("GET", "/api/admin/stats"),
            ("POST", "/api/admin/seed-samples"),
            ("PATCH", f"/api/admin/complaints/{cid1}"),
        ):
            self.assertEqual(self.client.open(url, method=method).status_code, 401)
            self.assertEqual(
                self.client.open(url, method=method, headers={"X-Admin-Password": "wrong"}).status_code,
                401,
            )

        # Filter checks
        water_rows = self.client.get(
            "/api/admin/complaints?department=Water%20Supply%20Department",
            headers=self.AUTH,
        ).json
        self.assertEqual([r["cid"] for r in water_rows], [cid1])

        low_rows = self.client.get("/api/admin/complaints?priority=Low", headers=self.AUTH).json
        self.assertEqual([r["cid"] for r in low_rows], [cid2])

        # Status update and history entry
        self.assertEqual(
            self.client.patch(f"/api/admin/complaints/{cid1}", json={"status": "BadStatus"}, headers=self.AUTH).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch("/api/admin/complaints/VA-NOPE", json={"status": "Resolved"}, headers=self.AUTH).status_code,
            404,
        )
        upd = self.client.patch(
            f"/api/admin/complaints/{cid1}",
            json={"status": "In Progress", "remarks": "Crew dispatched"},
            headers=self.AUTH,
        ).json
        self.assertEqual(upd["status"], "In Progress")
        self.assertEqual(upd["remarks"], "Crew dispatched")
        self.assertEqual(len(upd["history"]), 3)

        in_prog = self.client.get("/api/admin/complaints?status=In%20Progress", headers=self.AUTH).json
        self.assertEqual([r["cid"] for r in in_prog], [cid1])

        stats = self.client.get("/api/admin/stats", headers=self.AUTH).json
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["progress"], 1)
        self.assertEqual(stats["urgent"], 1)

    def test_sample_seeding_and_legacy_migration(self):
        first = self.client.post("/api/admin/seed-samples", headers=self.AUTH).json
        self.assertEqual(first["added"], len(sample_data.SAMPLES))

        second = self.client.post("/api/admin/seed-samples", headers=self.AUTH).json
        self.assertEqual(second["added"], 0)

        rows = self.client.get("/api/admin/complaints", headers=self.AUTH).json
        self.assertEqual(len(rows), len(sample_data.SAMPLES))
        for r in rows:
            self.assertEqual(r["is_sample"], 1)
            self.assertIn("[FICTIONAL SAMPLE]", r["description"])

        # Test migration on a legacy DB without is_sample column
        legacy_db = os.path.join(tempfile.mkdtemp(), "legacy.db")
        with sqlite3.connect(legacy_db) as conn:
            conn.execute(
                """CREATE TABLE complaints(id INTEGER PRIMARY KEY, cid TEXT UNIQUE, token TEXT UNIQUE,
                description TEXT, category TEXT, department TEXT, language TEXT, location TEXT, lat REAL, lng REAL,
                priority TEXT, status TEXT, created TEXT, due TEXT, updated TEXT, remarks TEXT DEFAULT '')"""
            )
            conn.execute("CREATE TABLE history(id INTEGER PRIMARY KEY, cid TEXT, status TEXT, remarks TEXT, at TEXT)")
            conn.execute(
                """INSERT INTO complaints(cid,token,description,category,department,language,location,priority,status,created,due,updated)
                VALUES('VA-20261201-OLD111','oldtok','old issue','water','Water Supply Department','en','Old Town','Medium','Registered','2026-12-01','2026-12-04','2026-12-01')"""
            )
            conn.commit()
        added = sample_data.seed_samples(legacy_db)
        self.assertEqual(added, len(sample_data.SAMPLES))
        with sqlite3.connect(legacy_db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM complaints").fetchone()[0], 1 + len(sample_data.SAMPLES))
            self.assertEqual(
                conn.execute("SELECT is_sample FROM complaints WHERE cid='VA-20261201-OLD111'").fetchone()[0],
                0,
            )

    def test_auto_language_detection_config_and_transcribe(self):
        # Local language detection (Telugu script, English, Tanglish)
        self.assertEqual(ai_service.detect_language("మా వీధిలో నీటి పైప్ లీక్ అవుతోంది"), "te")
        self.assertEqual(ai_service.detect_language("Water pipe leak near MVP Colony"), "en")
        self.assertEqual(ai_service.detect_language("maa veedhi lo guntha undi"), "te")

        # /api/chat auto-detects language and switches follow-up accordingly
        r_te = self.client.post("/api/chat", json={"text": "చెత్త చాలా పేరుకుపోయింది", "language": "auto"}).json
        self.assertEqual(r_te["detected_language"], "te")
        self.assertEqual(r_te["effective_language"], "te")
        self.assertIn("సమస్య", r_te["follow_up"])

        r_en = self.client.post("/api/chat", json={"text": "Garbage pile near main road", "language": "auto"}).json
        self.assertEqual(r_en["detected_language"], "en")
        self.assertEqual(r_en["effective_language"], "en")

        # Manual override keeps response language locked while still reporting detected_language
        r_locked = self.client.post("/api/chat", json={"text": "చెత్త చాలా పేరుకుపోయింది", "language": "en"}).json
        self.assertEqual(r_locked["detected_language"], "te")
        self.assertEqual(r_locked["effective_language"], "en")

        # /api/config exposes only boolean flag, never the key
        cfg = self.client.get("/api/config").json
        self.assertEqual(cfg, {"gemini_enabled": False})

        # /api/transcribe falls back cleanly when no Gemini key is configured
        r_no_key = self.client.post(
            "/api/transcribe",
            data={"audio": (io.BytesIO(b"fake-audio"), "voice.webm")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_no_key.status_code, 503)
        self.assertTrue(r_no_key.json["fallback"])

        # /api/transcribe with mocked Gemini audio response returns Telugu script + language='te'
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '{"transcript": "మా వీధిలో వీధి దీపం వెలగడం లేదు", "language": "te"}'
                    }]
                }
            }]
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}), \
             patch.object(ai_service.requests, "post", return_value=mock_resp):
            self.assertEqual(self.client.get("/api/config").json, {"gemini_enabled": True})
            r_missing = self.client.post("/api/transcribe", data={}, content_type="multipart/form-data")
            self.assertEqual(r_missing.status_code, 400)
            r_ok = self.client.post(
                "/api/transcribe",
                data={"audio": (io.BytesIO(b"fake-audio-bytes"), "voice.webm")},
                content_type="multipart/form-data",
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json["language"], "te")
            self.assertEqual(r_ok.json["source"], "gemini")
            self.assertIn("వీధి దీపం", r_ok.json["transcript"])

    def test_geocode_endpoint(self):
        import app as app_module
        app_module._GEO_CACHE.clear()

        self.assertEqual(self.client.get("/api/geocode").status_code, 400)

        mock_ok = MagicMock()
        mock_ok.raise_for_status.return_value = None
        mock_ok.json.return_value = [{
            "lat": "17.7448",
            "lon": "83.3372",
            "display_name": "MVP Colony, Visakhapatnam, Andhra Pradesh, India",
        }]
        with patch.object(app_module.requests, "get", return_value=mock_ok) as mocked_get:
            r1 = self.client.get("/api/geocode?q=MVP%20Colony").json
            r2 = self.client.get("/api/geocode?q=mvp%20colony").json
            self.assertTrue(r1["found"])
            self.assertAlmostEqual(r1["lat"], 17.7448)
            self.assertAlmostEqual(r1["lng"], 83.3372)
            self.assertEqual(r1, r2)
            self.assertEqual(mocked_get.call_count, 1)  # served from cache on second call

        mock_empty = MagicMock()
        mock_empty.raise_for_status.return_value = None
        mock_empty.json.return_value = []
        with patch.object(app_module.requests, "get", return_value=mock_empty):
            r_none = self.client.get("/api/geocode?q=nonexistentplacezzz")
            self.assertEqual(r_none.status_code, 200)
            self.assertFalse(r_none.json["found"])

        with patch.object(app_module.requests, "get", side_effect=RuntimeError("offline")):
            r_err = self.client.get("/api/geocode?q=Benz%20Circle")
            self.assertEqual(r_err.status_code, 502)
            self.assertFalse(r_err.json["found"])


if __name__ == "__main__":
    unittest.main()
