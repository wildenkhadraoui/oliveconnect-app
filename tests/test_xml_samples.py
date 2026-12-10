from pathlib import Path
import unittest
from datetime import datetime, date

from backend import xml_service


class XMLSampleTests(unittest.TestCase):
    def test_demo_maturity_sync_covers_all_colored_stages(self):
        from xml.etree import ElementTree as ET
        from backend.simulators import CapteurMaturiteSimule

        xml = CapteurMaturiteSimule.generer_xml([{"id": number} for number in range(1, 8)])
        scores = [float(item.get("score")) for item in ET.fromstring(xml)]
        ratios = [score / .72 for score in scores]
        stages = {"early" if ratio < .62 else "growing" if ratio < .86 else
                  "approaching" if ratio < 1 else "ready" for ratio in ratios}
        self.assertEqual(stages, {"early", "growing", "approaching", "ready"})

    def test_samples_are_valid(self):
        """Chaque exemple livré doit respecter son schéma XSD d'échange."""
        for path in sorted((Path(__file__).resolve().parents[1] / "samples").glob("*.xml")):
            with self.subTest(fichier=path.name):
                self.assertIn(path.stem, xml_service.SCHEMAS)
                xml_service.validate_xml(path.stem, path.read_text(encoding="utf-8"))

    def test_harvest_status_is_an_enumeration(self):
        """Une valeur de statut inconnue est refusée par le XSD."""
        xml = (Path(__file__).resolve().parents[1] / "samples" / "harvest.xml").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Document XML refusé"):
            xml_service.validate_xml("harvest", xml.replace('status="pending_review"', 'status="banane"'))

    def test_validation_reports_more_than_one_schema_error(self):
        xml = '<harvest id="1" orchardRef="1" type="planned" status="banane" estimatedKg="2" createdAt="2026-12-10T08:00:00Z"/>'
        with self.assertRaises(ValueError) as caught:
            xml_service.validate_xml("harvest", xml)
        self.assertIn("erreur", str(caught.exception))
        self.assertIn("/harvest", str(caught.exception))

    def test_tour_keyref_rejects_unknown_resource(self):
        xml = (Path(__file__).resolve().parents[1] / "samples" / "tour.xml").read_text(encoding="utf-8")
        xml = xml.replace('resourceRef="TR-01"', 'resourceRef="ABSENT-99"')
        with self.assertRaises(ValueError):
            xml_service.validate_xml("tour", xml)

    def test_exchange_documents_round_trip_through_business_objects(self):
        for path in sorted((Path(__file__).resolve().parents[1] / "samples").glob("*.xml")):
            with self.subTest(fichier=path.name):
                source = path.read_text(encoding="utf-8")
                objet = xml_service.deserialiser(path.stem, source)
                rebuilt = xml_service.serialiser(objet, path.stem)
                self.assertEqual(objet, xml_service.deserialiser(path.stem, rebuilt))

    def test_xml_objects_use_uml_classes_and_typed_dates(self):
        from backend.models import MesureMaturite, Recolte, Verger

        references = (Path(__file__).resolve().parents[1] / "samples" / "references.xml").read_text(encoding="utf-8")
        orchard = xml_service.deserialiser("references", references).children[1].children[0]
        self.assertIsInstance(orchard, Verger)

        harvest_xml = (Path(__file__).resolve().parents[1] / "samples" / "harvest.xml").read_text(encoding="utf-8")
        harvest = xml_service.deserialiser("harvest", harvest_xml)
        self.assertIsInstance(harvest, Recolte)
        self.assertIsInstance(harvest.attributes["desiredDate"], date)
        self.assertIsInstance(harvest.attributes["createdAt"], datetime)

        maturity_xml = (Path(__file__).resolve().parents[1] / "samples" / "maturity.xml").read_text(encoding="utf-8")
        measure = xml_service.deserialiser("maturity", maturity_xml).children[0]
        self.assertIsInstance(measure, MesureMaturite)
