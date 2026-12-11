"""Tests d'intégration BaseX : ils échouent clairement si le serveur est arrêté."""
import sys
import json
import sqlite3
import tempfile
import unittest
import uuid
import time
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config
from backend.basex_db import BaseX13Session, BaseXDB
from backend.xml_repository import XMLRepository
from backend.basex_identity import BaseXIdentityStore
from backend.basex_domain import BaseXDomainStore
from backend import security
from backend import api, xml_service
from backend import database as sqlite_source
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from migrate_sqlite_to_basex import migrate


class BaseXStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not config.BASEX_PASSWORD:
            raise RuntimeError("BASEX_PASSWORD manque dans .env.")
        try:
            cls.admin = BaseX13Session(config.BASEX_HOST, config.BASEX_PORT,
                                       config.BASEX_USER, config.BASEX_PASSWORD)
        except OSError as exc:
            raise RuntimeError("BaseX n'est pas démarré : lance basexserver.") from exc

    @classmethod
    def tearDownClass(cls):
        cls.admin.close()

    def setUp(self):
        self.db_name = "oliveconnect_test_" + uuid.uuid4().hex
        BaseXDB.initialize(self.db_name)

    def tearDown(self):
        failure=None
        for attempt in range(3):
            session=BaseX13Session(config.BASEX_HOST,config.BASEX_PORT,config.BASEX_USER,config.BASEX_PASSWORD)
            try:
                session.execute(f"DROP DB {self.db_name}")
                return
            except OSError as exc:
                failure=exc
                if attempt<2: time.sleep(.15)
            finally:
                session.close()
        raise failure

    def test_sequences_are_atomic_and_monotonic(self):
        with BaseXDB(db_name=self.db_name) as db:
            self.assertEqual(db.next_id("users"), 1)
            self.assertEqual(db.next_id("users"), 2)

    def test_initialize_repairs_sequence_behind_existing_documents(self):
        with BaseXDB(db_name=self.db_name) as db:
            for identifier, code in ((2, "BIN-OLD-02"), (5, "BIN-OLD-05")):
                db.put("resources", code, ET.Element("bin", {
                    "id": str(identifier), "code": code, "name": code,
                    "capacityKg": "800", "quantity": "1", "state": "available",
                    "active": "true",
                }))

        BaseXDB.initialize(self.db_name)
        with BaseXDB(db_name=self.db_name) as db:
            sequences = db.get("meta", "sequences")
            resources = next(node for node in sequences.findall("seq") if node.get("name") == "resources")
            self.assertEqual(resources.get("next"), "6")
            self.assertEqual(db.next_id("resources"), 6)

    def test_initialize_migrates_legacy_english_xml_to_french_storage(self):
        legacy = '<orchard id="91" ownerId="1" name="Verger test" ownerEmail="test@example.demo" latitude="34.7" longitude="10.7" areaHa="1.5" variety="Chemlali"><plots><plot number="P1" areaHa="1.5" variety="Chemlali"/></plots></orchard>'
        with BaseXDB(db_name=self.db_name) as db:
            db.update(
                "declare variable $db external; declare variable $xml external; "
                "db:put($db, parse-xml($xml), 'orchards/91.xml')",
                db=self.db_name, xml=legacy,
            )
            db.update(
                "declare variable $db external; delete node db:get($db, 'meta/sequences.xml')/sequences/@xmlNamesVersion",
                db=self.db_name,
            )

        BaseXDB.initialize(self.db_name)
        with BaseXDB(db_name=self.db_name) as db:
            stored = ET.fromstring(db.query(
                "declare variable $db external; db:get($db, 'orchards/91.xml')",
                db=self.db_name,
            )[0])
            self.assertEqual(stored.tag, "verger")
            self.assertEqual(stored.get("nom"), "Verger test")
            self.assertEqual(stored.find("./parcelles/parcelle").get("numero"), "P1")
            self.assertEqual(db.get("orchards", 91).tag, "orchard")
            self.assertEqual(db.get("meta", "sequences").get("xmlNamesVersion"), "fr-v3")

    def test_database_initialize_uses_basex_without_creating_sqlite(self):
        old_backend= config.STORAGE_BACKEND
        config.STORAGE_BACKEND="basex"
        try:
            with patch("backend.basex_db.BaseXDB.initialize") as initialize_basex, \
                    patch.object(sqlite_source,"connect",side_effect=AssertionError("SQLite must stay untouched")):
                sqlite_source.initialize()
            initialize_basex.assert_called_once_with()
        finally:
            config.STORAGE_BACKEND=old_backend

    def test_sequence_increment_and_document_put_share_one_update(self):
        user = ET.Element("user", {"name": "Nouveau", "email": "new@example.test",
                                    "passwordHash": "h", "salt": "s", "role": "farmer", "active": "true"})
        with BaseXDB(db_name=self.db_name) as db:
            identifier = db.put_next_id("users", user)
            self.assertEqual(identifier, 1)
            self.assertEqual(db.get("users", identifier).get("id"), "1")
            self.assertEqual(db.next_id("users"), 2)

    def test_invalid_xml_is_rejected_before_write(self):
        with BaseXDB(db_name=self.db_name) as db:
            invalid = ET.Element("user", {"id": "1", "name": "N", "email": "bad",
                                           "passwordHash": "hash", "salt": "salt",
                                           "role": "farmer", "active": "true"})
            with self.assertRaisesRegex(ValueError, "XSD stockage"):
                db.put("users", 1, invalid)
            self.assertIsNone(db.get("users", 1))

    def test_resource_subtype_inherits_exchange_xsd_and_adds_storage_id(self):
        worker = ET.Element("worker", {"id": "3", "code": "WRK-3", "name": "Équipe",
                                        "specialty": "Récolte", "quantity": "2", "state": "available"})
        with BaseXDB(db_name=self.db_name) as db:
            db.put("resources", "WRK-3", worker)
            saved = db.get("resources", "WRK-3")
            self.assertEqual(saved.tag, "worker")
            self.assertEqual(saved.get("id"), "3")

    def test_new_resource_with_stale_sequence_can_be_assigned_to_tour(self):
        with BaseXDB(db_name=self.db_name) as db:
            for identifier, code in ((2, "BIN-OLD-02"), (5, "BIN-OLD-05")):
                db.put("resources", code, ET.Element("bin", {
                    "id": str(identifier), "code": code, "name": code,
                    "capacityKg": "800", "quantity": "1", "state": "available",
                    "active": "true",
                }))
            db.put("tours", 1, ET.Element("tour", {
                "id": "1", "scheduledDate": "2099-01-01", "status": "planned",
            }))

        store = BaseXDomainStore(database=BaseXDB(db_name=self.db_name))
        with patch.object(BaseXIdentityStore, "log_audit"):
            created = store.create_resource(
                kind="bin", code="BIN-NEW-06", name="Benne nouvelle",
                capacity_kg=800, quantity=1, state="available", actor_id=1,
            )
            self.assertEqual(created["id"], 6)
            assigned = store.assign_resources(
                1, [{"resource_id": created["id"], "quantity": 1}], actor_id=1,
            )

        self.assertEqual(assigned, {"tour_id": 1, "count": 1})
        with BaseXDB(db_name=self.db_name) as db:
            self.assertEqual(db.find("resources", code="BIN-NEW-06")[0].get("id"), "6")
            self.assertEqual(db.get("tours", 1).find("assignment").get("resourceRef"), "BIN-NEW-06")

    def test_repository_round_trips_python_records(self):
        with BaseXDB(db_name=self.db_name) as db:
            repository = XMLRepository(db)
            identifier = repository.save("users", {
                "name": "Compte test", "email": "repo@example.test", "password_hash": "h",
                "salt": "s", "role": "farmer", "active": True,
            })
            record = repository.get("users", identifier)
            self.assertEqual(record["email"], "repo@example.test")
            self.assertEqual(record["active"], True)
            self.assertEqual(repository.list("users", role="farmer")[0]["id"], identifier)

    def test_identity_store_keeps_accounts_sessions_and_audit_in_basex(self):
        from datetime import datetime, timedelta, timezone

        with BaseXDB(db_name=self.db_name) as db:
            store = BaseXIdentityStore(db)
            user = store.create_user(name="Test", email="TEST@example.test",
                                     password_hash="hash", salt="salt", role="farmer")
            self.assertEqual(store.user_by_email("test@example.test")["id"], user["id"])
            user["failed_attempts"] = 2
            user["locked_until"] = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
            store.save_user(user)
            self.assertEqual(store.user_by_id(user["id"])["failed_attempts"], 2)

            expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            store.create_session("a" * 64, user["id"], "csrf-test", expires)
            resolved = store.session_with_user("a" * 64)
            self.assertEqual(resolved["email"], "test@example.test")
            self.assertEqual(resolved["csrf_token"], "csrf-test")
            store.delete_session("a" * 64)
            self.assertIsNone(store.session_with_user("a" * 64))

            self.assertEqual(store.setting("maturity_threshold"), "0.72")
            audit_id = store.log_audit(user["id"], "test", "user", user["id"], "audit test")
        with BaseXDB(db_name=self.db_name) as db:
            self.assertIsNotNone(db.get("audit", audit_id))

    def test_security_session_lifecycle_uses_isolated_basex_database(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            user = store.create_user(name="Session Test", email="session@example.test",
                                     password_hash="hash", salt="salt", role="farmer")
            token, csrf, _expires = security.issue_session(user["id"])
            resolved = security.resolve_session(token)
            self.assertEqual(resolved["email"], "session@example.test")
            self.assertEqual(resolved["csrf_token"], csrf)
            security.audit(user["id"], "session_test", "user", user["id"])
            security.revoke_session(token)
            self.assertIsNone(security.resolve_session(token))
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("audit")), 1)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_login_route_authenticates_and_locks_users_from_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        token = ""
        try:
            digest, salt = security.password_record("StrongPassword123")
            BaseXIdentityStore().create_user(name="Login Test", email="login@example.test",
                                             password_hash=digest, salt=salt, role="farmer")
            with self.assertRaises(api.APIError) as failure:
                api.handle("POST", "/api/auth/login", {},
                           {"email": "login@example.test", "password": "wrong"}, {}, None, "")
            self.assertEqual(failure.exception.status, 401)
            self.assertEqual(BaseXIdentityStore().user_by_email("login@example.test")["failed_attempts"], 1)

            result = api.handle("POST", "/api/auth/login", {},
                                {"email": "login@example.test", "password": "StrongPassword123"}, {}, None, "")
            token = result["token"]
            self.assertEqual(result["user"]["role"], "farmer")
            self.assertEqual(BaseXIdentityStore().user_by_email("login@example.test")["failed_attempts"], 0)
            self.assertEqual(security.resolve_session(token)["email"], "login@example.test")
        finally:
            if token:
                security.revoke_session(token)
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_user_admin_routes_create_change_role_and_revoke_basex_sessions(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            admin = store.create_user(name="Admin", email="admin@example.test", password_hash="h",
                                      salt="s", role="admin")
            target = store.create_user(name="Farmer", email="farmer@example.test", password_hash="h",
                                       salt="s", role="farmer")
            admin_actor = {"id": admin["id"], "role": "admin"}
            visible = api.handle("GET", "/api/users", {}, {}, {}, admin_actor, "")
            self.assertEqual({item["email"] for item in visible},
                             {"admin@example.test", "farmer@example.test"})

            created = api.handle("POST", "/api/users", {}, {
                "name": "Collecte", "email": "collect@example.test", "role": "collection_manager",
                "password": "StrongPassword123",
            }, {}, admin_actor, "")
            self.assertEqual(created["role"], "collection_manager")

            token, _csrf, _expiry = security.issue_session(target["id"])
            changed = api.handle("PATCH", f"/api/users/{target['id']}", {},
                                 {"role": "team_lead", "active": False}, {}, admin_actor, "")
            self.assertEqual(changed, {"id": target["id"], "role": "team_lead", "active": False})
            self.assertIsNone(security.resolve_session(token))
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_registration_request_stays_pending_until_basex_admin_approval(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin = BaseXIdentityStore().create_user(name="Admin", email="admin@example.test",
                password_hash="h", salt="s", role="admin")
            applicant = {"name": "Olive Farmer", "email": "olive@example.test",
                         "phone": "+21620000000", "orchard_summary": "Deux parcelles",
                         "role": "farmer"}
            request = api.handle("POST", "/api/registration-requests", {}, applicant, {}, None, "")
            self.assertFalse(request["active"])
            self.assertIsNone(BaseXIdentityStore().user_by_email(applicant["email"]))
            with self.assertRaises(api.APIError) as duplicate:
                api.handle("POST", "/api/registration-requests", {}, applicant, {}, None, "")
            self.assertEqual(duplicate.exception.status, 409)

            actor = {"id": admin["id"], "role": "admin"}
            queue = api.handle("GET", "/api/registration-requests", {}, {}, {}, actor, "")
            self.assertEqual(queue[0]["status"], "pending")
            approved = api.handle("PATCH", "/api/registration-requests/review", {}, {
                "id": request["id"], "decision": "approved", "password": "StrongPassword123",
            }, {}, actor, "")
            self.assertTrue(approved["active"])
            self.assertEqual(BaseXIdentityStore().user_by_email(applicant["email"])["role"], "farmer")
            logged = api.handle("POST", "/api/auth/login", {}, {
                "email": applicant["email"], "password": "StrongPassword123",
            }, {}, None, "")
            self.assertEqual(logged["user"]["role"], "farmer")
            security.revoke_session(logged["token"])
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_settings_routes_validate_and_persist_in_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin = BaseXIdentityStore().create_user(name="Admin", email="admin@example.test",
                password_hash="h", salt="s", role="admin")
            actor = {"id": admin["id"], "role": "admin"}
            self.assertEqual(api.handle("GET", "/api/settings", {}, {}, {}, actor, "")["maturity_threshold"], "0.72")
            saved = api.handle("PUT", "/api/settings", {}, {
                "settings": {"maturity_threshold": 0.8, "import_frequency_minutes": 45,
                             "alert_types": ["pluie", "ravageurs"]},
            }, {}, actor, "")
            self.assertEqual(saved["maturity_threshold"], "0.8")
            self.assertEqual(json.loads(saved["alert_types"]), ["pluie", "ravageurs"])
            public = api.handle("GET", "/api/public/settings", {}, {}, {}, None, "")
            self.assertEqual(public["alert_types"], ["pluie", "ravageurs"])
            with self.assertRaises(api.APIError):
                api.handle("PATCH", "/api/settings", {}, {"settings": {"maturity_threshold": 1.2}}, {}, actor, "")
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_notifications_are_private_readable_and_expire_in_basex(self):
        from datetime import datetime, timedelta, timezone

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            first = store.create_user(name="First", email="first@example.test", password_hash="h",
                                      salt="s", role="farmer")
            second = store.create_user(name="Second", email="second@example.test", password_hash="h",
                                       salt="s", role="farmer")
            first_id = store.notify_user(first["id"], "Hello", "Private notification", "/home")
            second_id = store.notify_user(second["id"], "Hello", "Other user", "/home")
            actor = {"id": first["id"], "role": "farmer"}
            visible = api.handle("GET", "/api/notifications", {}, {}, {}, actor, "")
            self.assertEqual([item["id"] for item in visible], [first_id])
            with self.assertRaises(api.APIError) as private:
                api.handle("PATCH", "/api/notifications/read", {}, {"id": second_id}, {}, actor, "")
            self.assertEqual(private.exception.status, 404)
            self.assertTrue(api.handle("PATCH", "/api/notifications/read", {}, {"id": first_id}, {}, actor, "")["read"])
            self.assertTrue(BaseXIdentityStore().notifications_for_user(first["id"])[0]["read_at"])

            stale = ET.Element("notification", {"userId": str(first["id"]), "title": "Old",
                "body": "Expired", "createdAt": (datetime.now(timezone.utc)-timedelta(days=400)).isoformat()})
            with BaseXDB(db_name=self.db_name) as db:
                stale_id = db.put_next_id("notifications", stale)
            retained = BaseXIdentityStore().notifications_for_user(first["id"])
            self.assertEqual([item["id"] for item in retained], [first_id])
            with BaseXDB(db_name=self.db_name) as db:
                self.assertIsNone(db.get("notifications", stale_id))
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_map_route_assembles_public_orchards_and_maturity_from_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            owner = BaseXIdentityStore().create_user(name="Owner", email="owner@example.test",
                password_hash="h", salt="s", role="farmer")
            other = BaseXIdentityStore().create_user(name="Other", email="other@example.test",
                password_hash="h", salt="s", role="farmer")
            with BaseXDB(db_name=self.db_name) as db:
                db.put("varieties", "Chemlali", ET.Element("variety", {
                    "name": "Chemlali", "optimalMaturity": "0.84"}))
                for oid, user, name, public in ((1, owner, "Public Grove", "true"),
                                                (2, other, "Private Grove", "false")):
                    orchard = ET.Element("orchard", {
                        "id": str(oid), "ownerId": str(user["id"]), "ownerEmail": user["email"],
                        "name": name, "latitude": "34.73", "longitude": "10.76",
                        "areaHa": "2.5", "variety": "Chemlali", "treeCount": "120",
                        "status": "available", "publiclyVisible": public,
                    })
                    plots = ET.SubElement(orchard, "plots")
                    plot = ET.SubElement(plots, "plot", {"number": "P1", "areaHa": "2.5",
                        "variety": "Chemlali", "treeCount": "120"})
                    boundary = ET.SubElement(plot, "boundary")
                    for lat, lon in ((34.7,10.7),(34.8,10.7),(34.8,10.8)):
                        ET.SubElement(boundary, "point", {"latitude": str(lat), "longitude": str(lon)})
                    db.put("orchards", oid, orchard)
                db.put("maturity_measurements", 1, ET.Element("maturityMeasurement", {
                    "id": "1", "orchardId": "1", "score": "0.91",
                    "observedAt": "2026-12-10T08:00:00Z", "source": "test"}))
                db.put("harvests", 1, ET.Element("harvest", {
                    "id": "1", "orchardId": "1", "ownerId": str(owner["id"]),
                    "harvestType": "planned", "desiredDate": "2026-12-20", "estimatedKg": "500",
                    "status": "scheduled", "updatedAt": "2026-12-10T08:00:00Z"}))

            visitor_map = api.handle("GET", "/api/map", {}, {}, {}, None, "")
            self.assertEqual([item["name"] for item in visitor_map], ["Public Grove"])
            self.assertNotIn("owner_email", visitor_map[0])
            self.assertEqual(visitor_map[0]["maturity_score"], .91)
            self.assertEqual(visitor_map[0]["maturity_optimal"], .84)
            self.assertEqual(visitor_map[0]["harvest_status"], "scheduled")
            self.assertEqual(visitor_map[0]["plots"][0]["boundary"][0], {"latitude":34.7,"longitude":10.7})

            owner_map = api.handle("GET", "/api/orchards", {}, {}, {},
                                   {"id": other["id"], "role": "farmer"}, "")
            self.assertEqual({item["name"] for item in owner_map}, {"Public Grove", "Private Grove"})
            self.assertTrue(next(item for item in owner_map if item["name"]=="Private Grove")["is_mine"])
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_orchard_create_status_and_staff_reads_use_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            farmer = store.create_user(name="Farmer", email="farmer@example.test", password_hash="h",
                                       salt="s", role="farmer")
            admin = store.create_user(name="Admin", email="admin@example.test", password_hash="h",
                                      salt="s", role="admin")
            lead = store.create_user(name="Lead", email="lead@example.test", password_hash="h",
                                     salt="s", role="team_lead")
            farmer_actor = {"id":farmer["id"],"role":"farmer"}
            created = api.handle("POST", "/api/orchards", {}, {
                "name":"New Grove", "latitude":34.73, "longitude":10.76, "area_ha":2.25,
                "variety":"Chemlali", "tree_count":90, "plot_code":"North",
                "publicly_visible":False,
            }, {}, farmer_actor, "")
            self.assertEqual(created["status"], "available")
            self.assertEqual(api.handle("GET", "/api/orchards/mine", {}, {}, {}, farmer_actor, "")[0]["id"], created["id"])
            with self.assertRaises(api.APIError) as duplicate:
                api.handle("POST", "/api/orchards", {}, {
                    "name":"new grove", "latitude":34.73, "longitude":10.76, "area_ha":2.25,
                    "variety":"Chemlali", "tree_count":90,
                }, {}, farmer_actor, "")
            self.assertEqual(duplicate.exception.status, 409)

            staff = api.handle("GET", "/api/staff", {"role":["team_lead"]}, {}, {},
                               {"id":admin["id"],"role":"admin"}, "")
            self.assertEqual(staff, [{"id":lead["id"],"name":"Lead"}])
            result = api.handle("PATCH", f"/api/orchards/{created['id']}", {},
                                {"status":"planned","publicly_visible":True}, {},
                                {"id":admin["id"],"role":"admin"}, "")
            self.assertEqual(result["status"], "planned")
            public_map = api.handle("GET", "/api/map", {}, {}, {}, None, "")
            self.assertEqual(public_map[0]["name"], "New Grove")
            plot_id = public_map[0]["plots"][0]["id"]
            boundary = [[34.70,10.70],[34.80,10.70],[34.80,10.80]]
            edited = api.handle("PATCH", f"/api/plots/{plot_id}/boundary", {},
                                {"points":boundary}, {}, farmer_actor, "")
            self.assertEqual(edited,{"id":plot_id,"point_count":3})
            updated = api.handle("GET", "/api/orchards", {}, {}, {}, farmer_actor, "")
            self.assertEqual(updated[0]["plots"][0]["boundary"][0],
                             {"latitude":34.7,"longitude":10.7})
            with self.assertRaises(api.APIError) as unauthorized:
                api.handle("PATCH", f"/api/plots/{plot_id}/boundary", {},
                           {"points":boundary}, {}, {"id":lead["id"],"role":"farmer"}, "")
            self.assertEqual(unauthorized.exception.status, 404)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_harvest_list_joins_and_scopes_documents_in_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            farmer = store.create_user(name="Farmer", email="farmer@example.test", password_hash="h",
                                       salt="s", role="farmer")
            stranger = store.create_user(name="Other", email="other@example.test", password_hash="h",
                                         salt="s", role="farmer")
            manager = store.create_user(name="Manager", email="manager@example.test", password_hash="h",
                                        salt="s", role="collection_manager")
            lead = store.create_user(name="Lead", email="lead@example.test", password_hash="h",
                                     salt="s", role="team_lead")
            domain = BaseXDomainStore()
            first_orchard = domain.create_orchard(owner_id=farmer["id"], owner_email=farmer["email"],
                name="First Grove", latitude=34.7, longitude=10.7, area_ha=1.5,
                variety="Chemlali", tree_count=50, publicly_visible=False)
            second_orchard = domain.create_orchard(owner_id=stranger["id"], owner_email=stranger["email"],
                name="Second Grove", latitude=34.8, longitude=10.8, area_ha=1.0,
                variety="Chemlali", tree_count=30, publicly_visible=False)
            with BaseXDB(db_name=self.db_name) as db:
                for hid, orchard, owner, day in ((1, first_orchard, farmer, "2026-12-15"),
                                                 (2, second_orchard, stranger, "2026-12-16")):
                    db.put("harvests", hid, ET.Element("harvest", {"id":str(hid),
                        "orchardId":str(orchard["id"]),"ownerId":str(owner["id"]),
                        "harvestType":"planned","desiredDate":day,"estimatedKg":"400",
                        "status":"approved","updatedAt":day+"T08:00:00Z"}))
                tour = ET.Element("tour", {"id":"1","leadUserId":str(lead["id"]),
                    "scheduledDate":"2026-12-18","status":"planned"})
                ET.SubElement(tour,"harvestRef",{"ref":"1"})
                db.put("tours",1,tour)

            farmer_rows = api.handle("GET","/api/harvests",{},{},{},
                                     {"id":farmer["id"],"role":"farmer"},"")
            self.assertEqual([row["id"] for row in farmer_rows],[1])
            self.assertEqual(farmer_rows[0]["orchard_name"],"First Grove")
            self.assertEqual(farmer_rows[0]["farmer_name"],"Farmer")
            self.assertEqual(farmer_rows[0]["scheduled_date"],"2026-12-18")
            lead_rows = api.handle("GET","/api/harvests",{},{},{},
                                   {"id":lead["id"],"role":"team_lead"},"")
            self.assertEqual([row["id"] for row in lead_rows],[1])
            manager_rows = api.handle("GET","/api/harvests",{},{},{},
                                      {"id":manager["id"],"role":"collection_manager"},"")
            self.assertEqual([row["id"] for row in manager_rows],[2,1])
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_harvest_creation_and_admin_decision_persist_history_in_basex(self):
        from datetime import date, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store=BaseXIdentityStore()
            farmer=store.create_user(name="Farmer",email="farmer@example.test",password_hash="h",salt="s",role="farmer")
            manager=store.create_user(name="Manager",email="manager@example.test",password_hash="h",salt="s",role="collection_manager")
            lead=store.create_user(name="Lead",email="lead@example.test",password_hash="h",salt="s",role="team_lead")
            stranger=store.create_user(name="Stranger",email="stranger@example.test",password_hash="h",salt="s",role="farmer")
            orchard=BaseXDomainStore().create_orchard(owner_id=farmer["id"],owner_email=farmer["email"],
                name="Harvest Grove",latitude=34.7,longitude=10.7,area_ha=1.5,variety="Chemlali",
                tree_count=50,publicly_visible=False)
            result=api.handle("POST","/api/harvests",{}, {"orchard_id":orchard["id"],
                "harvest_type":"planned","desired_date":(date.today()+timedelta(days=3)).isoformat(),
                "estimated_kg":600},{},{"id":farmer["id"],"role":"farmer"},"")
            self.assertEqual(result["status"],"pending_review")
            pending=BaseXDomainStore().harvest_by_id(result["id"])
            self.assertEqual(pending["status"],"pending_review")
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.get("harvests",result["id"]).findall("history")),1)
                self.assertEqual(len(db.find("xml_exchanges",kind="harvest")),1)
                self.assertEqual(len(db.find("notifications",userId=manager["id"])),1)

            decision=api.handle("PATCH",f"/api/harvests/{result['id']}/decision",{},
                {"decision":"approved","note":"Conforme"},{},
                {"id":manager["id"],"role":"collection_manager"},"")
            self.assertEqual(decision["status"],"approved")
            with BaseXDB(db_name=self.db_name) as db:
                tour=ET.Element("tour",{"id":"1","leadUserId":str(lead["id"]),
                    "scheduledDate":"2026-12-18","status":"planned"})
                ET.SubElement(tour,"harvestRef",{"ref":str(result["id"])})
                db.put("tours",1,tour)
                document=db.get("harvests",result["id"])
                self.assertEqual(document.get("status"),"approved")
                self.assertEqual(len(document.findall("history")),2)
                self.assertEqual(len(db.find("notifications",userId=farmer["id"])),1)
            owner_history=api.handle("GET",f"/api/harvests/{result['id']}/history",{},{},{},
                {"id":farmer["id"],"role":"farmer"},"")
            self.assertEqual([event["status"] for event in owner_history],["pending_review","approved"])
            self.assertEqual(owner_history[1]["actor_name"],"Manager")
            lead_history=api.handle("GET",f"/api/harvests/{result['id']}/history",{},{},{},
                {"id":lead["id"],"role":"team_lead"},"")
            self.assertEqual(len(lead_history),2)
            with self.assertRaises(api.APIError) as hidden:
                api.handle("GET",f"/api/harvests/{result['id']}/history",{},{},{},
                    {"id":stranger["id"],"role":"farmer"},"")
            self.assertEqual(hidden.exception.status,404)
            with self.assertRaises(api.APIError) as duplicate:
                api.handle("PATCH",f"/api/harvests/{result['id']}/decision",{},
                    {"decision":"rejected","note":"Trop tard"},{},
                    {"id":manager["id"],"role":"collection_manager"},"")
            self.assertEqual(duplicate.exception.status,409)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_alert_lifecycle_and_urgent_harvest_use_basex(self):
        from datetime import date, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store=BaseXIdentityStore()
            farmer=store.create_user(name="Farmer",email="farmer@example.test",password_hash="h",salt="s",role="farmer")
            manager=store.create_user(name="Manager",email="manager@example.test",password_hash="h",salt="s",role="collection_manager")
            stranger=store.create_user(name="Stranger",email="stranger@example.test",password_hash="h",salt="s",role="farmer")
            orchard=BaseXDomainStore().create_orchard(owner_id=farmer["id"],owner_email=farmer["email"],
                name="Alert Grove",latitude=34.7,longitude=10.7,area_ha=1.5,variety="Chemlali",
                tree_count=50,publicly_visible=False)
            farmer_actor={"id":farmer["id"],"role":"farmer"}
            manager_actor={"id":manager["id"],"role":"collection_manager"}
            alert=api.handle("POST","/api/alerts",{}, {"orchard_id":orchard["id"],"alert_type":"rain",
                "description":"Pluie forte","latitude":34.71,"longitude":10.71},{},farmer_actor,"")
            self.assertEqual(alert["status"],"new")
            owner_rows=api.handle("GET","/api/alerts",{},{},{},farmer_actor,"")
            self.assertEqual([item["id"] for item in owner_rows],[alert["id"]])
            self.assertEqual(owner_rows[0]["orchard_name"],"Alert Grove")
            manager_rows=api.handle("GET","/api/alerts",{},{},{},manager_actor,"")
            self.assertEqual(len(manager_rows[0]["history"]),1)
            with self.assertRaises(api.APIError) as hidden:
                api.handle("GET",f"/api/alerts/{alert['id']}/history",{},{},{},
                    {"id":stranger["id"],"role":"farmer"},"")
            self.assertEqual(hidden.exception.status,404)
            result=api.handle("PATCH",f"/api/alerts/{alert['id']}/treat",{}, {
                "action_kind":"urgent_harvest","desired_date":(date.today()+timedelta(days=4)).isoformat(),
                "estimated_kg":450,
            },{},manager_actor,"")
            self.assertEqual(result["status"],"in_progress")
            history=api.handle("GET",f"/api/alerts/{alert['id']}/history",{},{},{},farmer_actor,"")
            self.assertEqual([item["status"] for item in history],["new","in_progress"])
            self.assertEqual(len(api.handle("GET","/api/harvests",{},{},{},farmer_actor,"")),1)
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("xml_exchanges",kind="alert")),1)
                self.assertEqual(len(db.find("xml_exchanges",kind="harvest")),1)
                self.assertTrue(db.find("notifications",userId=farmer["id"]))
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_tour_listing_planning_and_maturity_override_use_basex(self):
        from datetime import date, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store=BaseXIdentityStore()
            farmer=store.create_user(name="Farmer",email="farmer@example.test",password_hash="h",salt="s",role="farmer")
            manager=store.create_user(name="Manager",email="manager@example.test",password_hash="h",salt="s",role="collection_manager")
            lead=store.create_user(name="Lead",email="lead@example.test",password_hash="h",salt="s",role="team_lead")
            other_lead=store.create_user(name="Other Lead",email="other-lead@example.test",password_hash="h",salt="s",role="team_lead")
            logistics=store.create_user(name="Logistics",email="logistics@example.test",password_hash="h",salt="s",role="logistics_manager")
            mill=store.create_user(name="Mill",email="mill@example.test",password_hash="h",salt="s",role="mill_manager")
            outsider=store.create_user(name="Outsider",email="outsider@example.test",password_hash="h",salt="s",role="farmer")
            orchard=BaseXDomainStore().create_orchard(owner_id=farmer["id"],owner_email=farmer["email"],
                name="Tour Grove",latitude=34.7,longitude=10.7,area_ha=1.5,variety="Chemlali",
                tree_count=50,publicly_visible=False)
            manager_actor={"id":manager["id"],"role":"collection_manager"}
            farmer_actor={"id":farmer["id"],"role":"farmer"}
            harvest=api.handle("POST","/api/harvests",{}, {"orchard_id":orchard["id"],
                "harvest_type":"planned","desired_date":(date.today()+timedelta(days=5)).isoformat(),
                "estimated_kg":500},{},farmer_actor,"")
            api.handle("PATCH",f"/api/harvests/{harvest['id']}/decision",{},
                {"decision":"approved","note":"Prête"},{},manager_actor,"")
            issue=api.handle("POST","/api/maturity/check",{}, {"harvest_ids":[harvest["id"]]}, {},manager_actor,"")
            self.assertEqual(issue["issues"][0]["harvest_id"],harvest["id"])
            schedule={"harvest_ids":[harvest["id"]],"scheduled_date":(date.today()+timedelta(days=8)).isoformat(),
                "lead_user_id":lead["id"],"notes":"Équipe nord"}
            with self.assertRaises(api.APIError) as blocked:
                api.handle("POST","/api/tours",{},schedule,{},manager_actor,"")
            self.assertEqual(blocked.exception.status,409)
            schedule["maturity_override"]=True
            tour=api.handle("POST","/api/tours",{},schedule,{},manager_actor,"")
            self.assertEqual(tour["harvest_ids"],[harvest["id"]])
            self.assertEqual(tour["maturity_warnings"][0]["harvest_id"],harvest["id"])
            self.assertEqual(api.handle("GET","/api/tours",{},{},{},manager_actor,"")[0]["harvest_count"],1)
            self.assertEqual(api.handle("GET","/api/tours",{},{},{},farmer_actor,"")[0]["id"],tour["id"])
            self.assertEqual(api.handle("GET","/api/tours",{},{},{},
                {"id":outsider["id"],"role":"farmer"},""),[])
            self.assertEqual(BaseXDomainStore().harvest_by_id(harvest["id"])["status"],"scheduled")
            bin_resource=api.handle("POST","/api/resources",{}, {"kind":"bin","code":"BIN-1",
                "name":"Benne 1","capacity_kg":800,"quantity":1},{},
                {"id":logistics["id"],"role":"logistics_manager"},"")
            assignment=api.handle("POST","/api/tours/assign",{}, {"tour_id":tour["id"],
                "assignments":[{"resource_id":bin_resource["id"],"quantity":1}]},{},manager_actor,"")
            self.assertEqual(assignment["count"],1)
            resource_rows=api.handle("GET","/api/resources",{},{},{},
                {"id":logistics["id"],"role":"logistics_manager"},"")
            self.assertEqual(resource_rows[0]["code"],"BIN-1")
            with self.assertRaises(api.APIError) as linked:
                api.handle("DELETE",f"/api/resources/{bin_resource['id']}",{},{},{},
                    {"id":logistics["id"],"role":"logistics_manager"},"")
            self.assertEqual(linked.exception.status,409)
            with self.assertRaises(api.APIError) as hidden_tour:
                api.handle("PATCH","/api/tours/progress",{}, {"tour_id":tour["id"],"status":"in_progress"},{},
                    {"id":other_lead["id"],"role":"team_lead"},"")
            self.assertEqual(hidden_tour.exception.status,404)
            self.assertEqual(api.handle("PATCH","/api/tours/progress",{},
                {"tour_id":tour["id"],"status":"in_progress"},{},
                {"id":lead["id"],"role":"team_lead"},"")["status"],"in_progress")
            with self.assertRaises(api.APIError) as over_capacity:
                api.handle("POST","/api/recolte-entries",{}, {"tour_id":tour["id"],
                    "harvest_id":harvest["id"],"quantity_kg":900,"bin_id":bin_resource["id"]},{},
                    {"id":lead["id"],"role":"team_lead"},"")
            self.assertEqual(over_capacity.exception.status,409)
            entry=api.handle("POST","/api/recolte-entries",{}, {"tour_id":tour["id"],
                "harvest_id":harvest["id"],"quantity_kg":400,"bin_id":bin_resource["id"]},{},
                {"id":lead["id"],"role":"team_lead"},"")
            self.assertEqual(entry["warning"],"")
            deliveries=api.handle("GET","/api/deliveries",{},{},{},
                {"id":mill["id"],"role":"mill_manager"},"")
            self.assertEqual(len(deliveries),1)
            delivery_id=deliveries[0]["id"]
            received=api.handle("PATCH","/api/deliveries/receive",{}, {"id":delivery_id},{},
                {"id":mill["id"],"role":"mill_manager"},"")
            self.assertEqual(received["status"],"received")
            weighed=api.handle("PATCH","/api/deliveries/weight",{}, {"id":delivery_id,
                "weight_kg":390,"quality":"Bonne","notes":"Échantillon conforme"},{},
                {"id":mill["id"],"role":"mill_manager"},"")
            self.assertEqual(weighed["weight_kg"],390)
            self.assertEqual(api.handle("PATCH","/api/tours/progress",{},
                {"tour_id":tour["id"],"status":"completed"},{},
                {"id":lead["id"],"role":"team_lead"},"")["status"],"completed")
            self.assertEqual(BaseXDomainStore().harvest_by_id(harvest["id"])["status"],"completed")
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("notifications",userId=farmer["id"])),5)
                self.assertEqual(len(db.find("audit",action="plan")),1)
                self.assertEqual(len(db.find("audit",action="progress")),2)
                self.assertEqual(len(db.find("deliveries",tourId=tour["id"])),1)
                self.assertEqual(len(db.find("harvest_entries",tourId=tour["id"])),1)
                self.assertEqual(float(db.get("deliveries",delivery_id).get("weightKg")),390)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_resource_calendar_and_blocks_use_basex(self):
        from datetime import date, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            user=BaseXIdentityStore().create_user(name="Logistics",email="logistics@example.test",
                password_hash="h",salt="s",role="logistics_manager")
            actor={"id":user["id"],"role":"logistics_manager"}
            resource=api.handle("POST","/api/resources",{}, {"kind":"worker","code":"WRK-1",
                "name":"Équipe oléicole","specialty":"Taille","quantity":3},{},actor,"")
            initial=api.handle("GET","/api/calendar",{},{},{},actor,"")
            self.assertEqual(initial["assignments"][0]["resource_id"],resource["id"])
            first=(date.today()+timedelta(days=10)).isoformat()
            last=(date.today()+timedelta(days=12)).isoformat()
            created=api.handle("POST","/api/calendar/blocks",{}, {"resource_id":resource["id"],
                "start_date":first,"end_date":last,"reason":"Entretien du matériel"},{},actor,"")
            data=api.handle("GET","/api/calendar",{},{},{},actor,"")
            self.assertEqual(data["blocks"][0]["resource_name"],"Équipe oléicole")
            self.assertEqual(data["blocks"][0]["id"],created["id"])
            self.assertEqual(data["blocks"][0]["reason"],"Entretien du matériel")
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("users")),1)
                self.assertEqual(len(db.find("resource_blocks")),1)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_farmer_can_modify_or_cancel_harvest_and_release_planned_tour(self):
        from datetime import date, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store=BaseXIdentityStore()
            farmer=store.create_user(name="Farmer",email="farmer@example.test",password_hash="h",salt="s",role="farmer")
            manager=store.create_user(name="Manager",email="manager@example.test",password_hash="h",salt="s",role="collection_manager")
            lead=store.create_user(name="Lead",email="lead@example.test",password_hash="h",salt="s",role="team_lead")
            orchard=BaseXDomainStore().create_orchard(owner_id=farmer["id"],owner_email=farmer["email"],
                name="Editable Grove",latitude=34.7,longitude=10.7,area_ha=1.5,variety="Chemlali",
                tree_count=50,publicly_visible=False)
            farmer_actor={"id":farmer["id"],"role":"farmer"}; manager_actor={"id":manager["id"],"role":"collection_manager"}
            harvest_ids=[]
            for estimate in (300,450):
                created=api.handle("POST","/api/harvests",{}, {"orchard_id":orchard["id"],
                    "harvest_type":"planned","desired_date":(date.today()+timedelta(days=5)).isoformat(),
                    "estimated_kg":estimate},{},farmer_actor,"")
                api.handle("PATCH",f"/api/harvests/{created['id']}/decision",{},
                    {"decision":"approved","note":"Validée"},{},manager_actor,"")
                harvest_ids.append(created["id"])
            tour=api.handle("POST","/api/tours",{}, {"harvest_ids":harvest_ids,
                "scheduled_date":(date.today()+timedelta(days=8)).isoformat(),"lead_user_id":lead["id"],
                "maturity_override":True},{},manager_actor,"")
            edited=api.handle("PATCH",f"/api/harvests/{harvest_ids[0]}",{}, {
                "desired_date":(date.today()+timedelta(days=12)).isoformat(),"estimated_kg":320},{},farmer_actor,"")
            self.assertEqual(edited["status"],"pending_review")
            with BaseXDB(db_name=self.db_name) as db:
                remaining=db.get("tours",tour["id"])
                self.assertEqual([ref.get("ref") for ref in remaining.findall("harvestRef")],[str(harvest_ids[1])])
            cancelled=api.handle("PATCH",f"/api/harvests/{harvest_ids[1]}",{}, {"action":"cancel"},{},farmer_actor,"")
            self.assertEqual(cancelled["status"],"cancelled")
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(db.get("tours",tour["id"]).get("status"),"cancelled")
                self.assertFalse(db.get("tours",tour["id"]).findall("harvestRef"))
            with self.assertRaises(api.APIError) as duplicate_cancel:
                api.handle("PATCH",f"/api/harvests/{harvest_ids[1]}",{}, {"action":"cancel"},{},farmer_actor,"")
            self.assertEqual(duplicate_cancel.exception.status,409)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_dashboard_and_performance_metrics_read_basex_documents(self):
        from datetime import date, datetime, timedelta

        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store=BaseXIdentityStore()
            farmer=store.create_user(name="Farmer",email="farmer@example.test",password_hash="h",salt="s",role="farmer")
            manager=store.create_user(name="Manager",email="manager@example.test",password_hash="h",salt="s",role="collection_manager")
            orchard=BaseXDomainStore().create_orchard(owner_id=farmer["id"],owner_email=farmer["email"],
                name="Metric Grove",latitude=34.7,longitude=10.7,area_ha=2.0,variety="Chemlali",
                tree_count=80,publicly_visible=False)
            with BaseXDB(db_name=self.db_name) as db:
                db.put("harvests",1,ET.Element("harvest",{"id":"1","orchardId":str(orchard["id"]),
                    "ownerId":str(farmer["id"]),"harvestType":"planned","desiredDate":date.today().isoformat(),
                    "estimatedKg":"300","status":"completed"}))
                db.put("alerts",1,ET.Element("orchardAlert",{"id":"1","orchardId":str(orchard["id"]),
                    "ownerId":str(farmer["id"]),"type":"rain","status":"new","description":"Pluie",
                    "latitude":"34.7","longitude":"10.7"}))
                db.put("harvest_entries",1,ET.Element("harvestEntry",{"id":"1","tourId":"1","harvestId":"1",
                    "orchardId":str(orchard["id"]),"binId":"1","quantityKg":"600","recordedBy":str(farmer["id"]),
                    "recordedAt":datetime.now().astimezone().isoformat()}))
                db.put("resources","BIN-1",ET.Element("bin",{"id":"1","code":"BIN-1","name":"Benne",
                    "capacityKg":"1000","quantity":"1","state":"available","active":"true"}))
                db.put("tours",1,ET.Element("tour",{"id":"1","status":"completed",
                    "startedAt":(datetime.now().astimezone()-timedelta(hours=3)).isoformat(),
                    "completedAt":datetime.now().astimezone().isoformat()}))
            dashboard=api.handle("GET","/api/dashboard",{},{},{},{"id":farmer["id"],"role":"farmer"},"")
            self.assertEqual(dashboard["orchards"],1)
            self.assertEqual(dashboard["completed_harvests"],1)
            self.assertEqual(dashboard["open_alerts"],1)
            metrics=api.handle("GET","/api/performance",{"period":["all"]},{},{},
                {"id":manager["id"],"role":"collection_manager"},"")
            self.assertEqual(metrics["harvested_kg"],600)
            self.assertEqual(metrics["yield_kg_ha"],300)
            self.assertEqual(metrics["completed_tours"],1)
            self.assertEqual(metrics["bin_fill_percent"],60)
            with self.assertRaises(api.APIError):
                api.handle("GET","/api/performance",{"period":["bad"]},{},{},
                    {"id":manager["id"],"role":"collection_manager"},"")
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_xml_validation_logs_and_retry_lookup_use_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin=BaseXIdentityStore().create_user(name="Admin",email="admin@example.test",
                password_hash="h",salt="s",role="admin")
            actor={"id":admin["id"],"role":"admin"}
            valid=(Path(__file__).resolve().parents[1]/"samples"/"referentiels.xml").read_text(encoding="utf-8")
            response=api.handle("POST","/api/xml/validate",{}, {"kind":"references","xml":valid,
                "filename":"referentiels.xml"},{},actor,"")
            self.assertTrue(response["valid"])
            with self.assertRaises(api.APIError) as invalid_validation:
                api.handle("POST","/api/xml/validate",{}, {"kind":"references","xml":"<broken/>",
                    "filename":"broken.xml"},{},actor,"")
            self.assertEqual(invalid_validation.exception.status,422)
            with self.assertRaises(api.APIError) as bad_import:
                api.handle("POST","/api/xml/import",{}, {"kind":"references","xml":"<broken/>",
                    "filename":"retry-me.xml"},{},actor,"")
            self.assertEqual(bad_import.exception.status,422)
            logs=api.handle("GET","/api/xml/logs",{},{},{},actor,"")
            import_log=next(item for item in logs if item["direction"]=="import")
            self.assertTrue(import_log["can_retry"])
            validation_logs=[item for item in logs if item["direction"]=="validation"]
            self.assertEqual(len(validation_logs),2)
            self.assertTrue(all(not item["can_retry"] for item in validation_logs))
            with self.assertRaises(api.APIError) as retried:
                api.handle("POST",f"/api/xml/retry/{import_log['id']}",{},{},{},actor,"")
            self.assertEqual(retried.exception.status,422)
            newest=api.handle("GET","/api/xml/logs",{},{},{},actor,"")[0]
            self.assertEqual(newest["retry_of"],import_log["id"])
            with self.assertRaises(api.APIError) as missing:
                api.handle("POST","/api/xml/retry/9999",{},{},{},actor,"")
            self.assertEqual(missing.exception.status,404)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_xml_import_routes_write_references_measurements_and_capacities_to_basex(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin=BaseXIdentityStore().create_user(name="Admin",email="admin@example.test",
                password_hash="h",salt="s",role="admin")
            BaseXIdentityStore().create_user(name="Farmer",email="rahma@example.demo",
                password_hash="h",salt="s",role="farmer")
            actor={"id":admin["id"],"role":"admin"}
            root=Path(__file__).resolve().parents[1]
            def import_sample(kind, filename):
                xml=(root/"samples"/filename).read_text(encoding="utf-8")
                if filename in ("meteo.xml", "maturite.xml"):
                    xml=xml.replace("DÉMO · Domaine Chott Meriem", "Verger de démonstration")
                return api.handle("POST","/api/xml/import",{},
                    {"kind":kind,"xml":xml,"filename":filename},{},actor,"")

            references=import_sample("references","referentiels.xml")
            self.assertEqual(references["imported"],7)
            orchard=BaseXDomainStore().orchard_by_id(1)
            self.assertEqual(orchard["name"],"Verger de démonstration")
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("resources")),4)
                self.assertEqual(len(db.find("mills")),1)
            self.assertEqual(import_sample("weather","meteo.xml")["imported"],1)
            self.assertEqual(import_sample("maturity","maturite.xml")["imported"],1)
            self.assertEqual(import_sample("capacity","capacite.xml")["imported"],1)
            self.assertEqual(import_sample("harvest","recolte.xml")["imported"],1)
            self.assertEqual(import_sample("alert","alerte.xml")["imported"],1)
            tour_xml=("<planTournees dateGeneration=\"2026-12-10T08:00:00Z\"><vergers><verger id=\"1\" "
                "nom=\"Verger de démonstration\" courrielProprietaire=\"rahma@example.demo\" latitude=\"34.73\" "
                "longitude=\"10.76\" superficieHa=\"2.5\" variete=\"Chemlali\"><parcelles><parcelle numero=\"P1\" "
                "superficieHa=\"2.5\" variete=\"Chemlali\" nombreArbres=\"90\"/></parcelles></verger></vergers><recoltes>"
                "<recolte id=\"101\" vergerRef=\"1\" type=\"planifiee\" statut=\"en_attente\" "
                "dateSouhaitee=\"2026-12-15\" quantiteEstimeeKg=\"650\" dateCreation=\"2026-12-10T08:00:00Z\"/>"
                "</recoltes><ressources><tracteur code=\"TR-01\" nom=\"Tracteur\"/></ressources>"
                "<tournees><tournee id=\"8\" datePlanifiee=\"2026-12-15\" statut=\"planifiee\">"
                "<referenceRecolte reference=\"101\"/><affectation ressourceRef=\"TR-01\" quantite=\"1\"/>"
                "</tournee></tournees></planTournees>")
            self.assertEqual(api.handle("POST","/api/xml/import",{},
                {"kind":"tour","xml":tour_xml,"filename":"tournees.xml"},{},actor,"")["imported"],1)
            self.assertAlmostEqual(BaseXDomainStore().orchard_by_id(1)["maturity_score"],.81)
            self.assertIsNotNone(BaseXDomainStore().harvest_by_id(101))
            self.assertIsNotNone(BaseXDomainStore().alert_by_id(201))
            self.assertEqual(BaseXDomainStore().tours_for_user(actor)[0]["id"],8)
            resource_export=api.handle("POST","/api/xml/export/resources",{},{},{},actor,"")
            self.assertEqual(xml_service.validate_xml("references",resource_export["xml"]).tag,"referentiel")
            tour_export=api.handle("POST","/api/xml/export/tours",{},{},{},actor,"")
            self.assertEqual(xml_service.validate_xml("tour",tour_export["xml"]).tag,"planTournees")
            report_export=api.handle("POST","/api/xml/export/report",{}, {"period":"all"},{},actor,"")
            self.assertEqual(xml_service.validate_xml("report",report_export["xml"]).tag,"bilanCampagne")
            consistency=api.handle("GET","/api/xml/consistency",{},{},{},actor,"")
            self.assertEqual({item["kind"] for item in consistency},{"references","tour","report","harvest","alert"})
            self.assertTrue(all(item["valide"] and item["identiques"] for item in consistency))
            new_capacity=api.handle("POST","/api/capacities",{}, {"mill_name":"Pressoir test",
                "capacity_kg":18000,"period_start":"2026-12-15","period_end":"2026-12-20"},{},actor,"")
            self.assertEqual(len(api.handle("GET","/api/capacities",{},{},{},actor,"")),3)
            self.assertGreater(new_capacity["id"],0)
            synced=api.handle("POST","/api/xml/sync/weather",{},{},{},actor,"")
            self.assertEqual((synced["kind"],synced["imported"]),("weather",1))
            with BaseXDB(db_name=self.db_name) as db:
                self.assertEqual(len(db.find("weather_measurements")),2)
                self.assertEqual(len(db.find("maturity_measurements")),1)
                self.assertEqual(len(db.find("mills")),3)
                logs=db.find("xml_exchanges")
                self.assertEqual(sum(node.get("status")=="success" for node in logs),15)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_report_export_formats_small_decimals_as_valid_xsd_decimal(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin = BaseXIdentityStore().create_user(name="Admin", email="admin@example.test",
                password_hash="h", salt="s", role="admin")
            metrics = {"yield_kg_ha": 3.8e-5, "average_delay_hours": 3.8e-5,
                "bin_fill_percent": 3.8e-5, "start_date": None,
                "end_date": "2026-12-11", "period": "all"}
            with patch.object(BaseXDomainStore, "performance_metrics", return_value=metrics):
                result = api.handle("POST", "/api/xml/export/report", {}, {"period": "all"}, {},
                    {"id": admin["id"], "role": "admin"}, "")
            root = xml_service.validate_xml("report", result["xml"])
            self.assertEqual(root.findtext("rendementKgParHa"), "0.000038")
            self.assertEqual(root.findtext("dureeMoyenneTourneeHeures"), "0.000038")
            self.assertEqual(root.findtext("tauxRemplissageBenne"), "0.000038")
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_alert_consistency_maps_stored_alert_type_to_exchange_type(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            admin = BaseXIdentityStore().create_user(name="Admin", email="admin@example.test",
                password_hash="h", salt="s", role="admin")
            alert = ET.Element("orchardAlert", {"id": "1", "orchardId": "1",
                "alertType": "ravageurs", "status": "new", "description": "Test",
                "latitude": "34.62", "longitude": "10.28",
                "createdAt": datetime.now(timezone.utc).isoformat()})
            with BaseXDB(db_name=self.db_name) as db:
                db.put("alerts", 1, alert)
            result = api.handle("GET", "/api/xml/consistency", {}, {}, {},
                {"id": admin["id"], "role": "admin"}, "")
            alert_result = next(item for item in result if item["kind"] == "alert")
            self.assertTrue(alert_result["valide"], alert_result["message"])
            self.assertTrue(alert_result["identiques"], alert_result["message"])
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_xml_exchange_log_stores_timestamp_for_ordering(self):
        old_backend, old_db, old_demo = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        try:
            store = BaseXIdentityStore()
            exchange_id = store.log_xml_exchange(direction="validation", kind="harvest",
                filename="recolte.xml", status="success", message="Test valide.")
            with BaseXDB(db_name=self.db_name) as db:
                saved = db.get("xml_exchanges", exchange_id)
            self.assertIsNotNone(saved.get("createdAt"))
            self.assertIsNotNone(datetime.fromisoformat(saved.get("createdAt")))
            self.assertTrue(store.xml_exchanges()[0]["created_at"])
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = old_backend, old_db, old_demo

    def test_ai_conversations_and_history_use_basex_and_enforce_ownership(self):
        old_backend, old_db, old_demo, old_key = config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE, config.GEMINI_API_KEY
        config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE = "basex", self.db_name, False
        config.GEMINI_API_KEY="test-key-not-a-real-secret"
        try:
            farmer=BaseXIdentityStore().create_user(name="Farmer",email="farmer@example.test",
                password_hash="h",salt="s",role="farmer")
            actor={"id":farmer["id"],"role":"farmer"}
            class FakeResponse:
                def __enter__(self): return self
                def __exit__(self,*args): return False
                def read(self,size=-1):
                    return json.dumps({"candidates":[{"content":{"parts":[{"text":"Réponse test."}]}}]}).encode()
            with patch("backend.api.urllib.request.urlopen",return_value=FakeResponse()):
                response=api.handle("POST","/api/help/chat",{}, {"message":"Bonjour"},{},actor,"")
            self.assertEqual(response["answer"],"Réponse test.")
            history=api.handle("GET","/api/help/history",{"conversation_id":[response["conversation_id"]]},{},{},actor,"")
            self.assertEqual([item["role"] for item in history],["user","model"])
            stranger=BaseXIdentityStore().create_user(name="Other",email="other@example.test",
                password_hash="h",salt="s",role="farmer")
            with self.assertRaises(api.APIError) as forbidden:
                api.handle("GET","/api/help/history",{"conversation_id":[response["conversation_id"]]},{},{},
                    {"id":stranger["id"],"role":"farmer"},"")
            self.assertEqual(forbidden.exception.status,404)
        finally:
            config.STORAGE_BACKEND, config.BASEX_DB, config.DEMO_MODE, config.GEMINI_API_KEY = old_backend, old_db, old_demo, old_key

    def test_user_values_are_bound_and_xml_escaped(self):
        unusual = 'Nom "] | db:drop("oliveconnect_test_fake") | "'
        user = ET.Element("user", {"id": "77", "name": unusual,
                                    "email": "test@example.test", "passwordHash": "h",
                                    "salt": "s", "role": "farmer", "active": "true"})
        with BaseXDB(db_name=self.db_name) as db:
            db.put("users", 77, user)
            saved = db.get("users", 77)
            self.assertEqual(saved.get("name"), unusual)
            self.assertEqual(db.find("users", email='x" ] | db:drop("fake")')[0:1], [])

    def test_sqlite_migration_preserves_accounts_and_nested_orchard_plots(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "old.sqlite3"
            legacy = sqlite3.connect(source)
            legacy.executescript(sqlite_source.SCHEMA)
            legacy.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",
                           ("Agricultrice démo", "farmer@example.test", "hash-test", "salt-test", "farmer"))
            legacy.execute("INSERT INTO olive_varieties(name,optimal_maturity) VALUES(?,?)", ("Chemlali", .84))
            legacy.execute("INSERT INTO orchards(owner_id,name,latitude,longitude,area_ha,variety,tree_count) VALUES(1,?,?,?,?,?,?)",
                           ("Verger démo", 34.73, 10.76, 2.5, "Chemlali", 120))
            geometry=json.dumps([[34.72,10.75],[34.72,10.76],[34.73,10.76],[34.73,10.75],[34.72,10.75]])
            legacy.execute("INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count,geometry_json) VALUES(1,?,?,?,?,?)",
                           ("P1", 2.5, "Chemlali", 120, geometry))
            legacy.execute("INSERT INTO ai_conversations(id,user_id) VALUES('conversation-1',1)")
            legacy.execute("INSERT INTO ai_messages(conversation_id,role,content) VALUES('conversation-1','user','Question conservée')")
            legacy.commit()
            legacy.close()
            migrate(source, self.db_name)
            migrate(source, self.db_name)  # Rejouer la migration ne crée pas un second document.
        with BaseXDB(db_name=self.db_name) as db:
            self.assertEqual(db.get("users", 1).get("email"), "farmer@example.test")
            self.assertEqual(len(db.find("users")), 1)
            orchard = db.get("orchards", 1)
            plots = orchard.findall("./plots/plot")
            self.assertEqual(len(plots), 1, ET.tostring(orchard, encoding="unicode"))
            self.assertEqual(plots[0].get("number"), "P1")
            self.assertEqual(len(plots[0].findall("./boundary/point")),5)
            messages=db.find("ai_messages",conversationId="conversation-1")
            self.assertEqual(len(messages),1)
            self.assertEqual(messages[0].findtext("content"),"Question conservée")
            self.assertEqual(plots[0].get("id"), "1")
            self.assertEqual(db.next_id("plots"), 2)
