from pathlib import Path
from xml.etree import ElementTree as etree
import xmlschema
from . import config, models
from .xml_names import to_french, to_internal

SCHEMAS = {
    "references": "referentiels.xsd",
    "weather": "meteo.xsd",
    "maturity": "maturite.xsd",
    "capacity": "capacite.xsd",
    "harvest": "recolte.xsd",
    "alert": "alerte.xsd",
    "report": "bilan-campagne.xsd",
    "tour": "tournees.xsd",
}
SAMPLE_KINDS = {
    "referentiels": "references", "meteo": "weather", "maturite": "maturity",
    "capacite": "capacity", "recolte": "harvest", "alerte": "alert",
    "bilan-campagne": "report", "tournees": "tour",
}
ROOTS = {"references":"referentiel", "weather":"donneesMeteo", "maturity":"donneesMaturite",
         "capacity":"donneesCapacite", "harvest":"recolte", "alert":"alerte",
         "report":"bilanCampagne", "tour":"planTournees"}
_SCHEMA_CACHE = {}

def _traduire(reason):
    """Traduit les erreurs XSD les plus fréquentes sans masquer le message source."""
    text = str(reason)
    replacements = {
        "missing required attribute": "attribut obligatoire manquant",
        "is not an element of the set": "valeur non autorisée (énumération)",
        "not found for XsdKey": "référence vers un identifiant inexistant",
        "is not a valid value": "valeur invalide",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text

def validate_xml(kind, xml_text):
    if kind not in SCHEMAS:
        raise ValueError("Type XML inconnu.")
    if "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        raise ValueError("Document XML refusé : déclarations DTD et entités interdites.")
    schema_path = config.SCHEMA_DIR / SCHEMAS[kind]
    try:
        if kind not in _SCHEMA_CACHE:
            _SCHEMA_CACHE[kind] = xmlschema.XMLSchema(
                str(schema_path), base_url=str(config.SCHEMA_DIR),
                allow="sandbox", defuse="always")
        schema = _SCHEMA_CACHE[kind]
        root = etree.fromstring(xml_text)
        expected = ROOTS.get(kind)
        if expected and root.tag != expected:
            raise ValueError(f"Document XML refusé : racine attendue « {expected} », reçue « {root.tag} ».")
        errors = list(schema.iter_errors(xml_text))[:5]
        if errors:
            parts = []
            for error in errors:
                reason = _traduire(error.reason or str(error))
                line = getattr(error, "sourceline", None)
                path = getattr(error, "path", None)
                where = f"Ligne {line}" if line else "Document"
                if path:
                    where += f", {path}"
                parts.append(f"• {where} : {reason}")
            raise ValueError(f"Document XML refusé ({len(errors)} erreur(s)) : " + " ".join(parts))
        return root
    except ValueError:
        raise
    except (etree.ParseError, xmlschema.XMLSchemaException, OSError) as exc:
        line = getattr(exc, "line", None)
        reason = getattr(exc, "reason", None) or str(exc).splitlines()[0]
        location = f"Ligne {line}: " if line else ""
        raise ValueError("Document XML refusé : " + location + reason)


def serialize_xml(root):
    etree.indent(root, space="  ")
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def serialiser(objet, kind):
    """Sérialise un objet métier puis vérifie le résultat avec le XSD."""
    if kind not in SCHEMAS:
        raise ValueError("Type XML inconnu.")
    xml = serialize_xml(to_french(objet.to_xml()))
    validate_xml(kind, xml)
    return xml


def deserialiser(kind, xml_text):
    """Valide le document reçu avant de le reconstruire en objet métier."""
    root = to_internal(validate_xml(kind, xml_text))
    model = models.ROOT_TYPES[kind]
    return model.from_xml(root)
