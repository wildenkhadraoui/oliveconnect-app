"""Copie les données SQLite existantes vers les documents XML BaseX, sans supprimer la source."""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config
from backend.basex_db import BaseXDB, COLLECTIONS


TABLES = {
    "users": ("users", "id"), "sessions": ("sessions", "token_hash"),
    "registration_requests": ("registration_requests", "id"),
    "varieties": ("olive_varieties", "name"), "orchards": ("orchards", "id"),
    "harvests": ("harvest_requests", "id"), "alerts": ("alerts", "id"),
    "tours": ("tours", "id"), "resources": ("resources", "code"),
    "resource_blocks": ("resource_blocks", "id"), "harvest_entries": ("harvest_entries", "id"),
    "deliveries": ("deliveries", "id"), "mills": ("mill_capacities", "id"),
    "weather_measurements": ("weather_measurements", "id"),
    "maturity_measurements": ("maturity_measurements", "id"),
    "notifications": ("notifications", "id"), "xml_exchanges": ("xml_exchanges", "id"),
    "audit": ("audit_log", "id"), "ai_conversations": ("ai_conversations", "id"),
}
ROOTS = {
    "users": "user", "sessions": "session", "registration_requests": "registrationRequest",
    "harvest_history": "harvestHistory", "harvests": "harvest", "alerts": "orchardAlert",
    "alert_history": "alertHistory", "tours": "tour", "resources": None,
    "resource_blocks": "resourceBlock", "harvest_entries": "harvestEntry", "deliveries": "delivery",
    "mills": "millCapacity", "weather_measurements": "weatherMeasurement",
    "maturity_measurements": "maturityMeasurement", "notifications": "notification",
    "xml_exchanges": "xmlExchange", "audit": "auditEntry", "ai_conversations": "aiConversation",
}


def camel(name):
    parts = name.split("_")
    return parts[0] + "".join(part.title() for part in parts[1:])


def attrs(row, omit=()):
    result = {}
    for key, value in row.items():
        if key in omit or value is None or isinstance(value, bytes):
            continue
        if key.endswith("_at") and isinstance(value, str) and "T" not in value:
            value = value.replace(" ", "T") + "Z"
        result[camel(key)] = str(value)
    return result


def rows(db, table):
    return [dict(row) for row in db.execute(f"SELECT * FROM {table}").fetchall()]


def add_plots(db, orchard_element, orchard_id):
    plots = db.execute("SELECT * FROM plots WHERE orchard_id=? ORDER BY code", (orchard_id,)).fetchall()
    if not plots:
        return
    plots_element = ET.SubElement(orchard_element, "plots")
    for row in plots:
        plot = ET.SubElement(plots_element, "plot", {
            "id": str(row["id"]),
            "number": str(row["code"]), "areaHa": str(row["area_ha"]),
            "variety": str(row["variety"]), "treeCount": str(row["tree_count"]),
        })
        try:
            shape = json.loads(row["geometry_json"] or "null")
            points = shape if isinstance(shape, list) else shape.get("points", []) if isinstance(shape, dict) else []
            normalized = []
            for point in points:
                if isinstance(point, (list, tuple)) and len(point) >= 2:
                    lat, lon = point[0], point[1]
                elif isinstance(point, dict):
                    lat = point.get("latitude", point.get("lat"))
                    lon = point.get("longitude", point.get("lng", point.get("lon")))
                else:
                    normalized = []
                    break
                if lat is None or lon is None:
                    normalized = []
                    break
                normalized.append({"latitude": str(lat), "longitude": str(lon)})
            if 3 <= len(normalized) <= 200:
                boundary = ET.SubElement(plot, "boundary")
                for point in normalized:
                    ET.SubElement(boundary, "point", point)
        except (TypeError, ValueError, AttributeError):
            pass


def build_documents(db):
    """Construit les documents métier et imbrique parcelles, historiques et affectations."""
    source = {name: rows(db, table) for name, (table, _key) in TABLES.items()}
    source.update({name: rows(db, name) for name in (
        "settings", "plots", "harvest_history", "alert_history", "tour_harvests",
        "assignments", "ai_messages")})
    docs = {collection: [] for collection in COLLECTIONS}
    by_user = {int(row["id"]): row for row in source["users"]}
    resources = {int(row["id"]): row for row in source["resources"]}

    for row in source["users"]:
        docs["users"].append((row["id"], ET.Element("user", attrs(row, ("password_hash", "salt")) | {
            "passwordHash": row["password_hash"], "salt": row["salt"]})))
    for row in source["sessions"]:
        docs["sessions"].append((row["token_hash"], ET.Element("session", attrs(row, ("token_hash",)) | {"tokenHash": row["token_hash"]})))
    for row in source["registration_requests"]:
        docs["registration_requests"].append((row["id"], ET.Element("registrationRequest", attrs(row))))

    for row in source["varieties"]:
        docs["varieties"].append((row["name"], ET.Element("variety", {
            "name": str(row["name"]), "optimalMaturity": str(row["optimal_maturity"])})))
    for row in source["orchards"]:
        owner = by_user.get(int(row["owner_id"]))
        data = {"id": str(row["id"]), "ownerId": str(row["owner_id"]), "ownerEmail": owner["email"] if owner else "unknown@example.invalid",
                "name": str(row["name"]), "latitude": str(row["latitude"]), "longitude": str(row["longitude"]),
                "areaHa": str(row["area_ha"]), "variety": str(row["variety"]), "treeCount": str(row["tree_count"]),
                "status": str(row["status"]), "publiclyVisible": str(bool(row["publicly_visible"])).lower()}
        if row.get("maturity_score") is not None:
            data["maturityScore"] = str(row["maturity_score"])
        for key in ("created_at", "updated_at"):
            if row.get(key):
                data[camel(key)] = str(row[key]).replace(" ", "T") + ("Z" if "Z" not in row[key] else "")
        orchard = ET.Element("orchard", data)
        add_plots(db, orchard, row["id"])
        docs["orchards"].append((row["id"], orchard))

    for collection, histories, parent_key, tag in (
        ("harvests", "harvest_history", "harvest_id", "history"),
        ("alerts", "alert_history", "alert_id", "history"),
    ):
        parent_table = "harvest_requests" if collection == "harvests" else "alerts"
        for row in source[collection]:
            root = ROOTS[collection]
            document = ET.Element(root, attrs(row))
            children = db.execute(f"SELECT * FROM {histories} WHERE {parent_key}=? ORDER BY id", (row["id"],)).fetchall()
            for child in children:
                ET.SubElement(document, tag, attrs(dict(child)))
            docs[collection].append((row["id"], document))

    for row in source["tours"]:
        tour = ET.Element("tour", attrs(row))
        links = db.execute("SELECT harvest_id FROM tour_harvests WHERE tour_id=? ORDER BY harvest_id", (row["id"],)).fetchall()
        for link in links:
            ET.SubElement(tour, "harvestRef", {"ref": str(link["harvest_id"])})
        assigned = db.execute("SELECT a.quantity,r.* FROM assignments a JOIN resources r ON r.id=a.resource_id WHERE a.tour_id=? ORDER BY r.code", (row["id"],)).fetchall()
        for resource in assigned:
            ET.SubElement(tour, "assignment", {"resourceRef": resource["code"], "quantity": str(resource["quantity"])})
        docs["tours"].append((row["id"], tour))

    for row in source["resources"]:
        kind = row["kind"]
        common = {"id": str(row["id"]), "code": str(row["code"]), "name": str(row["name"]),
                  "quantity": str(row["quantity"]), "state": str(row["state"]),
                  "active": str(bool(row["active"])).lower()}
        for column, attribute in (("availability_start", "availabilityStart"),
                                  ("availability_end", "availabilityEnd"), ("notes", "notes")):
            if row.get(column) is not None:
                common[attribute] = str(row[column])
        if kind == "worker" and row.get("specialty"):
            common["specialty"] = str(row["specialty"])
        if kind == "tractor" and row.get("plate"):
            common["plate"] = str(row["plate"])
        if kind == "bin":
            common["capacityKg"] = str(row["capacity_kg"])
        element = ET.Element(kind, common)
        docs["resources"].append((row["code"], element))

    simple = {
        "resource_blocks": "resourceBlock", "harvest_entries": "harvestEntry", "deliveries": "delivery",
        "mills": "millCapacity", "weather_measurements": "weatherMeasurement",
        "maturity_measurements": "maturityMeasurement", "notifications": "notification",
        "xml_exchanges": "xmlExchange", "audit": "auditEntry",
    }
    for collection, tag in simple.items():
        key = TABLES[collection][1]
        for row in source[collection]:
            element = ET.Element(tag, attrs(row, ("payload",)))
            if row.get("payload"):
                ET.SubElement(element, "payload").text = str(row["payload"])
            docs[collection].append((row[key], element))

    for row in source["ai_conversations"]:
        conversation = ET.Element("aiConversation", attrs(row))
        messages = db.execute("SELECT * FROM ai_messages WHERE conversation_id=? ORDER BY id", (row["id"],)).fetchall()
        for message in messages:
            ET.SubElement(conversation, "message", attrs(dict(message)))
        docs["ai_conversations"].append((row["id"], conversation))

    for row in source["ai_messages"]:
        message=ET.Element("aiMessage",{"conversationId":str(row["conversation_id"]),
            "role":row["role"],"createdAt":str(row["created_at"])})
        ET.SubElement(message,"content").text=row["content"]
        docs["ai_messages"].append((row["id"],message))

    settings_rows = source["settings"]
    settings_element = ET.Element("settings")
    for row in settings_rows:
        ET.SubElement(settings_element, "setting", attrs(row))
    if settings_rows:
        docs["settings"].append(("settings", settings_element))
    return docs, source


def migrate(source_path=None, db_name=None):
    source_path = Path(source_path or config.DB_PATH)
    if not source_path.exists():
        print(f"Base SQLite absente : {source_path}. Aucune donnée à migrer.")
        return {}
    target_name = db_name or config.BASEX_DB
    BaseXDB.initialize(target_name)
    connection = sqlite3.connect(f"file:{source_path.resolve().as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        docs, source = build_documents(connection)
    finally:
        connection.close()
    counts = {}
    with BaseXDB(db_name=target_name) as base:
        for collection, items in docs.items():
            migrated = 0
            for identifier, element in items:
                if collection == "varieties" and not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", str(identifier)):
                    import hashlib
                    filename = hashlib.sha256(str(identifier).encode("utf-8")).hexdigest()
                else:
                    filename = identifier
                base.put(collection, filename, element)
                migrated += 1
            if migrated:
                counts[collection] = migrated
        sequences = base.get("meta", "sequences")
        maxima = {collection: max([int(row[key]) for row in source[collection] if str(row[key]).isdigit()] or [0]) + 1
                  for collection, (_table, key) in TABLES.items() if collection in source}
        maxima["ai_messages"] = max([int(row["id"]) for row in source["ai_messages"] if str(row["id"]).isdigit()] or [0]) + 1
        maxima["plots"] = max([int(row["id"]) for row in source["plots"] if str(row["id"]).isdigit()] or [0]) + 1
        for item in sequences.findall("seq"):
            if item.get("name") in maxima:
                item.set("next", str(max(1, maxima[item.get("name")])))
        base.put("meta", "sequences", sequences)
        for collection, expected in counts.items():
            actual = int(base.query("declare variable $db external; declare variable $path external; count(db:get($db,$path)/*)",
                                    db=target_name, path=collection)[0])
            if actual < expected:
                raise RuntimeError(f"Vérification BaseX incomplète pour {collection}: {actual}/{expected}.")
            source_count = len(source.get(collection, []))
            print(f"{collection}: {source_count} enregistrement(s) SQLite, {actual} document(s) BaseX")
        for table in ("plots", "harvest_history", "alert_history", "tour_harvests", "assignments", "ai_messages"):
            print(f"  {table}: {len(source[table])} enregistrement(s) imbriqué(s)")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migration SQLite vers BaseX sans suppression de la source.")
    parser.add_argument("--source", help="Chemin de la base SQLite existante.")
    parser.add_argument("--database", help="Base BaseX cible isolée.")
    arguments = parser.parse_args()
    migrate(arguments.source, arguments.database)
