"""Systèmes externes fictifs pour reproduire des échanges XML en démo."""
import random
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree as ET

from . import xml_service


class StationMeteoSimulee:
    @staticmethod
    def generer_xml(vergers, seed=2026):
        rng=random.Random(seed); root=ET.Element("weatherData")
        for v in vergers:
            ET.SubElement(root,"measurement",{"orchardRef":str(v["id"]),"rainMm":str(round(rng.uniform(0,20),1)),
                "temperatureC":str(round(rng.uniform(8,25),1)),"observedAt":datetime.now(timezone.utc).isoformat(),
                "source":"Station météo simulée"})
        text=xml_service.serialize_xml(root); xml_service.validate_xml("weather",text); return text


class CapteurMaturiteSimule:
    @staticmethod
    def generer_xml(vergers, seed=2026):
        rng=random.Random(seed); root=ET.Element("maturityData")
        days=max(0,(date.today()-date(date.today().year,10,1)).days)
        for v in vergers:
            score=min(.99,round(.25+days/240+rng.uniform(0,.08),2))
            ET.SubElement(root,"measurement",{"orchardRef":str(v["id"]),"score":str(score),
                "observedAt":datetime.now(timezone.utc).isoformat()})
        text=xml_service.serialize_xml(root); xml_service.validate_xml("maturity",text); return text


class PressoirSimule:
    @staticmethod
    def generer_xml():
        today=date.today(); root=ET.Element("capacityData")
        ET.SubElement(root,"capacity",{"mill":"Pressoir simulé de Sfax","capacityKg":"24000",
            "periodStart":today.isoformat(),"periodEnd":(today+timedelta(days=30)).isoformat()})
        text=xml_service.serialize_xml(root); xml_service.validate_xml("capacity",text); return text
