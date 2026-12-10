"""Tests d'intégration BaseX : ils échouent clairement si le serveur est arrêté."""
import sys
import unittest
import uuid
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config
from backend.basex_db import BaseX13Session, BaseXDB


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

    def test_invalid_xml_is_rejected_before_write(self):
        with BaseXDB(db_name=self.db_name) as db:
            invalid = ET.Element("user", {"id": "1", "name": "N", "email": "bad",
                                           "passwordHash": "hash", "salt": "salt",
                                           "role": "farmer", "active": "true"})
            with self.assertRaisesRegex(ValueError, "XSD stockage"):
                db.put("users", 1, invalid)
            self.assertIsNone(db.get("users", 1))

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
