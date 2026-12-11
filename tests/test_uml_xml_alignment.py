import sys
import unittest
from enum import Enum
from pathlib import Path
from xml.etree import ElementTree as ET

import xmlschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import models
from backend.xml_names import VALUES_FR

NS = {"xs": "http://www.w3.org/2001/XMLSchema"}


class UMLXmlAlignmentTests(unittest.TestCase):
    def test_all_schemas_compile_and_have_no_anonymous_complex_types(self):
        for path in sorted((ROOT / "schemas").rglob("*.xsd")):
            with self.subTest(schema=path.name):
                xmlschema.XMLSchema(str(path))
                root = ET.parse(path).getroot()
                anonymous = [node for node in root.iter(f"{{{NS['xs']}}}complexType") if not node.get("name")]
                self.assertFalse(anonymous, f"Types anonymes dans {path}: {len(anonymous)}")

    def test_analysis_classes_have_named_xsd_types_and_python_classes(self):
        expected = {
            "Agriculteur": "AgriculteurType", "Verger": "VergerType", "Parcelle": "ParcelleType",
            "VariétéOlive": "VarieteOliveType", "NiveauMaturité": "NiveauMaturiteType",
            "Recolte": "RecolteType", "Alerte": "AlerteType", "Notification": "NotificationType",
            "Tournee": "TourneeType", "Affectation": "AffectationType", "Ressource": "RessourceType",
            "Ouvrier": "OuvrierType", "Tracteur": "TracteurType", "Benne": "BenneType",
            "Matière": "MatiereType", "Equipement": "EquipementType", "Pressoir": "PressoirType",
            "IndicateurRendement": "IndicateurRendementType", "Délai": "DelaiType",
            "TauxRemplissage": "TauxRemplissageType", "ServiceImport": "ServiceImportType",
            "ValidateurXSD": "ValidateurXSDType", "Sérialiseur": "SerialiseurType",
            "GestionnaireAlertes": "GestionnaireAlertesType",
            "GestionnaireRécoltes": "GestionnaireRecoltesType",
            "GestionnaireTournées": "GestionnaireTourneesType",
        }
        xsd_types = set()
        for path in (ROOT / "schemas").rglob("*.xsd"):
            root = ET.parse(path).getroot()
            xsd_types.update(node.get("name") for node in root.findall("xs:complexType", NS))
        python_classes = {name for name, value in vars(models).items() if isinstance(value, type)}
        for class_name, type_name in expected.items():
            with self.subTest(class_name=class_name):
                self.assertIn(class_name, python_classes)
                self.assertIn(type_name, xsd_types)

    def test_python_enumerations_match_common_xsd_values(self):
        root = ET.parse(ROOT / "schemas" / "commun.xsd").getroot()
        xsd_enums = {
            node.get("name"): {item.get("value") for item in node.findall(".//xs:enumeration", NS)}
            for node in root.findall("xs:simpleType", NS)
            if node.findall(".//xs:enumeration", NS)
        }
        for name, values in xsd_enums.items():
            with self.subTest(enum=name):
                python_enum = getattr(models, name)
                self.assertTrue(issubclass(python_enum, Enum))
                self.assertEqual({VALUES_FR.get(item.value, item.value) for item in python_enum}, values)

    def test_alert_longitude_uses_longitude_range(self):
        root = ET.parse(ROOT / "schemas" / "alerte.xsd").getroot()
        alert_type = next(node for node in root.findall("xs:complexType", NS) if node.get("name") == "AlerteType")
        longitude = next(node for node in alert_type.findall("xs:attribute", NS) if node.get("name") == "longitude")
        self.assertEqual(longitude.get("type"), "LongitudeType")


if __name__ == "__main__":
    unittest.main()
