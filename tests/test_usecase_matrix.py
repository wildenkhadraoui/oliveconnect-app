"""Scenario and authorization checks mapped to the TP use-case reports.

The original workflow tests cover the main happy paths. These cases add the
documented rejection paths, ownership checks, and cross-actor transitions.
"""
from datetime import date, timedelta
import json

from test_workflows import WorkflowTests
from backend import api, database, security


class UseCaseScenarioTests(WorkflowTests):
    def tomorrow(self, days=1):
        return (date.today() + timedelta(days=days)).isoformat()

    def create_harvest(self, orchard, kind="planned", kg=650):
        return self.call("POST", "/api/harvests", {
            "orchard_id": orchard["id"], "harvest_type": kind,
            "desired_date": self.tomorrow(3), "estimated_kg": kg,
        }, self.users["farmer"])

    def approve(self, harvest, decision="approved", note=""):
        return self.call("PATCH", f"/api/harvests/{harvest['id']}/decision",
                         {"decision": decision, "note": note}, self.users["collection_manager"])

    def test_uc_authentication_success_lockout_and_role_boundary(self):
        digest, salt = security.password_record("ValidPassword123")
        with database.connect() as db:
            db.execute("UPDATE users SET password_hash=?,salt=? WHERE id=?",
                       (digest, salt, self.users["farmer"]["id"]))
            db.execute("UPDATE settings SET value='2' WHERE key='max_login_attempts'")
            db.execute("UPDATE settings SET value='7' WHERE key='login_lock_minutes'")
        with self.assertRaises(api.APIError) as bad:
            self.call("POST", "/api/auth/login", {"email": "farmer@example.test", "password": "wrong"})
        self.assertEqual(bad.exception.status, 401)
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT failed_attempts FROM users WHERE id=?",
                                        (self.users["farmer"]["id"],)).fetchone()[0], 1)
        with self.assertRaises(api.APIError) as locked:
            self.call("POST", "/api/auth/login", {"email": "farmer@example.test", "password": "wrong"})
        self.assertEqual(locked.exception.status, 423)
        with self.assertRaises(api.APIError) as role_denied:
            self.call("GET", "/api/users", user=self.users["farmer"])
        self.assertEqual(role_denied.exception.status, 403)

    def test_uc_public_visitor_info_map_and_offline_help(self):
        orchard = self.add_orchard("farmer", "Public Olive Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET publicly_visible=1,maturity_score=.81 WHERE id=?", (orchard["id"],))
        info = self.call("GET", "/api/public/info")
        self.assertEqual(info["name"], "OliveConnect")
        public = self.call("GET", "/api/map")
        place = next(x for x in public if x["id"] == orchard["id"])
        self.assertEqual(place["maturity_score"], .81)
        self.assertNotIn("owner_name", place)
        self.assertNotIn("owner_id", place)
        with self.assertRaises(api.APIError) as no_ai:
            self.call("POST", "/api/help/chat", {"message": "Comment explorer la carte ?"})
        self.assertEqual(no_ai.exception.status, 503)

    def test_uc_registration_alternatives_approval_and_exact_actor_name(self):
        request = self.call("POST", "/api/registration-requests", {
            "name": "Rahma Ben Hassine", "email": "rahma@example.test",
            "phone": "+216 22 000 000", "orchard_summary": "Deux vergers de Chemlali",
        })
        with self.assertRaises(api.APIError) as duplicate:
            self.call("POST", "/api/registration-requests", {
                "name": "Rahma Ben Hassine", "email": "rahma@example.test",
                "orchard_summary": "Doublon",
            })
        self.assertEqual(duplicate.exception.status, 409)
        self.call("PATCH", "/api/registration-requests/review", {
            "id": request["id"], "decision": "approved", "password": "RahmaFarmPass123",
        }, self.users["admin"])
        login = self.call("POST", "/api/auth/login", {
            "email": "rahma@example.test", "password": "RahmaFarmPass123",
        })
        self.assertEqual(login["user"]["name"], "Rahma Ben Hassine")
        self.assertEqual(login["user"]["role"], "farmer")
        self.assertTrue(self.call("GET", "/api/notifications", user=security.resolve_session(login["token"])))
        with self.assertRaises(api.APIError) as invalid_email:
            self.call("POST", "/api/registration-requests", {
                "name": "Invalid", "email": "not-an-email", "orchard_summary": "x",
            })
        self.assertEqual(invalid_email.exception.status,400)

    def test_public_signup_role_waits_for_admin_and_activates_requested_role(self):
        request = self.call("POST", "/api/registration-requests", {
            "name": "Collecte Demo", "email": "collecte@example.test",
            "phone": "+216 20 000 000", "role": "collection_manager",
            "orchard_summary": "Responsable de collecte de démonstration",
        })
        self.assertEqual(request["status"], "pending")
        self.assertFalse(request["active"])
        with database.connect() as db:
            saved = db.execute("SELECT role,status FROM registration_requests WHERE id=?", (request["id"],)).fetchone()
            self.assertEqual(tuple(saved), ("collection_manager", "pending"))
            self.assertIsNone(db.execute("SELECT id FROM users WHERE lower(email)=?", ("collecte@example.test",)).fetchone())
        with self.assertRaises(api.APIError) as forbidden_admin:
            self.call("POST", "/api/registration-requests", {
                "name": "Public Admin", "email": "public-admin@example.test", "role": "admin",
            })
        self.assertEqual(forbidden_admin.exception.status, 400)
        with self.assertRaises(api.APIError) as malformed_role:
            self.call("POST", "/api/registration-requests", {
                "name": "Malformed Role", "email": "malformed@example.test", "role": [],
            })
        self.assertEqual(malformed_role.exception.status, 400)
        self.call("PATCH", "/api/registration-requests/review", {
            "id": request["id"], "decision": "approved", "password": "CollectionPass123",
        }, self.users["admin"])
        with database.connect() as db:
            account = db.execute("SELECT role,active FROM users WHERE lower(email)=?", ("collecte@example.test",)).fetchone()
            self.assertEqual(tuple(account), ("collection_manager", 1))

    def test_uc_orchard_registration_duplicates_and_map_privacy(self):
        first = self.add_orchard("farmer", "Grove One")
        with self.assertRaises(api.APIError) as duplicate:
            self.add_orchard("farmer", "grove one")
        self.assertEqual(duplicate.exception.status, 409)
        with self.assertRaises(api.APIError):
            self.call("POST", "/api/orchards", {
                "name": "Bad Area", "latitude": 34.7, "longitude": 10.7, "area_ha": 0,
                "variety": "Chemlali", "tree_count": 2,
            }, self.users["farmer"])
        self.add_orchard("farmer2", "Private Grove")
        visible = self.call("GET", "/api/orchards", user=self.users["farmer"])
        self.assertEqual({x["name"] for x in visible}, {"Grove One"})
        self.assertEqual(self.call("GET","/api/map"),[])
        with database.connect() as db: db.execute("UPDATE orchards SET publicly_visible=1 WHERE id=?",(first["id"],))
        public=self.call("GET", "/api/map")
        self.assertEqual([x["id"] for x in public],[first["id"]])

    def test_uc_harvest_planned_urgent_review_and_invalid_inputs(self):
        orchard = self.add_orchard("farmer", "Harvest Orchard")
        planned = self.create_harvest(orchard, "planned")
        urgent = self.create_harvest(orchard, "urgent", 900)
        self.assertEqual(planned["status"], "pending_review")
        self.assertEqual(urgent["status"], "pending_review")
        with self.assertRaises(api.APIError):
            self.call("POST", "/api/harvests", {
                "orchard_id": orchard["id"], "harvest_type": "planned",
                "desired_date": self.tomorrow(-1), "estimated_kg": 10,
            }, self.users["farmer"])
        self.approve(planned, "rejected", "Volume à corriger")
        self.assertEqual(self.call("GET", f"/api/harvests/{planned['id']}/history",
                                   user=self.users["farmer"])[-1]["status"], "rejected")
        with self.assertRaises(api.APIError):
            self.approve(planned, "approved")
        notifications = self.call("GET", "/api/notifications", user=self.users["farmer"])
        self.assertTrue(any("refusée" in x["body"].lower() for x in notifications))

    def test_uc_harvest_modify_cancel_releases_resources_and_blocks_started_tour(self):
        orchard = self.add_orchard("farmer", "Cancellation Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET maturity_score=.9 WHERE id=?", (orchard["id"],))
        harvest = self.create_harvest(orchard)
        self.approve(harvest)
        tour = self.call("POST", "/api/tours", {
            "harvest_ids": [harvest["id"]], "scheduled_date": self.tomorrow(),
            "lead_user_id": self.users["team_lead"]["id"],
        }, self.users["collection_manager"])
        bin_record = self.call("POST", "/api/resources", {
            "kind": "bin", "code": "CANCEL-BIN", "name": "Benne à libérer",
            "capacity_kg": 1000, "quantity": 1,
        }, self.users["logistics_manager"])
        self.call("POST", "/api/tours/assign", {"tour_id": tour["id"], "assignments":[{"resource_id":bin_record["id"]}]},
                  self.users["collection_manager"])
        edited = self.call("PATCH", f"/api/harvests/{harvest['id']}", {
            "desired_date": self.tomorrow(2), "estimated_kg": 700,
        }, self.users["farmer"])
        self.assertEqual(edited["status"], "pending_review")
        # Re-approval is required after changing a request.
        self.approve(harvest)
        tour2 = self.call("POST", "/api/tours", {
            "harvest_ids": [harvest["id"]], "scheduled_date": self.tomorrow(),
            "lead_user_id": self.users["team_lead"]["id"],
        }, self.users["collection_manager"])
        self.call("POST", "/api/tours/assign", {"tour_id":tour2["id"],"assignments":[{"resource_id":bin_record["id"]}]},
                  self.users["collection_manager"])
        cancelled = self.call("PATCH", f"/api/harvests/{harvest['id']}", {"action":"cancel"}, self.users["farmer"])
        self.assertEqual(cancelled["status"], "cancelled")
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM assignments WHERE tour_id=?", (tour2["id"],)).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM tours WHERE id=?", (tour2["id"],)).fetchone()[0], "cancelled")
        next_harvest=self.create_harvest(orchard)
        self.approve(next_harvest)
        active=self.call("POST","/api/tours",{
            "harvest_ids":[next_harvest["id"]],"scheduled_date":self.tomorrow(),
            "lead_user_id":self.users["team_lead"]["id"],
        },self.users["collection_manager"])
        self.call("PATCH","/api/tours/progress",{"tour_id":active["id"],"status":"in_progress"},self.users["team_lead"])
        with self.assertRaises(api.APIError) as too_late:
            self.call("PATCH",f"/api/harvests/{next_harvest['id']}",{"action":"cancel"},self.users["farmer"])
        self.assertEqual(too_late.exception.status,409)

    def test_uc_maturity_check_planning_and_assigned_team_progress(self):
        orchard = self.add_orchard("farmer", "Maturity Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET maturity_score=.4 WHERE id=?", (orchard["id"],))
        harvest = self.create_harvest(orchard)
        self.approve(harvest)
        with self.assertRaises(api.APIError) as immature:
            self.call("POST", "/api/tours", {
                "harvest_ids":[harvest["id"]], "scheduled_date":self.tomorrow(),
                "lead_user_id":self.users["team_lead"]["id"],
            }, self.users["collection_manager"])
        self.assertEqual(immature.exception.status, 409)
        overridden = self.call("POST", "/api/tours", {
            "harvest_ids":[harvest["id"]], "scheduled_date":self.tomorrow(),
            "lead_user_id":self.users["team_lead"]["id"], "maturity_override":True,
        }, self.users["collection_manager"])
        self.call("PATCH", "/api/tours/progress", {"tour_id":overridden["id"],"status":"in_progress"},
                  self.users["team_lead"])
        mapped = next(x for x in self.call("GET", "/api/map", user=self.users["team_lead"]) if x["id"]==orchard["id"])
        self.assertTrue(mapped["can_update_status"])
        self.call("PATCH", f"/api/orchards/{orchard['id']}", {"status":"in_progress"}, self.users["team_lead"])
        other_lead = self.add_user("otherlead", "team_lead")
        with self.assertRaises(api.APIError) as unrelated:
            self.call("PATCH", f"/api/orchards/{orchard['id']}", {"status":"completed"}, other_lead)
        self.assertEqual(unrelated.exception.status, 403)
        self.call("PATCH", "/api/tours/progress", {"tour_id":overridden["id"],"status":"completed"},
                  self.users["team_lead"])
        history = self.call("GET", f"/api/harvests/{harvest['id']}/history", user=self.users["farmer"])
        self.assertEqual(history[-1]["status"], "completed")

    def test_uc_resource_availability_assignment_and_calendar_conflicts(self):
        orchard = self.add_orchard("farmer", "Resource Grove")
        with database.connect() as db:
            db.execute("UPDATE orchards SET maturity_score=.9 WHERE id=?", (orchard["id"],))
        harvest = self.create_harvest(orchard)
        self.approve(harvest)
        tour = self.call("POST", "/api/tours", {
            "harvest_ids":[harvest["id"]], "scheduled_date":self.tomorrow(),
            "lead_user_id":self.users["team_lead"]["id"],
        }, self.users["collection_manager"])
        worker = self.call("POST", "/api/resources", {
            "kind":"worker","code":"WRK-1","name":"Ouvrier test","quantity":1,"state":"maintenance",
        }, self.users["logistics_manager"])
        with self.assertRaises(api.APIError) as unavailable:
            self.call("POST", "/api/tours/assign", {
                "tour_id":tour["id"],"assignments":[{"resource_id":worker["id"],"quantity":1}],
            }, self.users["collection_manager"])
        self.assertEqual(unavailable.exception.status, 409)
        self.call("PATCH", f"/api/resources/{worker['id']}", {
            "state":"available","quantity":1,
        }, self.users["logistics_manager"])
        assigned = self.call("POST", "/api/tours/assign", {
            "tour_id":tour["id"],"assignments":[{"resource_id":worker["id"],"quantity":1}],
        }, self.users["collection_manager"])
        self.assertEqual(assigned["count"],1)
        with self.assertRaises(api.APIError) as blocked:
            self.call("POST", "/api/calendar/blocks", {
                "resource_id":worker["id"],"start_date":self.tomorrow(),"end_date":self.tomorrow(),
                "reason":"Déjà engagé",
            }, self.users["logistics_manager"])
        self.assertEqual(blocked.exception.status,409)
        self.assertTrue(self.call("GET","/api/calendar",user=self.users["logistics_manager"])["assignments"])
        with self.assertRaises(api.APIError):
            self.call("DELETE",f"/api/resources/{worker['id']}",user=self.users["logistics_manager"])

    def test_uc_all_resource_subtypes_crud_and_validation(self):
        created=[]
        for kind,code in (("worker","WORKER-2"),("tractor","TRACTOR-2"),("bin","BIN-2"),("equipment","EQUIP-2")):
            obj=self.call("POST","/api/resources",{
                "kind":kind,"code":code,"name":f"Ressource {kind}","capacity_kg":500 if kind=="bin" else 0,
                "quantity":2,
            },self.users["logistics_manager"])
            created.append(obj["id"])
        with self.assertRaises(api.APIError):
            self.call("POST","/api/resources",{"kind":"bin","code":"BAD-BIN","name":"Sans capacité","quantity":1},
                      self.users["logistics_manager"])
        with self.assertRaises(api.APIError):
            self.call("POST","/api/calendar/blocks",{
                "resource_id":created[0],"start_date":self.tomorrow(3),"end_date":self.tomorrow(),
                "reason":"Période inversée",
            },self.users["logistics_manager"])
        self.call("POST","/api/calendar/blocks",{
            "resource_id":created[0],"start_date":self.tomorrow(),"end_date":self.tomorrow(2),
            "reason":"Entretien",
        },self.users["logistics_manager"])
        orchard=self.add_orchard("farmer","Calendar Conflict Grove")
        with database.connect() as db: db.execute("UPDATE orchards SET maturity_score=.9 WHERE id=?",(orchard["id"],))
        harvest=self.create_harvest(orchard)
        self.approve(harvest)
        real_tour=self.call("POST","/api/tours",{
            "harvest_ids":[harvest["id"]],"scheduled_date":self.tomorrow(),
            "lead_user_id":self.users["team_lead"]["id"],
        },self.users["collection_manager"])
        with self.assertRaises(api.APIError) as blocked:
            self.call("POST","/api/tours/assign",{
                "tour_id":real_tour["id"],"assignments":[{"resource_id":created[0]}],
            },self.users["collection_manager"])
        self.assertEqual(blocked.exception.status,409)

    def test_uc_alert_location_weather_actions_and_history(self):
        orchard=self.add_orchard("farmer","Alert Grove")
        alert=self.call("POST","/api/alerts",{
            "orchard_id":orchard["id"],"alert_type":"weather","description":"Pluie importante",
            "latitude":34.731,"longitude":10.761,
        },self.users["farmer"])
        with self.assertRaises(api.APIError):
            self.call("POST","/api/alerts",{
                "orchard_id":orchard["id"],"alert_type":"pluie","description":"Position invalide",
                "latitude":95,"longitude":0,
            },self.users["farmer"])
        item=self.call("GET","/api/alerts",user=self.users["collection_manager"])[0]
        self.assertEqual(item["alert_type"],"pluie")
        intervention=self.call("PATCH",f"/api/alerts/{alert['id']}/treat",{
            "action_kind":"intervention","note":"Inspection sur place",
        },self.users["collection_manager"])
        self.assertEqual(intervention["status"],"in_progress")
        history=self.call("GET",f"/api/alerts/{alert['id']}/history",user=self.users["farmer"])
        self.assertEqual([x["status"] for x in history],["new","in_progress"])
        urgent=self.call("POST","/api/alerts",{
            "orchard_id":orchard["id"],"alert_type":"ravageurs","description":"Infestation localisée",
        },self.users["farmer"])
        result=self.call("PATCH",f"/api/alerts/{urgent['id']}/treat",{
            "action_kind":"urgent_harvest","desired_date":self.tomorrow(),"estimated_kg":500,
        },self.users["collection_manager"])
        self.assertEqual(result["status"],"in_progress")
        farmer_harvests=self.call("GET","/api/harvests",user=self.users["farmer"])
        self.assertTrue(any(x["harvest_type"]=="urgent" for x in farmer_harvests))
        self.call("PATCH",f"/api/alerts/{urgent['id']}/treat",{
            "action_kind":"close","note":"Clôture après récolte urgente",
        },self.users["collection_manager"])
        with self.assertRaises(api.APIError) as reopened:
            self.call("PATCH",f"/api/alerts/{urgent['id']}/treat",{
                "action_kind":"intervention","note":"Trop tard",
            },self.users["collection_manager"])
        self.assertEqual(reopened.exception.status,409)

    def test_uc_notification_read_scope_and_settings_retention(self):
        orchard=self.add_orchard("farmer","Notify Grove")
        harvest=self.create_harvest(orchard)
        self.approve(harvest)
        notifications=self.call("GET","/api/notifications",user=self.users["farmer"])
        note=next(x for x in notifications if "décision" in x["title"].lower())
        self.call("PATCH","/api/notifications/read",{"id":note["id"]},self.users["farmer"])
        self.assertIsNotNone(next(x for x in self.call("GET","/api/notifications",user=self.users["farmer"]) if x["id"]==note["id"])["read_at"])
        with self.assertRaises(api.APIError) as foreign:
            self.call("PATCH","/api/notifications/read",{"id":note["id"]},self.users["farmer2"])
        self.assertEqual(foreign.exception.status,404)
        with database.connect() as db:
            db.execute("UPDATE notifications SET created_at=datetime('now','-400 days') WHERE id=?",(note["id"],))
        self.call("PUT","/api/settings",{"settings":{"notification_retention_days":30}},self.users["admin"])
        self.call("GET","/api/notifications",user=self.users["farmer"])
        with database.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM notifications WHERE id=?",(note["id"],)).fetchone())

    def test_uc_xml_xsd_failure_is_logged_and_can_be_retried(self):
        failed_xml='''<referentiel><vergers><verger nom="Retry Grove" courrielProprietaire="later@example.test"
        latitude="34.73" longitude="10.76" superficieHa="2.5" variete="Chemlali" nombreArbres="90"><parcelles><parcelle numero="P1"
        superficieHa="2.5" variete="Chemlali" nombreArbres="90"/></parcelles></verger></vergers></referentiel>'''
        with self.assertRaises(api.APIError) as rejected:
            self.call("POST","/api/xml/import",{"kind":"references","xml":failed_xml,"filename":"retry.xml"},self.users["admin"])
        self.assertEqual(rejected.exception.status,400)
        logs=self.call("GET","/api/xml/logs",user=self.users["admin"])
        failed=next(x for x in logs if x["filename"]=="retry.xml")
        self.assertTrue(failed["can_retry"])
        with self.assertRaises(api.APIError) as xsd:
            self.call("POST","/api/xml/validate",{"kind":"references","xml":"<notReferences/>","filename":"bad.xml"},self.users["admin"])
        self.assertEqual(xsd.exception.status,422)
        with database.connect() as db:
            digest,salt=security.password_record("RetryAccountPass123")
            db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",
                       ("Later Owner","later@example.test",digest,salt,"farmer"))
        retried=self.call("POST",f"/api/xml/retry/{failed['id']}",{},self.users["admin"])
        self.assertEqual(retried["imported"],1)
        logs=self.call("GET","/api/xml/logs",user=self.users["admin"])
        success=next(x for x in logs if x.get("retry_of")==failed["id"])
        self.assertEqual(success["status"],"success")
        self.assertFalse("payload" in failed)

    def test_uc_xml_measurements_update_public_map_and_xsd_imports(self):
        orchard=self.add_orchard("farmer","Measurement Grove")
        weather='''<donneesMeteo><mesure vergerRef="%s" pluieMm="2.4" temperatureC="24.1" dateMesure="2026-12-08T08:00:00Z"/></donneesMeteo>'''%orchard["id"]
        maturity='''<donneesMaturite><mesure vergerRef="%s" valeur="0.86" dateMesure="2026-12-08T08:00:00Z"/></donneesMaturite>'''%orchard["id"]
        self.call("POST","/api/xml/import",{"kind":"weather","xml":weather},self.users["admin"])
        self.call("POST","/api/xml/import",{"kind":"maturity","xml":maturity},self.users["admin"])
        private=self.call("GET","/api/map")
        self.assertNotIn(orchard["id"],{x["id"] for x in private})
        with database.connect() as db: db.execute("UPDATE orchards SET publicly_visible=1 WHERE id=?",(orchard["id"],))
        public=next(x for x in self.call("GET","/api/map") if x["id"]==orchard["id"])
        self.assertAlmostEqual(public["maturity_score"],.86)
        self.assertEqual(len(public["plots"][0]["boundary"]),0)
        detailed=next(x for x in self.call("GET","/api/map",user=self.users["collection_manager"]) if x["id"]==orchard["id"])
        self.assertAlmostEqual(detailed["weather_rain_mm"],2.4)

    def test_uc_dashboard_performance_export_and_actor_permissions(self):
        farmer_dashboard=self.call("GET","/api/dashboard",user=self.users["farmer"])
        self.assertEqual(farmer_dashboard["orchards"],0)
        with self.assertRaises(api.APIError) as forbidden:
            self.call("GET","/api/performance",user=self.users["farmer"])
        self.assertEqual(forbidden.exception.status,403)
        performance=self.call("GET","/api/performance",user=self.users["collection_manager"],query={"period":["month"]})
        self.assertIn("has_data",performance)
        report=self.call("POST","/api/xml/export/report",{"period":"month"},self.users["collection_manager"])
        self.assertEqual(api.xml_service.validate_xml("report",report["xml"]).tag,"bilanCampagne")
        with self.assertRaises(api.APIError):
            self.call("POST","/api/capacities",{
                "mill_name":"Bad Period","capacity_kg":100,"period_start":self.tomorrow(3),"period_end":self.tomorrow(),
            },self.users["mill_manager"])

    def test_uc_exact_named_project_actors_can_be_seeded_in_demo_database(self):
        expected=(("Wilden Khadaroui","admin"),("Rahma Ben Hassine","farmer"),("Alaa Missaoui","collection_manager"))
        for index,(name,role) in enumerate(expected):
            digest,salt=security.password_record("ProjectDemoPass123")
            with database.connect() as db:
                cur=db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",
                    (name,f"actor-{index}@example.test",digest,salt,role))
            item=next(x for x in self.call("GET","/api/users",user=self.users["admin"]) if x["id"]==cur.lastrowid)
            self.assertEqual((item["name"],item["role"]),(name,role))
