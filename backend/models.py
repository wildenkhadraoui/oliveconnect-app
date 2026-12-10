"""Objets simples du modèle UML utilisés pour les échanges XML.

Les éléments XML imbriqués sont conservés dans l'ordre du document. Cette forme
générique rend la lecture et l'écriture faciles à expliquer et évite de perdre
des champs d'échange lorsqu'un document contient une extension connue du XSD.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
import re
from xml.etree import ElementTree as ET


def _convert(value):
    """Convertit les valeurs XML usuelles vers des types Python explicites."""
    if value in ("true", "false"):
        return value == "true"
    if len(value) == 10 and value[4:5] == "-" and value[7:8] == "-":
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    if "T" in value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def _xml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


@dataclass
class XMLObject:
    tag: str = ""
    attributes: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    text: str | None = None

    def to_xml(self):
        element = ET.Element(self.tag, {k: _xml_value(v) for k, v in self.attributes.items() if v is not None})
        if self.text is not None:
            element.text = str(self.text)
        for child in self.children:
            element.append(child.to_xml())
        return element

    @classmethod
    def from_xml(cls, element):
        target = cls
        if cls in (XMLObject, Ressource):
            target = RESOURCE_TYPES.get(element.tag, ENTITY_TYPES.get(element.tag, XMLObject))
        children = []
        for child in list(element):
            if cls is FluxMaturite and child.tag == "measurement":
                children.append(NiveauMaturité.from_xml(child))
            elif cls is FluxCapacite and child.tag == "capacity":
                children.append(Pressoir.from_xml(child))
            else:
                children.append(XMLObject.from_xml(child))
        text = element.text
        if text is not None and not text.strip():
            text = None  # Ignore indentation-only text so formatting doesn't change object equality.
        return target(element.tag, {k: _convert(v) for k, v in element.attrib.items()}, children, text)

    def to_dict(self):
        """Retourne les attributs en clés Python usuelles et garde les éléments imbriqués."""
        result = {_snake_case(key): value for key, value in self.attributes.items()}
        for child in self.children:
            values = result.setdefault(_snake_case(child.tag), [])
            values.append(child.to_dict())
        if self.text is not None:
            result["text"] = self.text
        return result


def _snake_case(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


@dataclass
class Utilisateur(XMLObject): pass
@dataclass
class Variete(XMLObject): pass
@dataclass
class VariétéOlive(Variete): pass
@dataclass
class Parcelle(XMLObject): pass
@dataclass
class Verger(XMLObject): pass
@dataclass
class Ressource(XMLObject): pass
@dataclass
class Ouvrier(Ressource): pass
@dataclass
class Tracteur(Ressource): pass
@dataclass
class Benne(Ressource): pass
@dataclass
class Equipement(Ressource): pass
@dataclass
class Pressoir(XMLObject): pass
@dataclass
class Recolte(XMLObject): pass
@dataclass
class Alerte(XMLObject): pass
@dataclass
class Affectation(XMLObject): pass
@dataclass
class Tournee(XMLObject): pass
@dataclass
class MesureMeteo(XMLObject): pass
@dataclass
class MesureMaturite(XMLObject): pass
@dataclass
class NiveauMaturité(MesureMaturite): pass
@dataclass
class Livraison(XMLObject): pass
@dataclass
class BilanCampagne(XMLObject): pass
@dataclass
class PlanTournees(XMLObject): pass
@dataclass
class Referentiel(XMLObject): pass
@dataclass
class FluxMeteo(XMLObject): pass
@dataclass
class FluxMaturite(XMLObject): pass
@dataclass
class FluxCapacite(XMLObject): pass
@dataclass
class Agriculteur(XMLObject): pass
@dataclass
class Notification(XMLObject): pass
@dataclass
class Matière(XMLObject): pass
@dataclass
class IndicateurRendement(XMLObject): pass
@dataclass
class Délai(XMLObject): pass
@dataclass
class TauxRemplissage(XMLObject): pass
@dataclass
class ServiceImport(XMLObject): pass
@dataclass
class ValidateurXSD(XMLObject): pass
@dataclass
class Sérialiseur(XMLObject): pass
@dataclass
class GestionnaireAlertes(XMLObject): pass
@dataclass
class GestionnaireRécoltes(XMLObject): pass
@dataclass
class GestionnaireTournées(XMLObject): pass


class StatutRecolteEnum(str, Enum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TypeRecolteEnum(str, Enum):
    PLANNED = "planned"
    URGENT = "urgent"


class StatutAlerteEnum(str, Enum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    TREATED = "treated"


class TypeAlerteEnum(str, Enum):
    MATURITE_OPTIMALE = "maturité optimale"
    PLUIE = "pluie"
    RAVAGEURS = "ravageurs"
    AUTRE = "autre"


class StatutVergerEnum(str, Enum):
    AVAILABLE = "available"
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ATTENTION = "attention"


class StatutTourneeEnum(str, Enum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class EtatRessourceEnum(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    MAINTENANCE = "maintenance"


class PeriodeBilanEnum(str, Enum):
    MONTH = "month"
    SEASON = "season"
    ALL = "all"


RESOURCE_TYPES = {"worker": Ouvrier, "tractor": Tracteur, "bin": Benne, "equipment": Equipement}
ENTITY_TYPES = {
    "user": Utilisateur, "variety": VariétéOlive, "plot": Parcelle, "orchard": Verger,
    "mill": Pressoir, "capacity": Pressoir, "harvest": Recolte, "orchardAlert": Alerte,
    "assignment": Affectation, "tour": Tournee, "measurement": MesureMeteo,
    "delivery": Livraison, "campaignReport": BilanCampagne,
    "weatherMeasurement": MesureMeteo, "maturityMeasurement": MesureMaturite,
    "aiConversation": XMLObject, "farmer": Agriculteur, "agriculteur": Agriculteur,
    "notification": Notification, "material": Matière, "matiere": Matière,
    "maturityLevel": NiveauMaturité, "yieldIndicator": IndicateurRendement,
    "delay": Délai, "fillRate": TauxRemplissage,
}
ROOT_TYPES = {
    "references": Referentiel, "weather": FluxMeteo, "maturity": FluxMaturite,
    "capacity": FluxCapacite, "harvest": Recolte, "alert": Alerte,
    "report": BilanCampagne, "tour": PlanTournees,
}
