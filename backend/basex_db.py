"""Accès aux collections XML BaseX sans concaténer les valeurs utilisateur."""
from __future__ import annotations

import hashlib
import re
import socket
from pathlib import Path
from xml.etree import ElementTree as ET

import xmlschema
from BaseXClient.BaseXClient import Session, SocketWrapper

from . import config
from .xml_names import to_french, to_internal


class BaseX13Session(Session):
    """Adapte le client Python 8.4.4 à l'authentification BaseX 13 (SHA-256 salé).

    Les méthodes de requête et de liaison restent celles de BaseXClient ; seule
    l'ancienne poignée de main MD5 du client est remplacée.
    """

    def __init__(self, host, port, user, password):
        self._Session__info = None
        self._Session__swrapper = SocketWrapper(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        self._Session__swrapper.settimeout(10)
        self._Session__swrapper.connect((host, port))
        try:
            greeting = self.recv_c_str()
            if ":" not in greeting:
                raise ConnectionError("Réponse d'authentification BaseX incorrecte.")
            _realm, nonce = greeting.split(":", 1)
            self.send(user)
            self.send("")  # Demande le sel et l'algorithme du compte.
            details = self.recv_c_str().split(":", 1)
            if len(details) != 2 or details[0] != "salted-sha256":
                raise ConnectionError("BaseX n'a pas proposé l'authentification salted-sha256 attendue.")
            salt = details[1]
            inner = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
            response = hashlib.sha256((inner + nonce).encode("utf-8")).hexdigest()
            self.send(response)
            if not self.server_response_success():
                raise PermissionError("Accès BaseX refusé : vérifie BASEX_USER et BASEX_PASSWORD dans .env.")
        except Exception:
            self._Session__swrapper.close()
            raise

    def close(self):
        """Ferme toujours le socket, même si la commande de sortie échoue."""
        try:
            super().close()
        finally:
            self._Session__swrapper.close()


_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
_STORAGE_XSD_CACHE = {}


def _storage_schema(schema_name):
    schema = _STORAGE_XSD_CACHE.get(schema_name)
    if schema is None:
        schema_file = config.SCHEMA_DIR / "storage" / schema_name
        schema = xmlschema.XMLSchema(str(schema_file), base_url=str(config.ROOT),
                                     allow="local", defuse="always")
        _STORAGE_XSD_CACHE[schema_name] = schema
    return schema


class BaseXDB:
    """Connexion BaseX compatible avec `with`, et opérations XML courantes."""

    def __init__(self, host=None, port=None, user=None, password=None, db_name=None):
        self.host = host or config.BASEX_HOST
        self.port = int(port or config.BASEX_PORT)
        self.user = user or config.BASEX_USER
        self.password = config.BASEX_PASSWORD if password is None else password
        self.db_name = db_name or config.BASEX_DB
        if not _IDENTIFIER.fullmatch(self.db_name):
            raise ValueError("Nom de base BaseX invalide.")
        self.session = None

    def __enter__(self):
        try:
            self.session = BaseX13Session(self.host, self.port, self.user, self.password)
        except (OSError, TimeoutError) as exc:
            raise ConnectionError("BaseX n'est pas démarré : lance basexserver.") from exc
        return self

    def __exit__(self, exc_type, exc, traceback):
        if self.session is not None:
            self.session.close()
            self.session = None

    def _active(self):
        if self.session is None:
            raise RuntimeError("Ouvre BaseXDB avec `with` avant de lancer une requête.")
        return self.session

    def _query(self, source, variables=None):
        query = self._active().query(source)
        try:
            for name, value in (variables or {}).items():
                query.bind(name, str(value))
            return query
        except Exception:
            query.close()
            raise

    def query(self, xquery: str, **variables) -> list[str]:
        """Exécute une lecture; toutes les valeurs passent par bind()."""
        query = self._query(xquery, variables)
        try:
            return [value for _kind, value in query.iter()]
        finally:
            query.close()

    def update(self, xquery: str, **variables) -> None:
        """Exécute une requête XQuery Update dans la transaction BaseX."""
        query = self._query(xquery, variables)
        try:
            query.execute()
        finally:
            query.close()

    def get(self, collection: str, identifier) -> ET.Element | None:
        path = self._path(collection, identifier)
        result = self.query(
            "declare variable $db external; declare variable $path external; "
            "db:get($db, $path)", db=self.db_name, path=path)
        return to_internal(ET.fromstring(result[0]), preserve_meta=collection == "meta") if result else None

    def find(self, collection: str, **filters) -> list[ET.Element]:
        """Lit une collection et applique des filtres d'attributs liés."""
        self._collection(collection)
        clauses = []
        variables = {"db": self.db_name, "path": collection}
        filter_element = ET.Element("filters", {name: str(value) for name, value in filters.items()})
        wire_filters = to_french(filter_element).attrib
        for index, (name, value) in enumerate(wire_filters.items()):
            if not _IDENTIFIER.fullmatch(name):
                raise ValueError("Nom de filtre invalide.")
            variable = f"filter{index}"
            clauses.append(f"string($doc/@{name}) = ${variable}")
            variables[variable] = value
        where = " where " + " and ".join(clauses) if clauses else ""
        source = ("declare variable $db external; declare variable $path external; "
                  + " ".join(f"declare variable ${key} external;" for key in variables if key not in {"db", "path"})
                  + f" for $doc in db:get($db, $path)/*{where} return $doc")
        return [to_internal(ET.fromstring(value), preserve_meta=collection == "meta")
                for value in self.query(source, **variables)]

    def put(self, collection: str, identifier, element: ET.Element) -> None:
        """Valide le document avant db:put; document et chemin sont liés."""
        path = self._path(collection, identifier)
        schema_name = STORAGE_SCHEMAS.get(collection)
        wire_element = to_french(element, preserve_meta=collection == "meta")
        if schema_name:
            schema = _storage_schema(schema_name)
            expected = STORAGE_ROOTS.get(collection)
            expected_wire = {to_french(ET.Element(tag)).tag for tag in expected} if expected else None
            if expected_wire and wire_element.tag not in expected_wire:
                raise ValueError(f"Erreur de structure (XSD stockage) : racine attendue {expected_wire}, reçue {wire_element.tag}.")
            if not schema.is_valid(wire_element):
                errors = list(schema.iter_errors(wire_element))[:3]
                raise ValueError("Erreur de structure (XSD stockage) : " + "; ".join(e.reason or str(e) for e in errors))
        xml = ET.tostring(wire_element, encoding="unicode")
        self.update(
            "declare variable $db external; declare variable $path external; "
            "declare variable $xml external; db:put($db, parse-xml($xml), $path)",
            db=self.db_name, path=path, xml=xml)

    def put_next_id(self, collection: str, element: ET.Element, id_attribute="id") -> int:
        """Alloue un identifiant et écrit le document dans la même transaction XQuery Update."""
        self._collection(collection)
        if not _IDENTIFIER.fullmatch(id_attribute):
            raise ValueError("Nom de l'attribut identifiant invalide.")
        # Le XSD contrôle d'abord la structure. La valeur temporaire est remplacée
        # par le compteur protégé par BaseX au moment de l'écriture atomique.
        candidate = ET.fromstring(ET.tostring(element, encoding="utf-8"))
        candidate.set(id_attribute, "1")
        expected = STORAGE_ROOTS.get(collection)
        if expected and candidate.tag not in expected:
            raise ValueError(f"Erreur de structure (XSD stockage) : racine attendue {expected}, reçue {candidate.tag}.")
        wire_candidate = to_french(candidate, preserve_meta=collection == "meta")
        schema_name = STORAGE_SCHEMAS.get(collection)
        if schema_name:
            schema = _storage_schema(schema_name)
            if not schema.is_valid(wire_candidate):
                errors = list(schema.iter_errors(wire_candidate))[:3]
                raise ValueError("Erreur de structure (XSD stockage) : " + "; ".join(e.reason or str(e) for e in errors))
        xml = ET.tostring(wire_candidate, encoding="unicode")
        result = self.query(
            'declare namespace update="http://basex.org/modules/update"; '
            "declare variable $db external; declare variable $collection external; declare variable $xml external; "
            "let $sequence := db:get($db, 'meta/sequences.xml')/sequences/seq[@name=$collection] "
            "let $max-id := max(for $node in db:get($db, $collection)/* "
            f"where $node/@{id_attribute} castable as xs:integer "
            f"return xs:integer($node/@{id_attribute})) "
            "let $id := max((xs:integer($sequence/@next), "
            "if(exists($max-id)) then $max-id + 1 else 1)) "
            f"let $stored := copy $copy := parse-xml($xml)/* modify replace value of node $copy/@{id_attribute} with $id return $copy "
            "return (replace value of node $sequence/@next with $id + 1, "
            "db:put($db, $stored, concat($collection, '/', $id, '.xml')), update:output($id))",
            db=self.db_name, collection=collection, xml=xml)
        return int(result[-1])

    def delete(self, collection: str, identifier) -> None:
        path = self._path(collection, identifier)
        self.update("declare variable $db external; declare variable $path external; db:delete($db, $path)",
                    db=self.db_name, path=path)

    def next_id(self, collection: str) -> int:
        """Incrémente une séquence XML dans une requête XQuery atomique."""
        self._collection(collection)
        values = self.query(
            'declare namespace update="http://basex.org/modules/update"; '
            "declare variable $db external; declare variable $name external; "
            "let $seq := db:get($db, 'meta/sequences.xml')/sequences/seq[@name = $name] "
            "let $max-id := max(for $node in db:get($db, $name)/* "
            "where $node/@id castable as xs:integer return xs:integer($node/@id)) "
            "let $id := max((xs:integer($seq/@next), if(exists($max-id)) then $max-id + 1 else 1)) "
            "return (replace value of node $seq/@next with $id + 1, update:output($id))",
            db=self.db_name, name=collection)
        return int(values[-1])

    @staticmethod
    def _collection(collection):
        if not _IDENTIFIER.fullmatch(collection):
            raise ValueError("Nom de collection invalide.")

    @classmethod
    def _path(cls, collection, identifier):
        cls._collection(collection)
        value = str(identifier)
        if not _RESOURCE_ID.fullmatch(value):
            raise ValueError("Identifiant de document invalide.")
        return f"{collection}/{value}.xml"

    @classmethod
    def initialize(cls, db_name=None):
        """Crée uniquement la base propre à OliveConnect et ses séquences initiales."""
        config.BASEX_PATH.mkdir(parents=True, exist_ok=True)
        database_name = db_name or config.BASEX_DB
        with cls(db_name=database_name) as db:
            exists = db.query("declare variable $db external; db:exists($db)", db=database_name)
            if not exists or exists[0] != "true":
                db._active().execute(f"CREATE DB {database_name}")
            sequences = db.get("meta", "sequences")
            if sequences is None:
                sequences = ET.Element("sequences")
                for name in COLLECTIONS:
                    ET.SubElement(sequences, "seq", {"name": name, "next": "1"})
                db.put("meta", "sequences", sequences)
            else:
                existing = {item.get("name") for item in sequences.findall("seq")}
                for name in COLLECTIONS:
                    if name not in existing:
                        db.update(
                            "declare variable $db external; declare variable $name external; "
                            "insert node <seq name='{$name}' next='1'/> "
                            "into db:get($db, 'meta/sequences.xml')/sequences",
                            db=database_name, name=name)
            if sequences.get("xmlNamesVersion") != "fr-v3":
                # Convertir les documents déjà présents depuis les noms historiques
                # anglais vers le vocabulaire XML français, sans modifier leurs IDs.
                paths = db.query("declare variable $db external; db:list($db)", db=database_name)
                for path in paths:
                    collection, _, filename = path.partition("/")
                    if collection not in STORAGE_SCHEMAS or collection == "meta" or not filename:
                        continue
                    identifier = filename[:-4] if filename.endswith(".xml") else filename
                    document = db.get(collection, identifier)
                    if document is not None:
                        db.put(collection, identifier, document)
                sequences.set("xmlNamesVersion", "fr-v3")
                db.put("meta", "sequences", sequences)
            db.update(
                'declare variable $db external; '
                "for $seq in db:get($db, 'meta/sequences.xml')/sequences/seq "
                "let $name := string($seq/@name) "
                "let $max-id := max(for $node in db:get($db, $name)/* "
                "where $node/@id castable as xs:integer return xs:integer($node/@id)) "
                "let $minimum := max((1, if(exists($max-id)) then $max-id + 1 else 1)) "
                "where xs:integer($seq/@next) lt $minimum "
                "return replace value of node $seq/@next with $minimum",
                db=database_name,
            )
            if db.get("settings", "settings") is None:
                settings = ET.Element("settings")
                defaults = {
                    "maturity_threshold": "0.72", "max_login_attempts": "5",
                    "login_lock_minutes": "10", "notification_retention_days": "365",
                    "import_frequency_minutes": "60",
                    "alert_types": '["maturité optimale","pluie","ravageurs","autre"]',
                }
                for key, value in defaults.items():
                    ET.SubElement(settings, "setting", {"key": key, "value": value})
                db.put("settings", "settings", settings)
            if db.get("varieties", "Chemlali") is None:
                variety = ET.Element("variety", {"name": "Chemlali", "optimalMaturity": "0.84"})
                db.put("varieties", "Chemlali", variety)


COLLECTIONS = (
    "users", "sessions", "registration_requests", "orchards", "plots", "varieties", "harvests",
    "alerts", "tours", "resources", "resource_blocks", "harvest_entries", "deliveries",
    "mills", "weather_measurements", "maturity_measurements", "notifications",
    "xml_exchanges", "settings", "audit", "ai_conversations", "ai_messages",
)
STORAGE_SCHEMAS = {
    "meta": "sequences.xsd", "users": "utilisateurs.xsd", "sessions": "sessions.xsd",
    "settings": "parametres.xsd", "orchards": "vergers.xsd", "varieties": "varietes.xsd",
    "registration_requests": "enregistrements.xsd", "harvests": "enregistrements.xsd",
    "harvest_history": "enregistrements.xsd", "alerts": "enregistrements.xsd", "alert_history": "enregistrements.xsd",
    "tours": "enregistrements.xsd", "resources": "ressources.xsd", "resource_blocks": "enregistrements.xsd",
    "harvest_entries": "enregistrements.xsd", "deliveries": "enregistrements.xsd", "mills": "enregistrements.xsd",
    "weather_measurements": "enregistrements.xsd", "maturity_measurements": "enregistrements.xsd",
    "notifications": "enregistrements.xsd", "xml_exchanges": "enregistrements.xsd", "audit": "enregistrements.xsd",
    "ai_conversations": "enregistrements.xsd", "ai_messages": "enregistrements.xsd",
}
STORAGE_ROOTS = {
    "meta": {"sequences"}, "users": {"user"}, "sessions": {"session"},
    "settings": {"settings"}, "orchards": {"orchard"}, "varieties": {"variety"},
    "registration_requests": {"registrationRequest"}, "harvests": {"harvest"},
    "harvest_history": {"harvestHistory"}, "alerts": {"orchardAlert"},
    "alert_history": {"alertHistory"}, "tours": {"tour"},
    "resources": {"worker", "tractor", "bin", "equipment"}, "resource_blocks": {"resourceBlock"},
    "harvest_entries": {"harvestEntry"}, "deliveries": {"delivery"}, "mills": {"millCapacity"},
    "weather_measurements": {"weatherMeasurement"}, "maturity_measurements": {"maturityMeasurement"},
    "notifications": {"notification"}, "xml_exchanges": {"xmlExchange"}, "audit": {"auditEntry"},
    "ai_conversations": {"aiConversation"}, "ai_messages": {"aiMessage"},
}


def connect():
    """Point d'entrée gardant la forme `with database.connect()` du backend actuel."""
    return BaseXDB()
