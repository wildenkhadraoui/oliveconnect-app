"""Systèmes externes fictifs pour reproduire des échanges XML en démo."""
import random
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree as ET

from . import xml_service
from .xml_names import to_french


class StationMeteoSimulee:
    @staticmethod
    def generer_xml(vergers, seed=2026):
        rng=random.Random(seed); root=ET.Element("weatherData")
        for v in vergers:
            ET.SubElement(root,"measurement",{"orchardRef":str(v["id"]),"rainMm":str(round(rng.uniform(0,20),1)),
                "temperatureC":str(round(rng.uniform(8,25),1)),"observedAt":datetime.now(timezone.utc).isoformat(),
                "source":"Station météo simulée"})
        text=xml_service.serialize_xml(to_french(root)); xml_service.validate_xml("weather",text); return text


class CapteurMaturiteSimule:
    # Scores de démonstration répartis sous, près et au-dessus du seuil usuel.
    # Les identifiants stables gardent une carte multicolore après chaque sync.
    SCORES_DEMO = (.44, .69, .88, .28, .78, .58, .93)

    @staticmethod
    def generer_xml(vergers, seed=2026):
        root=ET.Element("maturityData")
        for v in vergers:
            identifier=int(v["id"])
            score=CapteurMaturiteSimule.SCORES_DEMO[(identifier-1)%len(CapteurMaturiteSimule.SCORES_DEMO)]
            ET.SubElement(root,"measurement",{"orchardRef":str(v["id"]),"score":str(score),
                "observedAt":datetime.now(timezone.utc).isoformat()})
        text=xml_service.serialize_xml(to_french(root)); xml_service.validate_xml("maturity",text); return text


class PressoirSimule:
    @staticmethod
    def generer_xml():
        today=date.today(); root=ET.Element("capacityData")
        ET.SubElement(root,"capacity",{"mill":"Pressoir simulé de Sfax","capacityKg":"24000",
            "periodStart":today.isoformat(),"periodEnd":(today+timedelta(days=30)).isoformat()})
        text=xml_service.serialize_xml(to_french(root)); xml_service.validate_xml("capacity",text); return text
