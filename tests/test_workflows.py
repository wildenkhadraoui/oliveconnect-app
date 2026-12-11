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

from backend import api, config, database, security, xml_service


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = config.DB_PATH
        self.old_key = config.GEMINI_API_KEY
        self.old_model = config.GEMINI_MODEL
        self.old_demo = config.DEMO_MODE
        self.old_storage = config.STORAGE_BACKEND
        config.DB_PATH = Path(self.temp.name) / "oliveconnect-test.sqlite3"
        config.GEMINI_API_KEY = ""
        config.GEMINI_MODEL = "gemini-3.7-flash"
        config.DEMO_MODE = False
        config.STORAGE_BACKEND = "sqlite"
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
        config.STORAGE_BACKEND = self.old_storage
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
        entry = self.call("POST", "/api/recolte-entries", {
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
        xml = """<referentiel><vergers><verger nom="XML Grove"
        courrielProprietaire="farmer@example.test" latitude="34.73" longitude="10.76"
        superficieHa="2.5" variete="Chemlali" nombreArbres="90"><parcelles><parcelle numero="P1"
        superficieHa="2.5" variete="Chemlali" nombreArbres="90"><limites>
        <point latitude="34.7300" longitude="10.7600"/>
        <point latitude="34.7310" longitude="10.7600"/>
        <point latitude="34.7310" longitude="10.7610"/>
        </limites></parcelle></parcelles></verger></vergers></referentiel>"""
        valid = self.call("POST", "/api/xml/validate", {
            "kind": "references", "xml": xml, "filename": "referentiels.xml"
        }, admin)
        self.assertTrue(valid["valid"])
        imported = self.call("POST", "/api/xml/import", {
            "kind": "references", "xml": xml, "filename": "referentiels.xml"
        }, admin)
        self.assertEqual(imported["imported"], 1)
        with database.connect() as db:
            points = json.loads(db.execute("SELECT geometry_json FROM plots WHERE code='P1'").fetchone()["geometry_json"])
            self.assertEqual(len(points), 3)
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
        self.assertEqual(report["filename"], "bilan-campagne.xml")
        self.assertIn("<bilanCampagne", report["xml"])

    def test_farmer_can_draw_only_owned_plot_boundaries(self):
        orchard = self.add_orchard("farmer", "Boundary Grove")
        with database.connect() as db:
            plot_id = db.execute("SELECT id FROM plots WHERE orchard_id=?", (orchard["id"],)).fetchone()["id"]
        points = [[34.73, 10.76], [34.731, 10.76], [34.731, 10.761], [34.73, 10.761]]
        saved = self.call("PATCH", f"/api/plots/{plot_id}/boundary", {"points": points}, self.users["farmer"])
        self.assertEqual(saved["point_count"], 4)
        own = next(x for x in self.call("GET", "/api/orchards", user=self.users["farmer"]) if x["id"] == orchard["id"])
        self.assertEqual(own["plots"][0]["boundary"], points)
        with self.assertRaises(api.APIError) as forbidden:
            self.call("PATCH", f"/api/plots/{plot_id}/boundary", {"points": points}, self.users["farmer2"])
        self.assertEqual(forbidden.exception.status, 404)
        with self.assertRaises(api.APIError) as too_small:
            self.call("PATCH", f"/api/plots/{plot_id}/boundary", {"points": points[:2]}, self.users["farmer"])
        self.assertEqual(too_small.exception.status, 400)

    def test_resource_xml_export_and_import_round_trip(self):
        resource = self.call("POST", "/api/resources", {
            "kind": "bin", "code": "BIN-XSD-01", "name": "Benne test",
            "capacity_kg": 1250.5, "quantity": 1, "state": "available",
            "availability_start": (date.today() + timedelta(days=1)).isoformat(),
            "notes": "Export XSD",
        }, self.users["logistics_manager"])
        self.assertGreater(resource["id"], 0)
        self.call("POST", "/api/capacities", {
            "mill_name": "Pressoir XML", "capacity_kg": 15500.5,
            "period_start": date.today().isoformat(),
            "period_end": (date.today() + timedelta(days=30)).isoformat(),
        }, self.users["mill_manager"])
        exported = self.call("POST", "/api/xml/export/resources", {}, self.users["logistics_manager"])
        self.assertEqual(exported["filename"], "referentiels-export.xml")
        root = xml_service.validate_xml("references", exported["xml"])
        self.assertEqual(root.find("./ressources/benne").get("code"), "BIN-XSD-01")
        self.assertEqual(root.find("./pressoirs/pressoir").get("nom"), "Pressoir XML")
        imported = self.call("POST", "/api/xml/import", {
            "kind": "references", "xml": exported["xml"], "filename": exported["filename"]
        }, self.users["admin"])
        self.assertEqual(imported["imported"], 1)  # existing resource is upserted; the mill row is idempotent
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resources WHERE code='BIN-XSD-01'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM mill_capacities WHERE mill_name='Pressoir XML'").fetchone()[0], 1)

    def test_tour_xml_export_and_import_with_composed_assignments(self):
        orchard = self.add_orchard("farmer", "XML Tour Orchard")
        with database.connect() as db:
            harvest_id = db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg,status) VALUES(?,?,'planned',? ,650,'scheduled')",
                                    (orchard["id"], self.users["farmer"]["id"], (date.today()+timedelta(days=2)).isoformat())).lastrowid
            resource_id = db.execute("INSERT INTO resources(kind,code,name,capacity_kg,quantity) VALUES('bin','BIN-TOUR-01','Benne XML',1000,1)").lastrowid
            tour_id = db.execute("INSERT INTO tours(scheduled_date,manager_id,status) VALUES(?,?,'planned')",
                                 ((date.today()+timedelta(days=2)).isoformat(),self.users["admin"]["id"])).lastrowid
            db.execute("INSERT INTO tour_harvests(tour_id,harvest_id) VALUES(?,?)",(tour_id,harvest_id))
            db.execute("INSERT INTO assignments(tour_id,resource_id,quantity) VALUES(?,?,1)",(tour_id,resource_id))
            db.execute("INSERT INTO tours(scheduled_date,manager_id,status,notes) VALUES(?,?,'planned','sans affectation')",
                       ((date.today()+timedelta(days=3)).isoformat(),self.users["admin"]["id"]))
        exported=self.call("POST","/api/xml/export/tours",{},self.users["admin"])
        self.assertIn("1 tournée(s) sans affectation non exportée(s)",exported["message"])
        root=xml_service.validate_xml("tour",exported["xml"])
        self.assertEqual(root.find("./tournees/tournee/affectation").get("ressourceRef"),"BIN-TOUR-01")
        imported=self.call("POST","/api/xml/import",{"kind":"tour","xml":exported["xml"]},self.users["admin"])
        self.assertEqual(imported["imported"],1)

    def test_harvest_and_alert_xml_import_verify_orchard_and_upsert(self):
        orchard=self.add_orchard("farmer","XML import orchard")
        harvest_xml=f'<recolte id="501" vergerRef="{orchard["id"]}" type="planifiee" statut="en_attente" dateSouhaitee="{(date.today()+timedelta(days=4)).isoformat()}" quantiteEstimeeKg="500" dateCreation="2026-12-10T08:00:00Z"/>'
        imported=self.call("POST","/api/xml/import",{"kind":"harvest","xml":harvest_xml},self.users["admin"])
        self.assertEqual(imported["imported"],1)
        changed=harvest_xml.replace('statut="en_attente"','statut="approuvee"')
        self.call("POST","/api/xml/import",{"kind":"harvest","xml":changed},self.users["admin"])
        alert_xml=f'<alerte id="601" vergerRef="{orchard["id"]}" type="ravageurs" statut="nouvelle" description="Alerte XML" latitude="34.73" longitude="10.76" dateCreation="2026-12-10T08:00:00Z"/>'
        self.call("POST","/api/xml/import",{"kind":"alert","xml":alert_xml},self.users["admin"])
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM harvest_requests WHERE id=501").fetchone()[0],"approved")
            self.assertEqual(db.execute("SELECT description FROM alerts WHERE id=601").fetchone()[0],"Alerte XML")
        with self.assertRaises(api.APIError) as missing:
            self.call("POST","/api/xml/import",{"kind":"harvest","xml":harvest_xml.replace(f'vergerRef="{orchard["id"]}"','vergerRef="999"')},self.users["admin"])
        self.assertEqual(missing.exception.status,400)

    def test_simulated_external_xml_and_synchronization_are_logged(self):
        self.add_orchard("farmer","External XML orchard")
        external=self.call("GET","/api/external/weather",user=self.users["admin"])
        self.assertIsInstance(external,api.XMLResponse)
        xml_service.validate_xml("weather",str(external))
        synced=self.call("POST","/api/xml/sync/weather",{},self.users["admin"])
        self.assertEqual((synced["kind"],synced["imported"]),("weather",1))
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM weather_measurements WHERE source='xml'").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM xml_exchanges WHERE direction='sync' AND kind='weather'").fetchone()[0],1)

    def test_xml_consistency_endpoint_round_trips_current_domain_data(self):
        orchard=self.add_orchard("farmer","Consistency orchard")
        with database.connect() as db:
            db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg,status) VALUES(?,?,'planned',? ,500,'pending_review')",
                       (orchard["id"],self.users["farmer"]["id"],(date.today()+timedelta(days=4)).isoformat()))
            db.execute("INSERT INTO alerts(orchard_id,owner_id,alert_type,description,latitude,longitude) VALUES(?,?,'ravageurs','Test XML',34.73,10.76)",(orchard["id"],self.users["farmer"]["id"]))
        result=self.call("GET","/api/xml/consistency",user=self.users["admin"])
        self.assertEqual({row["kind"] for row in result},{"references","tour","report","harvest","alert"})
        self.assertTrue(next(row for row in result if row["kind"]=="harvest")["identiques"])
        self.assertTrue(next(row for row in result if row["kind"]=="alert")["identiques"])

    def test_admin_can_change_account_role_and_disable_access(self):
        target = self.users["team_lead"]
        with database.connect() as db:
            db.execute("INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at) VALUES(?,?,?,?)",
                       ("test-session-hash", target["id"], "test-csrf", "2099-01-01T00:00:00+00:00"))
        changed = self.call("PATCH", f"/api/users/{target['id']}", {
            "role": "logistics_manager", "active": False
        }, self.users["admin"])
        self.assertEqual(changed, {"id": target["id"], "role": "logistics_manager", "active": False})
        with database.connect() as db:
            row = db.execute("SELECT role,active FROM users WHERE id=?", (target["id"],)).fetchone()
            self.assertEqual((row["role"], row["active"]), ("logistics_manager", 0))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (target["id"],)).fetchone()[0], 0)
        with self.assertRaises(api.APIError) as self_change:
            self.call("PATCH", f"/api/users/{self.users['admin']['id']}", {"active": False}, self.users["admin"])
        self.assertEqual(self_change.exception.status, 409)
        restored = self.call("PATCH", f"/api/users/{target['id']}", {
            "role": "team_lead", "active": True
        }, self.users["admin"])
        self.assertEqual(restored, {"id": target["id"], "role": "team_lead", "active": True})
        with database.connect() as db:
            row = db.execute("SELECT role,active FROM users WHERE id=?", (target["id"],)).fetchone()
            self.assertEqual((row["role"], row["active"]), ("team_lead", 1))

    def test_public_map_shows_maturity_and_harvest_without_farmer_identity(self):
        orchard = self.add_orchard("farmer", "Public Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET publicly_visible=1 WHERE id=?", (orchard["id"],))
            db.execute("INSERT INTO olive_varieties(name,optimal_maturity) VALUES('Chemlali',0.84)")
            db.execute("INSERT INTO maturity_measurements(orchard_id,score,observed_at,source) VALUES(?,?,?,'test')",
                       (orchard["id"], 0.88, "2026-12-08T08:00:00+00:00"))
            db.execute("UPDATE plots SET geometry_json=? WHERE orchard_id=?", (json.dumps([[34.73, 10.76], [34.731, 10.76], [34.731, 10.761]]), orchard["id"]))
        self.call("POST", "/api/harvests", {
            "orchard_id": orchard["id"], "harvest_type": "planned",
            "desired_date": (date.today() + timedelta(days=2)).isoformat(), "estimated_kg": 700,
        }, self.users["farmer"])
        visible = self.call("GET", "/api/map")
        place = next(x for x in visible if x["id"] == orchard["id"])
        self.assertEqual(place["maturity_score"], 0.88)
        self.assertEqual(place["maturity_optimal"], 0.84)
        self.assertTrue(place["maturity_uses_variety_optimum"])
        self.assertEqual(place["harvest_status"], "pending_review")
        self.assertEqual(len(place["plots"][0]["boundary"]), 3)
        self.assertNotIn("owner_name", place)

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
        def fake_urlopen(request, timeout, context=None):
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

        def quota_urlopen(request, timeout, context=None):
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
