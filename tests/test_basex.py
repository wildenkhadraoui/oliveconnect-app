"""Tests d'intégration BaseX : ils échouent clairement si le serveur est arrêté."""
import sys
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config
from backend.basex_db import BaseX13Session, BaseXDB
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
        self.admin.execute(f"DROP DB {self.db_name}")

    def test_sequences_are_atomic_and_monotonic(self):
        with BaseXDB(db_name=self.db_name) as db:
            self.assertEqual(db.next_id("users"), 1)
            self.assertEqual(db.next_id("users"), 2)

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
            legacy.execute("INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count) VALUES(1,?,?,?,?)",
                           ("P1", 2.5, "Chemlali", 120))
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
