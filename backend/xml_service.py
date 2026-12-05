from pathlib import Path
from xml.etree import ElementTree as etree
import xmlschema
from . import config

SCHEMAS = {
    "references": "references.xsd",
    "weather": "weather.xsd",
    "maturity": "maturity.xsd",
    "capacity": "capacity.xsd",
    "harvest": "harvest.xsd",
    "alert": "alert.xsd",
    "report": "report.xsd",
}
def validate_xml(kind, xml_text):
    if kind not in SCHEMAS:
        raise ValueError("Type XML inconnu.")
    if "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        raise ValueError("Document XML refusé : déclarations DTD et entités interdites.")
    schema_path = config.SCHEMA_DIR / SCHEMAS[kind]
    try:
        schema = xmlschema.XMLSchema(
            str(schema_path),
            base_url=str(config.SCHEMA_DIR),
            allow="sandbox",
            defuse="always",
        )
        schema.validate(xml_text)
        root = etree.fromstring(xml_text)
        return root
    except (etree.ParseError, xmlschema.XMLSchemaException, OSError) as exc:
        line = getattr(exc, "line", None)
        reason = getattr(exc, "reason", None) or str(exc).splitlines()[0]
        location = f"Ligne {line}: " if line else ""
        raise ValueError("Document XML refusé : " + location + reason)


def serialize_xml(root):
    etree.indent(root, space="  ")
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def export_report(rows):
    root = etree.Element("campaignReport", {"generatedAt": __import__("datetime").datetime.now().astimezone().isoformat()})
    totals = etree.SubElement(root, "totals")
    for key, value in rows.items():
        etree.SubElement(totals, key).text = str(value)
    return serialize_xml(root)
