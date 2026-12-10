from pathlib import Path
import unittest

from backend import xml_service


class XMLSampleTests(unittest.TestCase):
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
