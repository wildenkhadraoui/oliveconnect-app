"""Stockage BaseX des utilisateurs, sessions, paramètres et traces de sécurité.

Cette première tranche remplace les opérations d'identité SQL par des documents
XML. Les fonctions restent isolées tant que toutes les routes n'ont pas migré.
"""
from datetime import datetime
import re
from xml.etree import ElementTree as ET

from .basex_db import BaseXDB


def _attrs(element):
    """Expose les attributs XML avec les noms Python utilisés par l'API."""
    result = {re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower(): value
              for key, value in element.attrib.items()}
    for key in ("id", "user_id", "owner_id", "orchard_id", "tour_id", "harvest_id", "bin_id",
                "resource_id", "lead_user_id", "manager_id", "reviewed_by", "actor_id", "received_by",
                "recorded_by", "failed_attempts", "tree_count", "quantity",
                "harvest_count", "plot_count", "retry_of", "entity_id"):
        if key in result:
            try: result[key] = int(result[key])
            except (TypeError, ValueError): pass
    for key in ("active", "publicly_visible"):
        if key in result:
            result[key] = result[key] == "true"
    for key in ("area_ha", "latitude", "longitude", "maturity_score", "optimal_maturity",
                "estimated_kg", "capacity_kg", "quantity_kg", "score", "rain_mm",
                "temperature_c", "weight_kg", "value"):
        if key in result:
            try: result[key] = float(result[key])
            except (TypeError, ValueError): pass
    return result


class BaseXIdentityStore:
    """Opérations atomiques sur les documents d'identité d'une base BaseX."""

    def __init__(self, database=None):
        self.database = database

    def _db(self):
        return self.database if self.database is not None else BaseXDB()

    def users(self):
        with self._db() as db:
            return sorted((_attrs(node) for node in db.find("users")),
                          key=lambda row: row.get("name", "").casefold())

    def user_by_id(self, user_id):
        with self._db() as db:
            node = db.get("users", user_id)
            return _attrs(node) if node is not None else None

    def user_by_email(self, email):
        normalized = (email or "").strip().lower()
        return next((user for user in self.users()
                     if user.get("email", "").lower() == normalized), None)

    def create_user(self, *, name, email, password_hash, salt, role, active=True):
        user = ET.Element("user", {
            "name": name, "email": email.strip().lower(), "passwordHash": password_hash,
            "salt": salt, "role": role, "active": "true" if active else "false",
            "failedAttempts": "0", "createdAt": datetime.now().astimezone().isoformat(),
        })
        with self._db() as db:
            identifier = db.put_next_id("users", user)
            return _attrs(db.get("users", identifier))

    def save_user(self, user):
        """Remplace un compte par son identifiant, après validation XSD."""
        fields = {
            "name": "name", "email": "email", "password_hash": "passwordHash",
            "salt": "salt", "role": "role", "active": "active",
            "failed_attempts": "failedAttempts", "locked_until": "lockedUntil",
            "created_at": "createdAt",
        }
        attrs = {xml_name: str(user[key]).lower() if key == "active" else str(user[key])
                 for key, xml_name in fields.items() if user.get(key) is not None}
        if "active" in attrs:
            attrs["active"] = "true" if bool(user["active"]) else "false"
        node = ET.Element("user", {"id": str(int(user["id"])), **attrs})
        with self._db() as db:
            db.put("users", int(user["id"]), node)

    def create_session(self, token_hash, user_id, csrf_token, expires_at):
        node = ET.Element("session", {
            "tokenHash": token_hash, "userId": str(int(user_id)),
            "csrfToken": csrf_token, "expiresAt": _iso(expires_at),
        })
        with self._db() as db:
            db.put("sessions", token_hash, node)

    def session_with_user(self, token_hash):
        with self._db() as db:
            session = db.get("sessions", token_hash)
            if session is None:
                return None
            details = _attrs(session)
            user_node = db.get("users", details["user_id"])
            if user_node is None:
                return None
            user = _attrs(user_node)
            return {key: user[key] for key in ("id", "name", "email", "role", "active")} | {
                "csrf_token": details["csrf_token"], "expires_at": details["expires_at"]}

    def delete_session(self, token_hash):
        with self._db() as db:
            if db.get("sessions", token_hash) is not None:
                db.delete("sessions", token_hash)

    def delete_sessions_for_user(self, user_id):
        with self._db() as db:
            for session in db.find("sessions", userId=int(user_id)):
                db.delete("sessions", session.get("tokenHash"))

    def notify_user(self, user_id, title, body, link=""):
        node = ET.Element("notification", {
            "userId": str(int(user_id)), "title": title[:160], "body": body[:800],
            "link": link, "createdAt": datetime.now().astimezone().isoformat(),
        })
        with self._db() as db:
            return db.put_next_id("notifications", node)

    def notify_role(self, role, title, body, link=""):
        return [self.notify_user(user["id"], title, body, link)
                for user in self.users() if user["active"] and user["role"] == role]

    def log_xml_exchange(self, *, direction, kind, filename, status, message,
                         actor_id=None, payload=None, retry_of=None):
        attrs = {"direction": direction, "kind": kind, "filename": filename or "",
                 "status": status, "message": (message or "")[:1000],
                 "createdAt": datetime.now().astimezone().isoformat()}
        if actor_id is not None: attrs["actorId"] = str(int(actor_id))
        if retry_of is not None: attrs["retryOf"] = str(int(retry_of))
        node = ET.Element("xmlExchange", attrs)
        if payload is not None:
            ET.SubElement(node, "payload").text = str(payload)
        with self._db() as db:
            return db.put_next_id("xml_exchanges", node)

    def xml_exchange(self, exchange_id):
        with self._db() as db:
            node=db.get("xml_exchanges",int(exchange_id))
            if node is None: return None
            item=_attrs(node)
            payload=node.findtext("payload")
            item["payload"]=payload
            return item

    def xml_exchanges(self, limit=200):
        with self._db() as db:
            items=[]
            for node in db.find("xml_exchanges"):
                item=_attrs(node)
                item["can_retry"]=item.get("direction")=="import" and item.get("status")!="success" and bool(node.findtext("payload"))
                items.append(item)
        items.sort(key=lambda item:(item.get("created_at", ""),item.get("id",0)),reverse=True)
        return items[:max(1,min(int(limit),500))]

    def notifications_for_user(self, user_id, limit=100, retention_days=365):
        with self._db() as db:
            nodes = db.find("notifications", userId=int(user_id))
            cutoff = datetime.now().astimezone().timestamp() - max(1, int(retention_days)) * 86400
            items = []
            for node in nodes:
                try:
                    created = datetime.fromisoformat(node.get("createdAt", "")).timestamp()
                    if created < cutoff:
                        db.delete("notifications", node.get("id"))
                        continue
                except (TypeError, ValueError, OverflowError):
                    pass
                items.append(_attrs(node))
        items.sort(key=lambda item: (item.get("created_at", ""), item.get("id", 0)), reverse=True)
        return items[:max(1, int(limit))]

    def mark_notification_read(self, notification_id, user_id):
        with self._db() as db:
            node = db.get("notifications", int(notification_id))
            if node is None or node.get("userId") != str(int(user_id)):
                return False
            node.set("readAt", datetime.now().astimezone().isoformat())
            db.put("notifications", int(notification_id), node)
            return True

    def registration_requests(self):
        with self._db() as db:
            requests = [_attrs(node) for node in db.find("registration_requests")]
        return sorted(requests, key=lambda item: item.get("created_at", ""), reverse=True)

    def registration_request(self, request_id):
        with self._db() as db:
            node = db.get("registration_requests", int(request_id))
            return _attrs(node) if node is not None else None

    def create_registration_request(self, *, name, email, phone, orchard_summary, role):
        node = ET.Element("registrationRequest", {
            "name": name, "email": email.strip().lower(), "phone": phone,
            "orchardSummary": orchard_summary, "role": role, "status": "pending",
            "createdAt": datetime.now().astimezone().isoformat(),
        })
        with self._db() as db:
            request_id = db.put_next_id("registration_requests", node)
            node.set("id", str(request_id))
            return _attrs(node)

    def save_registration_request(self, request):
        mapping = {
            "name": "name", "email": "email", "phone": "phone",
            "orchard_summary": "orchardSummary", "role": "role", "status": "status",
            "reviewed_by": "reviewedBy", "created_at": "createdAt",
            "reviewed_at": "reviewedAt", "note": "note",
        }
        attrs = {xml_name: str(request[key]) for key, xml_name in mapping.items()
                 if request.get(key) is not None}
        node = ET.Element("registrationRequest", {"id": str(int(request["id"])), **attrs})
        with self._db() as db:
            db.put("registration_requests", request["id"], node)

    def setting(self, key, default=None):
        with self._db() as db:
            root = db.get("settings", "settings")
            if root is None:
                return default
            item = next((entry for entry in root.findall("setting")
                         if entry.get("key") == key), None)
            return item.get("value", default) if item is not None else default

    def settings(self):
        with self._db() as db:
            root = db.get("settings", "settings")
            if root is None:
                return {}
            return {item.get("key"): item.get("value", "") for item in root.findall("setting")}

    def update_settings(self, values, updated_by):
        """Enregistre les paramètres validés dans le document unique XSD."""
        with self._db() as db:
            root = db.get("settings", "settings")
            if root is None:
                root = ET.Element("settings")
            by_key = {item.get("key"): item for item in root.findall("setting")}
            timestamp = datetime.now().astimezone().isoformat()
            for key, value in values.items():
                item = by_key.get(key)
                if item is None:
                    item = ET.SubElement(root, "setting", {"key": key})
                item.set("value", str(value))
                item.set("updatedBy", str(int(updated_by)))
                item.set("updatedAt", timestamp)
            db.put("settings", "settings", root)
            return {item.get("key"): item.get("value", "") for item in root.findall("setting")}

    def log_audit(self, actor_id, action, entity, entity_id=None, detail=""):
        node = ET.Element("auditEntry", {
            "actorId": "" if actor_id is None else str(int(actor_id)),
            "action": action, "entity": entity,
            "entityId": "" if entity_id is None else str(int(entity_id)),
            "detail": detail[:500], "createdAt": datetime.now().astimezone().isoformat(),
        })
        # Les champs optionnels vides restent omis afin de respecter les XSD stricts.
        for key in ("actorId", "entityId"):
            if not node.get(key):
                del node.attrib[key]
        with self._db() as db:
            return db.put_next_id("audit", node)


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else str(value)
