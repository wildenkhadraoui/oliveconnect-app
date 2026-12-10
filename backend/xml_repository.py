"""Adaptateur de documents XML entre les modèles Python et les collections BaseX."""
from datetime import date, datetime
from xml.etree import ElementTree as ET

from . import models
from .basex_db import BaseXDB, STORAGE_ROOTS


COLLECTION_TAGS = {
    "users": "user", "sessions": "session", "registration_requests": "registrationRequest",
    "varieties": "variety", "orchards": "orchard", "harvests": "harvest", "alerts": "orchardAlert",
    "tours": "tour", "resources": "resource", "resource_blocks": "resourceBlock",
    "harvest_entries": "harvestEntry", "deliveries": "delivery", "mills": "millCapacity",
    "weather_measurements": "weatherMeasurement", "maturity_measurements": "maturityMeasurement",
    "notifications": "notification", "xml_exchanges": "xmlExchange", "audit": "auditEntry",
    "ai_conversations": "aiConversation", "ai_messages": "aiMessage",
}


def _xml_name(name):
    head, *tail = name.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in tail)


def _xml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _element(tag, value):
    """Convertit un dictionnaire métier en élément sans perdre les enfants composés."""
    attrs, children = {}, []
    for key, item in value.items():
        if item is None or key == "text":
            continue
        if isinstance(item, (dict, list)):
            for child_data in item if isinstance(item, list) else [item]:
                if isinstance(child_data, dict):
                    child_value = dict(child_data)
                    child_tag = child_value.pop("_tag", key.rstrip("s"))
                    children.append(_element(_xml_name(child_tag), child_value))
            continue
        attrs[_xml_name(key)] = _xml_value(item)
    node = ET.Element(tag, attrs)
    if value.get("text") is not None:
        node.text = str(value["text"])
    node.extend(children)
    return node


class XMLRepository:
    """Opérations métier simples sur BaseX; le SQL n'est pas utilisé ici."""

    def __init__(self, database: BaseXDB):
        self.database = database

    def get(self, collection, identifier):
        element = self.database.get(collection, identifier)
        return models.XMLObject.from_xml(element).to_dict() if element is not None else None

    def list(self, collection, **filters):
        element_filters = {_xml_name(key): value for key, value in filters.items()}
        return [models.XMLObject.from_xml(item).to_dict()
                for item in self.database.find(collection, **element_filters)]

    def save(self, collection, value, identifier=None):
        """Écrit un document validé; les nouveaux identifiants sont alloués atomiquement."""
        data = dict(value)
        tag = data.pop("_tag", COLLECTION_TAGS.get(collection))
        if collection == "resources":
            tag = data.get("kind", "resource")
            data.pop("kind", None)
            identifier = identifier or data.get("code")
        elif collection == "varieties":
            identifier = identifier or data.get("name")
        elif collection == "settings":
            identifier = identifier or "settings"
        if tag not in STORAGE_ROOTS.get(collection, {tag}):
            raise ValueError(f"Type XML non autorisé pour la collection {collection}.")
        element = _element(tag, data)
        if identifier is None:
            return self.database.put_next_id(collection, element)
        self.database.put(collection, identifier, element)
        return identifier

    def delete(self, collection, identifier):
        self.database.delete(collection, identifier)
