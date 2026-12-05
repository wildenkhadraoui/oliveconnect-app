import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import api, config, database, security


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = config.DB_PATH
        self.old_key = config.GEMINI_API_KEY
        self.old_model = config.GEMINI_MODEL
        self.old_demo = config.DEMO_MODE
        config.DB_PATH = Path(self.temp.name) / "oliveconnect-test.sqlite3"
        config.GEMINI_API_KEY = ""
        config.GEMINI_MODEL = "gemini-3.7-flash"
        config.DEMO_MODE = False
        database.initialize()
        self.users = {}
        for role in ("farmer", "farmer2", "collection_manager", "team_lead",
                     "logistics_manager", "mill_manager", "admin"):
            db_role = "farmer" if role == "farmer2" else role
            self.users[role] = self.add_user(role, db_role)

    def tearDown(self):
        config.DB_PATH = self.old_db
        config.GEMINI_API_KEY = self.old_key
        config.GEMINI_MODEL = self.old_model
        config.DEMO_MODE = self.old_demo
        self.temp.cleanup()

    def add_user(self, suffix, role):
        email = f"{suffix}@example.test"
        with database.connect() as db:
            cur = db.execute(
                "INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",
                (suffix.title(), email, "0" * 64, "0" * 32, role),
            )
            return {"id": cur.lastrowid, "name": suffix.title(), "email": email,
                    "role": role, "active": 1}

    def call(self, method, path, body=None, user=None, query=None, token=""):
        return api.handle(method, path, query or {}, body or {}, {}, user, token)

    def test_local_demo_mode_bypasses_login(self):
        config.DEMO_MODE = True
        user = security.resolve_session("")
        self.assertEqual(user["role"], "admin")
        self.assertEqual(user["email"], security.DEMO_EMAIL)
        session = self.call("GET", "/api/session", user=user)
        self.assertTrue(session["demo"])
        self.assertTrue(session["csrf"])

    def add_orchard(self, owner, name="Olivier"):
        return self.call("POST", "/api/orchards", {
            "name": name, "latitude": 34.73, "longitude": 10.76, "area_ha": 2.5,
            "variety": "Chemlali", "tree_count": 100, "plot_code": "P1",
            "publicly_visible": False,
        }, self.users[owner])

    def test_registration_review_and_login(self):
        with self.assertRaises(api.APIError) as invalid:
            self.call("POST", "/api/registration-requests", {
                "name": "Candidate", "email": "bad", "orchard_summary": "Oliviers"
            })
        self.assertEqual(invalid.exception.status, 400)
        created = self.call("POST", "/api/registration-requests", {
            "name": "New Farmer", "email": "new@example.test",
            "phone": "+216 20 000 000", "orchard_summary": "Two olive plots"
        })
        self.assertEqual(created["status"], "pending")
        queue = self.call("GET", "/api/registration-requests", user=self.users["admin"])
        self.assertTrue(any(x["id"] == created["id"] for x in queue))
        self.call("PATCH", "/api/registration-requests/review", {
            "id": created["id"], "decision": "approved", "password": "StrongPassword123"
        }, self.users["admin"])
        logged = self.call("POST", "/api/auth/login", {
            "email": "new@example.test", "password": "StrongPassword123"
        })
        self.assertEqual(logged["user"]["role"], "farmer")
        self.assertEqual(security.resolve_session(logged["token"])["email"], "new@example.test")
        self.call("POST", "/api/auth/logout", {}, token=logged["token"])
        self.assertIsNone(security.resolve_session(logged["token"]))

    def test_harvest_tour_resource_field_and_mill_workflow(self):
        orchard = self.add_orchard("farmer", "North Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET maturity_score=.9 WHERE id=?", (orchard["id"],))
        harvest = self.call("POST", "/api/harvests", {
            "orchard_id": orchard["id"], "harvest_type": "planned",
            "desired_date": (date.today() + timedelta(days=3)).isoformat(),
            "estimated_kg": 700,
        }, self.users["farmer"])
        self.call("PATCH", f"/api/harvests/{harvest['id']}/decision",
                  {"decision": "approved", "note": ""}, self.users["collection_manager"])
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        created_tour = self.call("POST", "/api/tours", {
            "harvest_ids": [harvest["id"]], "scheduled_date": tomorrow,
            "lead_user_id": self.users["team_lead"]["id"], "notes": "North sector",
        }, self.users["collection_manager"])
        self.assertEqual(created_tour["harvest_ids"], [harvest["id"]])
        checks = self.call("POST", "/api/maturity/check",
                           {"harvest_ids": [harvest["id"]]}, self.users["collection_manager"])
        self.assertEqual(checks["issues"], [])
        resource = self.call("POST", "/api/resources", {
            "kind": "bin", "code": "BIN-T1", "name": "Benne test",
            "capacity_kg": 1000, "quantity": 1,
        }, self.users["logistics_manager"])
        self.call("POST", "/api/tours/assign", {
            "tour_id": created_tour["id"],
            "assignments": [{"resource_id": resource["id"], "quantity": 1}],
        }, self.users["collection_manager"])
        self.call("PATCH", "/api/tours/progress",
                  {"tour_id": created_tour["id"], "status": "in_progress"},
                  self.users["team_lead"])
        entry = self.call("POST", "/api/harvest-entries", {
            "tour_id": created_tour["id"], "harvest_id": harvest["id"],
            "bin_id": resource["id"], "quantity_kg": 500,
        }, self.users["team_lead"])
        self.assertEqual(entry["warning"], "")
        self.call("PATCH", "/api/tours/progress",
                  {"tour_id": created_tour["id"], "status": "completed"},
                  self.users["team_lead"])
        delivery = self.call("GET", "/api/deliveries", user=self.users["mill_manager"])[0]
        self.call("PATCH", "/api/deliveries/receive", {"id": delivery["id"]},
                  self.users["mill_manager"])
        weighed = self.call("PATCH", "/api/deliveries/weight", {
            "id": delivery["id"], "weight_kg": 498.5, "quality": "A",
            "notes": "Contrôle effectué",
        }, self.users["mill_manager"])
        self.assertEqual(weighed["weight_kg"], 498.5)
        capacity = self.call("POST", "/api/capacities", {
            "mill_name": "Pressoir central", "capacity_kg": 24000,
            "period_start": tomorrow, "period_end": (date.today() + timedelta(days=7)).isoformat(),
        }, self.users["mill_manager"])
        self.assertGreater(capacity["id"], 0)

    def test_farmer_data_scope_and_alert_treatment(self):
        own = self.add_orchard("farmer", "Private Grove")
        self.add_orchard("farmer2", "Other Private Grove")
        mine = self.call("GET", "/api/orchards", user=self.users["farmer"])
        self.assertEqual({x["name"] for x in mine}, {"Private Grove"})
        alert = self.call("POST", "/api/alerts", {
            "orchard_id": own["id"], "alert_type": "weather",
            "description": "Strong wind reported",
        }, self.users["farmer"])
        with self.assertRaises(api.APIError) as denied:
            self.call("GET", "/api/users", user=self.users["collection_manager"])
        self.assertEqual(denied.exception.status, 403)
        self.call("PATCH", f"/api/alerts/{alert['id']}/treat", {
            "status": "in_progress", "action": "Inspection scheduled"
        }, self.users["collection_manager"])
        self.call("PATCH", f"/api/alerts/{alert['id']}/treat", {
            "status": "treated", "action": "Wind damage cleared"
        }, self.users["collection_manager"])
        visible = self.call("GET", "/api/alerts", user=self.users["farmer"])
        self.assertEqual(visible[0]["status"], "treated")
        notifications = self.call("GET", "/api/notifications", user=self.users["farmer"])
        self.assertGreater(len(notifications), 0)

    def test_xml_validation_import_settings_and_report(self):
        admin = self.users["admin"]
        xml = """<referenceData><orchards><orchard name="XML Grove"
        ownerEmail="farmer@example.test" latitude="34.73" longitude="10.76"
        areaHa="2.5" variety="Chemlali" treeCount="90"/></orchards></referenceData>"""
        valid = self.call("POST", "/api/xml/validate", {
            "kind": "references", "xml": xml, "filename": "references.xml"
        }, admin)
        self.assertTrue(valid["valid"])
        imported = self.call("POST", "/api/xml/import", {
            "kind": "references", "xml": xml, "filename": "references.xml"
        }, admin)
        self.assertEqual(imported["imported"], 1)
        with self.assertRaises(api.APIError) as invalid:
            self.call("POST", "/api/xml/validate", {
                "kind": "references", "xml": "<wrong/>"
            }, admin)
        self.assertEqual(invalid.exception.status, 422)
        settings = self.call("PUT", "/api/settings", {
            "settings": {"maturity_threshold": 0.8}
        }, admin)
        self.assertEqual(settings["maturity_threshold"], "0.8")
        report = self.call("POST", "/api/xml/export/report", {}, admin)
        self.assertEqual(report["filename"], "campaign-report.xml")
        self.assertIn("<campaignReport", report["xml"])

    def test_gemini_server_request_and_quota_handling(self):
        config.GEMINI_API_KEY = "test-key-not-a-real-secret"

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size=-1):
                return json.dumps({"candidates": [{"content": {
                    "parts": [{"text": "Bonjour, je peux vous guider."}]
                }}]}).encode()

        seen = {}
        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["key"] = request.get_header("X-goog-api-key")
            seen["payload"] = json.loads(request.data.decode())
            return FakeResponse()

        with patch("backend.api.urllib.request.urlopen", side_effect=fake_urlopen):
            answer = self.call("POST", "/api/help/chat",
                               {"message": "Comment déclarer une récolte ?"},
                               self.users["farmer"])
        self.assertIn("Bonjour", answer["answer"])
        self.assertIn("generativelanguage.googleapis.com", seen["url"])
        self.assertEqual(seen["key"], "test-key-not-a-real-secret")
        self.assertNotIn("test-key-not-a-real-secret", json.dumps(seen["payload"]))

        def quota_urlopen(request, timeout):
            raise urllib.error.HTTPError(
                request.full_url, 429, "Quota", {}, io.BytesIO(
                    b'{"error":{"status":"RESOURCE_EXHAUSTED","message":"quota"}}'
                )
            )
        with patch("backend.api.urllib.request.urlopen", side_effect=quota_urlopen):
            with self.assertRaises(api.APIError) as quota:
                self.call("POST", "/api/help/chat",
                          {"message": "Une autre question", "conversation_id": answer["conversation_id"]},
                          self.users["farmer"])
        self.assertEqual(quota.exception.status, 429)


if __name__ == "__main__":
    unittest.main(verbosity=2)
