import json, math, os, re, secrets, ssl, sys, urllib.request, urllib.error, uuid, sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from . import config, database, security, xml_service, simulators, models
from .basex_identity import BaseXIdentityStore
from .basex_domain import BaseXDomainStore
from .basex_db import BaseXDB


def _gemini_ssl_context():
    context = ssl.create_default_context()
    if context.cert_store_stats().get("x509_ca", 0):
        return context
    # MSYS2 Python can have an empty OpenSSL store even when its CA bundle is installed.
    bundle = Path(sys.base_prefix).parent / "usr" / "ssl" / "cert.pem"
    if os.name == "nt" and bundle.is_file():
        return ssl.create_default_context(cafile=str(bundle))
    return context


class APIError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message); self.status=status
        self.payload={"error":message}
        if details is not None: self.payload["details"]=details

class XMLResponse(str):
    """Réponse texte envoyée avec le type MIME XML."""

def txt(b,k,required=True,limit=3000):
    v=str(b.get(k,"")).strip()
    if required and not v: raise APIError(400,f"Champ obligatoire : {k}.")
    if len(v)>limit: raise APIError(400,f"Champ trop long : {k}.")
    return v

def num(b,k,lo=None,hi=None,default=None):
    v=b.get(k,default)
    if v in (None,""): raise APIError(400,f"Valeur obligatoire : {k}.")
    try: v=float(v)
    except (TypeError,ValueError): raise APIError(400,f"Valeur invalide : {k}.")
    if lo is not None and v<lo or hi is not None and v>hi: raise APIError(400,f"Valeur hors limites : {k}.")
    return v

def dte(v,k="date",future=False):
    try: d=date.fromisoformat(str(v))
    except (TypeError,ValueError): raise APIError(400,f"Date invalide : {k}.")
    if future and d<date.today(): raise APIError(400,"La date ne peut pas être passée.")
    return d.isoformat()

def rows(rs): return [dict(r) for r in rs]
def notify(db,uid,title,body,link=""):
    if uid: db.execute("INSERT INTO notifications(user_id,title,body,link) VALUES(?,?,?,?)",(uid,title[:160],body[:800],link))
def notify_role(db,role,title,body,link=""):
    for r in db.execute("SELECT id FROM users WHERE active=1 AND role=?",(role,)): notify(db,r["id"],title,body,link)
def audit(db,u,action,entity,eid=None,detail=""):
    db.execute("INSERT INTO audit_log(actor_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
               (u["id"] if u else None,action,entity,eid,detail[:500]))
def harvest_history(db,hid,user,status,note=""):
    db.execute("INSERT INTO harvest_history(harvest_id,actor_id,status,note) VALUES(?,?,?,?)",
               (hid,user["id"] if user else None,status,note[:800]))
def alert_history(db,aid,user,status,note=""):
    db.execute("INSERT INTO alert_history(alert_id,actor_id,status,note) VALUES(?,?,?,?)",
               (aid,user["id"] if user else None,status,note[:800]))
def record_generated_xml(db,user,kind,filename,root):
    try:
        xml=xml_service.serialiser(models.XMLObject.from_xml(root),kind)
    except ValueError as exc:
        raise APIError(500,"Le document XML généré n'est pas conforme au XSD : "+str(exc))
    if config.STORAGE_BACKEND == "basex":
        BaseXIdentityStore().log_xml_exchange(direction="validation",kind=kind,filename=filename,
            status="success",message="Document métier conforme au XSD.",
            actor_id=user["id"] if user else None)
        return xml
    db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('validation',?,?, 'success','Document métier conforme au XSD.',?)",
               (kind,filename,user["id"] if user else None))
    return xml
def log_xml_import_failure(kind,filename,message,user,payload,retry_of=None):
    if config.STORAGE_BACKEND == "basex":
        BaseXIdentityStore().log_xml_exchange(direction="import",kind=kind,filename=filename,
            status="rejected",message=message[:1000],actor_id=user["id"],payload=payload,retry_of=retry_of)
        return
    with database.connect() as db:
        db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,payload,retry_of) VALUES('import',?,?,'rejected',?,?,?,?)",
                   (kind,filename,message[:1000],user["id"],payload,retry_of))
@contextmanager
def xml_import_transaction(kind,filename,user,payload,retry_of=None):
    try:
        with database.connect() as db:
            yield db
    except APIError as exc:
        log_xml_import_failure(kind,filename,str(exc),user,payload,retry_of)
        raise
    except (ValueError,sqlite3.IntegrityError) as exc:
        message="Import XML rejeté : "+str(exc)
        log_xml_import_failure(kind,filename,message,user,payload,retry_of)
        raise APIError(400,message) from exc

def import_xml_basex(kind, root):
    """Importe les documents d'échange directement dans les collections BaseX."""
    identity = BaseXIdentityStore()
    users = {item["email"].lower(): item for item in identity.users()}
    count = 0
    with BaseXDB() as db:
        def advance_sequence(collection, identifier):
            db.update(
                'declare namespace update="http://basex.org/modules/update"; '
                'declare variable $db external; declare variable $name external; '
                'declare variable $identifier external; '
                "let $seq := db:get($db, 'meta/sequences.xml')/sequences/seq[@name=$name] "
                "return if (xs:integer($seq/@next) le xs:integer($identifier)) "
                "then replace value of node $seq/@next with xs:integer($identifier) + 1 else ()",
                db=db.db_name, name=collection, identifier=identifier)

        if kind == "references":
            for item in root.findall("./varieties/variety"):
                name = item.get("name", "").strip()
                safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:100] or "variety"
                existing = next((node for node in db.find("varieties")
                                 if node.get("name", "").casefold() == name.casefold()), None)
                identifier = existing.get("id") if existing is not None else safe
                node = ET.Element("variety", {"name": name,
                    "optimalMaturity": item.get("optimalMaturity", "0.72")})
                db.put("varieties", identifier, node)
                count += 1
            for source in root.findall("./orchards/orchard"):
                owner = users.get((source.get("ownerEmail") or "").lower())
                if not owner:
                    raise APIError(400, "E-mail propriétaire XML inconnu.")
                existing = next((node for node in db.find("orchards", ownerId=owner["id"])
                                 if node.get("name", "").casefold() == source.get("name", "").casefold()), None)
                orchard_id = int(existing.get("id")) if existing is not None else None
                values = {"ownerId": str(owner["id"]), "ownerEmail": owner["email"],
                    "name": source.get("name", ""), "latitude": source.get("latitude", "0"),
                    "longitude": source.get("longitude", "0"), "areaHa": source.get("areaHa", "0"),
                    "variety": source.get("variety", ""), "treeCount": source.get("treeCount", "0"),
                    "publiclyVisible": source.get("publiclyVisible", "false"),
                    "status": source.get("status", "available"),
                    "createdAt": existing.get("createdAt") if existing is not None else datetime.now().astimezone().isoformat(),
                    "updatedAt": datetime.now().astimezone().isoformat()}
                if existing is not None and existing.get("maturityScore") is not None:
                    values["maturityScore"] = existing.get("maturityScore")
                orchard = ET.Element("orchard", values)
                plots = source.findall("./plots/plot") or [None]
                total_area = sum(float(plot.get("areaHa")) if plot is not None else float(values["areaHa"])
                                 for plot in plots)
                if total_area > float(values["areaHa"]) + .0001:
                    raise APIError(400, "La surface des parcelles dépasse celle du verger.")
                plot_container = ET.SubElement(orchard, "plots")
                old_plots = {node.get("number"): node for node in existing.findall("./plots/plot")} if existing is not None else {}
                for index, source_plot in enumerate(plots, 1):
                    code = (source_plot.get("number") if source_plot is not None else "P1") or f"P{index}"
                    old = old_plots.get(code)
                    plot_id = old.get("id") if old is not None else str(db.next_id("plots"))
                    plot = ET.SubElement(plot_container, "plot", {"id": plot_id, "number": code,
                        "areaHa": source_plot.get("areaHa") if source_plot is not None else values["areaHa"],
                        "variety": source_plot.get("variety") if source_plot is not None else values["variety"],
                        "treeCount": source_plot.get("treeCount", "0") if source_plot is not None else values["treeCount"]})
                    if source_plot is not None:
                        points = source_plot.findall("./boundary/point")
                        if points:
                            boundary = ET.SubElement(plot, "boundary")
                            for point in points:
                                ET.SubElement(boundary, "point", dict(point.attrib))
                    elif old is not None and old.find("boundary") is not None:
                        plot.append(ET.fromstring(ET.tostring(old.find("boundary"), encoding="utf-8")))
                if orchard_id is None:
                    orchard_id = db.put_next_id("orchards", orchard)
                else:
                    orchard.set("id", str(orchard_id))
                    db.put("orchards", orchard_id, orchard)
                count += 1
            for source in root.findall("./resources/*"):
                code = source.get("code", "")
                old = db.get("resources", code)
                attrs = dict(source.attrib)
                attrs["id"] = old.get("id") if old is not None else str(db.next_id("resources"))
                node = ET.Element(source.tag, attrs)
                db.put("resources", code, node)
                count += 1
            for source in root.findall("./mills/mill"):
                if source.get("periodEnd", "") < source.get("periodStart", ""):
                    raise APIError(400, "Période de capacité du pressoir invalide.")
                node = ET.Element("millCapacity", {"millName": source.get("name", ""),
                    "capacityKg": source.get("capacityKg", "0"), "periodStart": source.get("periodStart", ""),
                    "periodEnd": source.get("periodEnd", ""), "source": "xml"})
                identifier = db.put_next_id("mills", node)
                count += 1
        elif kind in ("weather", "maturity"):
            collection = "weather_measurements" if kind == "weather" else "maturity_measurements"
            for source in root.findall("./measurement"):
                if source.get("orchardRef"):
                    orchard = db.get("orchards", int(source.get("orchardRef")))
                else:
                    orchard = next((node for node in db.find("orchards")
                                    if node.get("name", "").casefold() == (source.get("orchard") or "").casefold()), None)
                if orchard is None:
                    raise APIError(400, "Verger XML inconnu; utilisez orchardRef ou son nom exact.")
                attrs = {"orchardId": orchard.get("id"), "observedAt": source.get("observedAt", ""),
                         "source": source.get("source", "xml")}
                if kind == "maturity":
                    attrs["score"] = source.get("score", "0")
                    orchard.set("maturityScore", attrs["score"])
                    orchard.set("updatedAt", datetime.now().astimezone().isoformat())
                    db.put("orchards", orchard.get("id"), orchard)
                else:
                    attrs.update(rainMm=source.get("rainMm", "0"), temperatureC=source.get("temperatureC", "0"))
                db.put_next_id(collection, ET.Element("maturityMeasurement" if kind == "maturity" else "weatherMeasurement", attrs))
                count += 1
        elif kind == "capacity":
            for source in root.findall("./capacity"):
                if source.get("periodEnd", "") < source.get("periodStart", ""):
                    raise APIError(400, "Période de capacité invalide.")
                node = ET.Element("millCapacity", {"millName": source.get("mill", ""),
                    "capacityKg": source.get("capacityKg", "0"), "periodStart": source.get("periodStart", ""),
                    "periodEnd": source.get("periodEnd", ""), "source": "xml"})
                db.put_next_id("mills", node)
                count += 1
        elif kind in ("harvest", "alert"):
            orchard_id = int(root.get("orchardRef"))
            parent = db.get("orchards", orchard_id)
            if parent is None:
                raise APIError(400, f"Verger XML inconnu : orchardRef={orchard_id}.")
            identifier = int(root.get("id"))
            collection = "harvests" if kind == "harvest" else "alerts"
            old = db.get(collection, identifier)
            if old is not None and old.get("orchardId") != str(orchard_id):
                raise APIError(400, "L'enregistrement XML existe déjà pour un autre verger.")
            if kind == "harvest":
                attrs = {"id": str(identifier), "orchardId": str(orchard_id), "ownerId": parent.get("ownerId"),
                    "harvestType": root.get("type", "planned"), "desiredDate": root.get("desiredDate", ""),
                    "estimatedKg": root.get("estimatedKg", "0"), "status": root.get("status", "pending_review"),
                    "decisionNote": old.get("decisionNote", "") if old is not None else "",
                    "createdAt": old.get("createdAt", root.get("createdAt", "")) if old is not None else root.get("createdAt", ""),
                    "updatedAt": datetime.now().astimezone().isoformat()}
                node = ET.Element("harvest", attrs)
                if old is not None:
                    for child in old:
                        node.append(ET.fromstring(ET.tostring(child, encoding="utf-8")))
            else:
                attrs = {"id": str(identifier), "orchardId": str(orchard_id), "ownerId": parent.get("ownerId"),
                    "type": root.get("type", "autre"), "status": root.get("status", "new"),
                    "description": root.get("description", ""), "latitude": root.get("latitude", parent.get("latitude", "0")),
                    "longitude": root.get("longitude", parent.get("longitude", "0")),
                    "action": old.get("action", "") if old is not None else "",
                    "createdAt": old.get("createdAt", root.get("createdAt", "")) if old is not None else root.get("createdAt", ""),
                    "updatedAt": datetime.now().astimezone().isoformat()}
                node = ET.Element("orchardAlert", attrs)
                if old is not None:
                    for child in old:
                        node.append(ET.fromstring(ET.tostring(child, encoding="utf-8")))
            db.put(collection, identifier, node)
            advance_sequence(collection, identifier)
            count = 1
        elif kind == "tour":
            for source in root.findall("./tours/tour"):
                harvest_refs = [int(item.get("ref")) for item in source.findall("./harvestRef")]
                if any(db.get("harvests", hid) is None for hid in harvest_refs):
                    missing = next(hid for hid in harvest_refs if db.get("harvests", hid) is None)
                    raise APIError(400, f"La récolte {missing} n'existe pas dans la base.")
                for assignment in source.findall("./assignment"):
                    if db.get("resources", assignment.get("resourceRef")) is None:
                        raise APIError(400, f"La ressource {assignment.get('resourceRef')} n'existe pas dans la base.")
                identifier = int(source.get("id"))
                old = db.get("tours", identifier)
                node = ET.Element("tour", {"id": str(identifier), "scheduledDate": source.get("scheduledDate", ""),
                    "status": source.get("status", "planned"),
                    "notes": old.get("notes", "Import XML") if old is not None else "Import XML",
                    "updatedAt": datetime.now().astimezone().isoformat()})
                if old is not None:
                    for attribute in ("leadUserId", "managerId"):
                        if old.get(attribute):
                            node.set(attribute, old.get(attribute))
                for hid in harvest_refs:
                    ET.SubElement(node, "harvestRef", {"ref": str(hid)})
                for assignment in source.findall("./assignment"):
                    ET.SubElement(node, "assignment", dict(assignment.attrib))
                if old is not None:
                    for child in old.findall("delivery"):
                        node.append(ET.fromstring(ET.tostring(child, encoding="utf-8")))
                    db.put("tours", identifier, node)
                else:
                    db.put("tours", identifier, node)
                advance_sequence("tours", identifier)
                count += 1
        else:
            raise APIError(400, "Import non disponible pour ce XML.")
    return count
def need(u,*roles):
    security.require_user(u)
    if roles and u["role"] not in roles: raise APIError(403,"Votre profil ne permet pas cette action.")
def orchard(db,oid,u):
    r=db.execute("SELECT * FROM orchards WHERE id=?",(oid,)).fetchone()
    if not r or (u["role"]=="farmer" and r["owner_id"]!=u["id"]): raise APIError(404,"Verger introuvable.")
    return r
def visible_orchards(u):
    if config.STORAGE_BACKEND == "basex":
        return BaseXDomainStore().visible_orchards(u)
    with database.connect() as db:
        q="""SELECT o.id,o.owner_id,o.name,o.latitude,o.longitude,o.area_ha,o.variety,o.status,o.maturity_score,
                    o.publicly_visible,u.name AS owner_name
             FROM orchards o JOIN users u ON u.id=o.owner_id"""
        if not u: q+=" WHERE o.publicly_visible=1"
        elif u["role"]=="farmer": q+=" WHERE o.owner_id=? OR o.publicly_visible=1"
        q+=" ORDER BY o.name"
        result=rows(db.execute(q,(u["id"],) if u and u["role"]=="farmer" else ()).fetchall())
        default_row=db.execute("SELECT value FROM settings WHERE key='maturity_threshold'").fetchone()
        default_optimal=float(default_row["value"]) if default_row else .72
        weather_role=bool(u and u["role"] in ("farmer","collection_manager","team_lead","admin"))
        public_fields={"id","name","latitude","longitude","area_ha","variety","status","maturity_score",
                       "maturity_optimal","maturity_uses_variety_optimum","maturity_observed_at","harvest_status","harvest_date","plot_count","plot_area_ha","plots"}
        out=[]
        for item in result:
            oid=item["id"]
            measurement=db.execute("SELECT score,observed_at FROM maturity_measurements WHERE orchard_id=? ORDER BY observed_at DESC,id DESC LIMIT 1",(oid,)).fetchone()
            if measurement:
                item["maturity_score"]=measurement["score"]
                item["maturity_observed_at"]=measurement["observed_at"]
            variety=db.execute("SELECT optimal_maturity FROM olive_varieties WHERE lower(name)=lower(?)",(item["variety"],)).fetchone()
            item["maturity_optimal"]=float(variety["optimal_maturity"]) if variety else default_optimal
            item["maturity_uses_variety_optimum"]=bool(variety)
            harvest=db.execute("SELECT status,desired_date FROM harvest_requests WHERE orchard_id=? AND status<>'cancelled' ORDER BY updated_at DESC,id DESC LIMIT 1",(oid,)).fetchone()
            item["harvest_status"]=harvest["status"] if harvest else "not_scheduled"
            item["harvest_date"]=harvest["desired_date"] if harvest else None
            plot_rows=db.execute("SELECT id,code,area_ha,variety,tree_count,geometry_json FROM plots WHERE orchard_id=? ORDER BY code",(oid,)).fetchall()
            item["plot_count"]=len(plot_rows)
            item["plot_area_ha"]=sum(float(plot["area_ha"]) for plot in plot_rows)
            item["plots"]=[]
            for plot in plot_rows:
                try: boundary=json.loads(plot["geometry_json"]) if plot["geometry_json"] else []
                except (TypeError,ValueError): boundary=[]
                item["plots"].append({"id":plot["id"],"code":plot["code"],"area_ha":float(plot["area_ha"]),
                                      "variety":plot["variety"],"tree_count":plot["tree_count"],"boundary":boundary})
            item["can_update_status"]=bool(u and u["role"]=="team_lead" and db.execute(
                """SELECT 1 FROM tours t JOIN tour_harvests th ON th.tour_id=t.id
                   JOIN harvest_requests h ON h.id=th.harvest_id
                   WHERE t.lead_user_id=? AND t.status='in_progress' AND h.orchard_id=? LIMIT 1""",
                (u["id"],oid)).fetchone())
            if weather_role:
                weather=db.execute("SELECT rain_mm,temperature_c,observed_at FROM weather_measurements WHERE orchard_id=? ORDER BY observed_at DESC,id DESC LIMIT 1",(oid,)).fetchone()
                item["weather_rain_mm"]=weather["rain_mm"] if weather else None
                item["weather_temperature_c"]=weather["temperature_c"] if weather else None
                item["weather_observed_at"]=weather["observed_at"] if weather else None
            owner_is_self=bool(u and u["role"]=="farmer" and item["owner_id"]==u["id"])
            item["is_mine"]=owner_is_self
            if not u or (u["role"]=="farmer" and not owner_is_self):
                item={key:value for key,value in item.items() if key in public_fields}
            else:
                item.pop("owner_id",None)
            out.append(item)
        return out
def harvests(u):
    if config.STORAGE_BACKEND == "basex":
        if u["role"] not in ("farmer","team_lead"):
            need(u,"collection_manager","admin","logistics_manager","mill_manager")
        return BaseXDomainStore().harvests_for_user(u)
    with database.connect() as db:
        q="""SELECT h.*,o.name orchard_name,u.name farmer_name,t.scheduled_date,t.status tour_status
             FROM harvest_requests h JOIN orchards o ON o.id=h.orchard_id JOIN users u ON u.id=h.owner_id
             LEFT JOIN tour_harvests th ON th.harvest_id=h.id LEFT JOIN tours t ON t.id=th.tour_id"""
        if u["role"]=="farmer": q+=" WHERE h.owner_id=?"; args=(u["id"],)
        elif u["role"]=="team_lead":
            q+=" JOIN tours t2 ON t2.id=th.tour_id WHERE t2.lead_user_id=?"; args=(u["id"],)
        else: need(u,"collection_manager","admin","logistics_manager","mill_manager"); args=()
        return rows(db.execute(q+" ORDER BY h.desired_date DESC",args).fetchall())
def alerts(u):
    if config.STORAGE_BACKEND == "basex":
        need(u,"farmer","collection_manager","admin")
        return BaseXDomainStore().alerts_for_user(u)
    with database.connect() as db:
        q="""SELECT a.*,o.name orchard_name,u.name farmer_name FROM alerts a
             JOIN orchards o ON o.id=a.orchard_id JOIN users u ON u.id=a.owner_id"""
        if u["role"]=="farmer": q+=" WHERE a.owner_id=?"; args=(u["id"],)
        else: need(u,"collection_manager","admin"); args=()
        result=rows(db.execute(q+" ORDER BY a.created_at DESC,a.id DESC",args).fetchall())
        for item in result:
            weather=db.execute("SELECT rain_mm,temperature_c,observed_at FROM weather_measurements WHERE orchard_id=? ORDER BY observed_at DESC,id DESC LIMIT 1",
                                (item["orchard_id"],)).fetchone()
            item["weather_rain_mm"]=weather["rain_mm"] if weather else None
            item["weather_temperature_c"]=weather["temperature_c"] if weather else None
            item["weather_observed_at"]=weather["observed_at"] if weather else None
            item["history"]=rows(db.execute("""SELECT ah.status,ah.note,ah.created_at,u.name actor_name
                FROM alert_history ah LEFT JOIN users u ON u.id=ah.actor_id WHERE ah.alert_id=? ORDER BY ah.id""",
                (item["id"],)).fetchall())
        return result
def tours(u):
    need(u)
    if config.STORAGE_BACKEND == "basex":
        if u["role"] not in ("farmer","team_lead","collection_manager","admin","logistics_manager","mill_manager"):
            need(u,"collection_manager","admin","logistics_manager","mill_manager")
        return BaseXDomainStore().tours_for_user(u)
    with database.connect() as db:
        q="""SELECT t.*,l.name lead_name,COUNT(DISTINCT th.harvest_id) harvest_count
             FROM tours t LEFT JOIN users l ON l.id=t.lead_user_id LEFT JOIN tour_harvests th ON th.tour_id=t.id"""
        if u["role"]=="farmer":
            q+=" WHERE EXISTS(SELECT 1 FROM tour_harvests x JOIN harvest_requests h ON h.id=x.harvest_id WHERE x.tour_id=t.id AND h.owner_id=?)"; args=(u["id"],)
        elif u["role"]=="team_lead": q+=" WHERE t.lead_user_id=?"; args=(u["id"],)
        else: need(u,"collection_manager","admin","logistics_manager","mill_manager"); args=()
        return rows(db.execute(q+" GROUP BY t.id ORDER BY t.scheduled_date DESC",args).fetchall())
def maturity_issues(db,ids):
    row=db.execute("SELECT value FROM settings WHERE key='maturity_threshold'").fetchone()
    default_threshold=float(row["value"]) if row else .72
    out=[]
    for hid in ids:
        r=db.execute("""SELECT h.id,h.desired_date,o.name,o.maturity_score,o.variety,
                               COALESCE(v.optimal_maturity,?) threshold
                        FROM harvest_requests h JOIN orchards o ON o.id=h.orchard_id
                        LEFT JOIN olive_varieties v ON lower(v.name)=lower(o.variety) WHERE h.id=?""",
                     (default_threshold,hid)).fetchone()
        threshold=float(r["threshold"]) if r else default_threshold
        if r and (r["maturity_score"] is None or r["maturity_score"]<threshold):
            out.append({"harvest_id":hid,"orchard":r["name"],"maturity":r["maturity_score"],
                        "variety":r["variety"],"threshold":threshold,
                        "suggested_date":(date.fromisoformat(r["desired_date"])+timedelta(days=7)).isoformat()})
    return out
def resource_check(db,rid,tid,day,qty):
    r=db.execute("SELECT * FROM resources WHERE id=? AND active=1",(rid,)).fetchone()
    if not r or r["state"]!="available": raise APIError(409,"Ressource indisponible.")
    if r["availability_start"] and day<r["availability_start"] or r["availability_end"] and day>r["availability_end"]:
        raise APIError(409,f"{r['name']} n’est pas disponible sur cette période.")
    if db.execute("SELECT 1 FROM resource_blocks WHERE resource_id=? AND start_date<=? AND end_date>=?",(rid,day,day)).fetchone():
        raise APIError(409,f"{r['name']} est bloqué sur cette date.")
    clash=db.execute("""SELECT t.id FROM assignments a JOIN tours t ON t.id=a.tour_id
                        WHERE a.resource_id=? AND t.id<>? AND t.scheduled_date=?
                        AND t.status NOT IN ('completed','cancelled')""",(rid,tid,day)).fetchone()
    if clash: raise APIError(409,f"{r['name']} est déjà affecté à une tournée.")
    if r["kind"]=="equipment":
        used=db.execute("""SELECT COALESCE(SUM(a.quantity),0) FROM assignments a JOIN tours t ON t.id=a.tour_id
                           WHERE a.resource_id=? AND t.id<>? AND t.scheduled_date=? AND t.status NOT IN ('completed','cancelled')""",
                        (rid,tid,day)).fetchone()[0]
        if used+qty>r["quantity"]: raise APIError(409,f"Stock insuffisant : {r['name']}.")

def performance_metrics(db,period):
    today=date.today()
    if period=="month": start=today-timedelta(days=30)
    elif period=="season": start=date(today.year if today.month>=10 else today.year-1,10,1)
    elif period=="all": start=None
    else: raise APIError(400,"Période de tableau de bord invalide.")
    date_filter=" AND date(he.created_at)>=?" if start else ""
    args=(start.isoformat(),) if start else ()
    entries=rows(db.execute("""SELECT he.orchard_id,he.quantity_kg,he.bin_id,he.tour_id,he.created_at,o.area_ha
                               FROM harvest_entries he JOIN orchards o ON o.id=he.orchard_id
                               WHERE 1=1"""+date_filter,args).fetchall())
    total_kg=sum(float(e["quantity_kg"]) for e in entries)
    orchard_areas={e["orchard_id"]:float(e["area_ha"]) for e in entries}
    total_area=sum(orchard_areas.values())
    yield_per_ha=total_kg/total_area if total_area else None
    tour_filter=" AND date(completed_at)>=?" if start else ""
    tour_args=(start.isoformat(),) if start else ()
    tours_done=rows(db.execute("SELECT started_at,completed_at FROM tours WHERE status='completed' AND completed_at IS NOT NULL"+tour_filter,tour_args).fetchall())
    durations=[]
    for tour in tours_done:
        try:
            seconds=(datetime.fromisoformat(tour["completed_at"])-datetime.fromisoformat(tour["started_at"])).total_seconds()
            if seconds>=0: durations.append(seconds/3600)
        except (TypeError,ValueError):
            continue
    average_delay=sum(durations)/len(durations) if durations else None
    fill_rows=db.execute("""SELECT he.tour_id,he.bin_id,SUM(he.quantity_kg) used,r.capacity_kg
                            FROM harvest_entries he JOIN resources r ON r.id=he.bin_id
                            WHERE r.kind='bin'"""+date_filter+" GROUP BY he.tour_id,he.bin_id",args).fetchall()
    fills=[float(r["used"])/float(r["capacity_kg"])*100 for r in fill_rows if r["capacity_kg"] and r["capacity_kg"]>0]
    fill_percent=sum(fills)/len(fills) if fills else None
    week_start=today-timedelta(days=35)
    week_start-=timedelta(days=week_start.weekday())
    weekly={ (week_start+timedelta(weeks=i)).isoformat():0.0 for i in range(6) }
    for row in db.execute("SELECT quantity_kg,created_at FROM harvest_entries WHERE date(created_at)>=?",(week_start.isoformat(),)):
        try:
            day=date.fromisoformat(row["created_at"][:10]); monday=day-timedelta(days=day.weekday())
            if monday.isoformat() in weekly: weekly[monday.isoformat()]+=float(row["quantity_kg"])
        except (TypeError,ValueError):
            continue
    return {"period":period,"start_date":start.isoformat() if start else None,"end_date":today.isoformat(),
            "harvested_kg":total_kg,"yield_kg_ha":yield_per_ha,"orchards_measured":len(orchard_areas),
            "average_delay_hours":average_delay,"completed_tours":len(tours_done),
            "bin_fill_percent":fill_percent,"bins_measured":len(fills),
            "weekly":[{"week_start":day,"harvested_kg":round(kg,1)} for day,kg in weekly.items()],
            "has_data":bool(entries or tours_done)}

def handle(method,path,query,body,headers,user,token):
    p=[x for x in path.strip("/").split("/") if x]
    if path=="/api/session" and method=="GET":
        return {"user":{k:user[k] for k in ("id","name","email","role")} if user else None,
                "csrf":user["csrf_token"] if user else "", "demo":config.DEMO_MODE}
    if path in ("/api/external/weather","/api/external/maturity","/api/external/mill-capacity") and method=="GET":
        need(user,"admin","collection_manager","mill_manager")
        if path.endswith("mill-capacity"): return XMLResponse(simulators.PressoirSimule.generer_xml())
        if config.STORAGE_BACKEND == "basex":
            vergers=[{"id":identifier} for identifier in BaseXDomainStore().orchard_ids()]
        else:
            with database.connect() as db: vergers=db.execute("SELECT id FROM orchards ORDER BY id").fetchall()
        maker=simulators.StationMeteoSimulee if path.endswith("weather") else simulators.CapteurMaturiteSimule
        return XMLResponse(maker.generer_xml(vergers))
    if path=="/api/auth/login" and method=="POST":
        email=txt(body,"email",limit=254).lower(); password=txt(body,"password",limit=200)
        failure=None
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            r=store.user_by_email(email)
            if not r or not r["active"]:
                failure=(401,"Identifiants incorrects ou compte inactif.")
            elif r.get("locked_until") and datetime.fromisoformat(r["locked_until"])>datetime.now(timezone.utc):
                failure=(423,"Compte bloqué temporairement.")
            elif not security.verify_password(password,r["password_hash"],r["salt"]):
                try: max_attempts=max(1,int(float(store.setting("max_login_attempts","5"))))
                except (TypeError,ValueError): max_attempts=5
                try: lock_minutes=max(1,int(float(store.setting("login_lock_minutes","10"))))
                except (TypeError,ValueError): lock_minutes=10
                n=r.get("failed_attempts",0)+1
                r["failed_attempts"]=n
                if n>=max_attempts:
                    r["locked_until"]=(datetime.now(timezone.utc)+timedelta(minutes=lock_minutes)).isoformat()
                store.save_user(r)
                failure=(423,"Compte bloqué temporairement.") if n>=max_attempts else (401,"Identifiants incorrects.")
            else:
                r["failed_attempts"]=0
                r["locked_until"]=None
                store.save_user(r)
        else:
            with database.connect() as db:
                r=db.execute("SELECT * FROM users WHERE lower(email)=?",(email,)).fetchone()
                if not r or not r["active"]:
                    failure=(401,"Identifiants incorrects ou compte inactif.")
                elif r["locked_until"] and datetime.fromisoformat(r["locked_until"])>datetime.now(timezone.utc):
                    failure=(423,"Compte bloqué temporairement.")
                elif not security.verify_password(password,r["password_hash"],r["salt"]):
                    settings={x["key"]:x["value"] for x in db.execute(
                        "SELECT key,value FROM settings WHERE key IN ('max_login_attempts','login_lock_minutes')")}
                    try: max_attempts=max(1,int(float(settings.get("max_login_attempts","5"))))
                    except (TypeError,ValueError): max_attempts=5
                    try: lock_minutes=max(1,int(float(settings.get("login_lock_minutes","10"))))
                    except (TypeError,ValueError): lock_minutes=10
                    n=r["failed_attempts"]+1
                    lock=(datetime.now(timezone.utc)+timedelta(minutes=lock_minutes)).isoformat() if n>=max_attempts else None
                    db.execute("UPDATE users SET failed_attempts=?,locked_until=? WHERE id=?",(n,lock,r["id"]))
                    failure=(423,"Compte bloqué temporairement.") if lock else (401,"Identifiants incorrects.")
                else:
                    db.execute("UPDATE users SET failed_attempts=0,locked_until=NULL WHERE id=?",(r["id"],))
        if failure: raise APIError(*failure)
        st,csrf,expiry=security.issue_session(r["id"])
        return {"user":{"id":r["id"],"name":r["name"],"email":r["email"],"role":r["role"]},"csrf":csrf,"token":st,"expires_at":expiry}
    if path=="/api/auth/logout" and method=="POST":
        security.revoke_session(token); return {"ok":True}
    if path=="/api/registration-requests" and method=="POST":
        name=txt(body,"name",limit=140); email=txt(body,"email",limit=254).lower()
        role=body.get("role","farmer")
        public_roles={"farmer","collection_manager","team_lead","logistics_manager","mill_manager"}
        if not isinstance(role,str) or role not in public_roles: raise APIError(400,"Choisissez un rôle autorisé pour l’inscription.")
        if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$",email): raise APIError(400,"Adresse e-mail invalide.")
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            if store.user_by_email(email): raise APIError(409,"Adresse déjà utilisée.")
            if any(item["email"].lower()==email and item["status"]=="pending"
                   for item in store.registration_requests()):
                raise APIError(409,"Une demande d’inscription est déjà en attente pour cette adresse.")
            request=store.create_registration_request(name=name,email=email,
                phone=txt(body,"phone",False,40),orchard_summary=txt(body,"orchard_summary",True,1000),role=role)
            for admin in store.users():
                if admin["active"] and admin["role"]=="admin":
                    store.notify_user(admin["id"],"Nouvelle demande d’inscription",
                        f"Demande de {name} · {security.ROLES[role]}.","/accounts")
            return {"id":request["id"],"status":"pending","role":role,"active":False}
        with database.connect() as db:
            if db.execute("SELECT 1 FROM users WHERE lower(email)=?",(email,)).fetchone(): raise APIError(409,"Adresse déjà utilisée.")
            if db.execute("SELECT 1 FROM registration_requests WHERE lower(email)=? AND status='pending'",(email,)).fetchone():
                raise APIError(409,"Une demande d’inscription est déjà en attente pour cette adresse.")
            cur=db.execute("INSERT INTO registration_requests(name,email,phone,orchard_summary,role) VALUES(?,?,?,?,?)",
                           (name,email,txt(body,"phone",False,40),txt(body,"orchard_summary",True,1000),role))
            notify_role(db,"admin","Nouvelle demande d’inscription",f"Demande de {name} · {security.ROLES[role]}.","/accounts")
            return {"id":cur.lastrowid,"status":"pending","role":role,"active":False}
    if path in ("/api/public/info","/api/public/help") and method=="GET":
        return {"name":"OliveConnect","region":"Sfax","description":"Plateforme coopérative de gestion des vergers, récoltes, alertes, tournées et réceptions.",
                "help":["Depuis Inscription, choisissez un rôle autre qu'administrateur et envoyez une demande. Le compte reste inactif jusqu'à la validation de l'administrateur.","Les récoltes passent par examen et validation avant planification.",
                        "L'agriculteur ne voit que ses propres données privées.","L'aide IA fonctionne après configuration d'une clé côté serveur."]}
    if path=="/api/public/settings" and method=="GET":
        if config.STORAGE_BACKEND == "basex":
            row={"value":BaseXIdentityStore().setting("alert_types")}
        else:
            with database.connect() as db: row=db.execute("SELECT value FROM settings WHERE key='alert_types'").fetchone()
        try: choices=json.loads(row["value"]) if row else ["maturité optimale","pluie","ravageurs","autre"]
        except (TypeError,ValueError): choices=["maturité optimale","pluie","ravageurs","autre"]
        return {"alert_types":[x for x in choices if x in ("maturité optimale","pluie","ravageurs","autre")]}
    if path=="/api/orchards/mine" and method=="GET":
        need(user,"farmer")
        if config.STORAGE_BACKEND == "basex":
            return BaseXDomainStore().orchards_owned_by(user["id"])
        with database.connect() as db:
            return rows(db.execute("SELECT id,name,latitude,longitude,area_ha,variety,tree_count,status,maturity_score,publicly_visible FROM orchards WHERE owner_id=? ORDER BY name",(user["id"],)).fetchall())
    if path in ("/api/map","/api/orchards") and method=="GET": return visible_orchards(user)
    if path=="/api/orchards" and method=="POST":
        need(user,"farmer")
        name=txt(body,"name",limit=140); lat=num(body,"latitude",-90,90); lon=num(body,"longitude",-180,180)
        area=num(body,"area_ha",.01,1e6); variety=txt(body,"variety",limit=100); trees_value=num(body,"tree_count",0,100_000_000,0); trees=int(trees_value)
        if trees!=trees_value: raise APIError(400,"Le nombre d'arbres doit être un entier.")
        if config.STORAGE_BACKEND == "basex":
            store=BaseXDomainStore()
            if any((item.get("name") or "").casefold()==name.casefold()
                   for item in store.orchards_owned_by(user["id"])):
                raise APIError(409,"Un verger portant ce nom existe déjà dans votre exploitation.")
            owner=BaseXIdentityStore().user_by_id(user["id"])
            created=store.create_orchard(owner_id=user["id"],owner_email=owner["email"],name=name,
                latitude=lat,longitude=lon,area_ha=area,variety=variety,tree_count=trees,
                publicly_visible=bool(body.get("publicly_visible")),plot_code=txt(body,"plot_code",False,40) or "P1")
            security.audit(user["id"],"create","orchard",created["id"],name)
            return created
        with database.connect() as db:
            if db.execute("SELECT 1 FROM orchards WHERE owner_id=? AND lower(name)=lower(?) LIMIT 1",(user["id"],name)).fetchone():
                raise APIError(409,"Un verger portant ce nom existe déjà dans votre exploitation.")
            c=db.execute("""INSERT INTO orchards(owner_id,name,latitude,longitude,area_ha,variety,tree_count,publicly_visible)
                            VALUES(?,?,?,?,?,?,?,?)""",(user["id"],name,lat,lon,area,variety,trees,int(bool(body.get("publicly_visible")))))
            db.execute("INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count) VALUES(?,?,?,?,?)",
                       (c.lastrowid,txt(body,"plot_code",False,40) or "P1",area,variety,trees))
            audit(db,user,"create","orchard",c.lastrowid,name)
            return dict(db.execute("SELECT * FROM orchards WHERE id=?",(c.lastrowid,)).fetchone())
    if len(p)==3 and p[1]=="orchards" and method=="PATCH":
        need(user,"collection_manager","team_lead","admin"); oid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            store=BaseXDomainStore()
            orchard_row=next((item for item in store.orchards_owned_by(user["id"])
                              if item["id"]==oid),None) if user["role"]=="farmer" else None
            if user["role"]=="farmer":
                if not orchard_row: raise APIError(404,"Verger introuvable.")
            else:
                with BaseXDB() as db:
                    node=db.get("orchards",oid)
                orchard_row=BaseXDomainStore._orchard(node) if node is not None else None
                if not orchard_row: raise APIError(404,"Verger introuvable.")
            status=body.get("status",orchard_row["status"])
            if status not in ("available","planned","in_progress","completed","attention"):
                raise APIError(400,"Statut invalide.")
            if user["role"]=="team_lead":
                if status not in ("in_progress","completed"):
                    raise APIError(400,"Le chef d'équipe peut uniquement marquer un verger en cours ou terminé.")
                if not store.team_lead_has_active_orchard(user["id"],oid):
                    raise APIError(403,"Ce verger n'appartient pas à une tournée active qui vous est affectée.")
            public=bool(body.get("publicly_visible",orchard_row["publicly_visible"]))
            updated=store.set_orchard_status(oid,status,public)
            if updated is None: raise APIError(404,"Verger introuvable.")
            security.audit(user["id"],"update-status","orchard",oid,status)
            return {"id":oid,"status":status}
        with database.connect() as db:
            o=orchard(db,oid,user)
            status=body.get("status",o["status"])
            if status not in ("available","planned","in_progress","completed","attention"): raise APIError(400,"Statut invalide.")
            if user["role"]=="team_lead":
                if status not in ("in_progress","completed"):
                    raise APIError(400,"Le chef d'équipe peut uniquement marquer un verger en cours ou terminé.")
                assigned=db.execute("""SELECT 1 FROM tours t JOIN tour_harvests th ON th.tour_id=t.id
                    JOIN harvest_requests h ON h.id=th.harvest_id WHERE t.lead_user_id=? AND t.status='in_progress'
                    AND h.orchard_id=? LIMIT 1""",(user["id"],oid)).fetchone()
                if not assigned: raise APIError(403,"Ce verger n'appartient pas à une tournée active qui vous est affectée.")
            public=int(bool(body.get("publicly_visible",o["publicly_visible"])))
            db.execute("UPDATE orchards SET status=?,publicly_visible=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,public,oid))
            audit(db,user,"update-status","orchard",oid,status)
            return {"id":oid,"status":status}
    if path=="/api/staff" and method=="GET":
        need(user,"collection_manager","admin")
        role=query.get("role",["team_lead"])[0]
        if role!="team_lead": raise APIError(400,"Profil de recherche invalide.")
        if config.STORAGE_BACKEND == "basex":
            return [{"id":item["id"],"name":item["name"]} for item in BaseXIdentityStore().users()
                    if item["role"]==role and item["active"]]
        with database.connect() as db:
            return rows(db.execute("SELECT id,name FROM users WHERE role=? AND active=1 ORDER BY name",(role,)).fetchall())
    if len(p)==4 and p[1]=="plots" and p[3]=="boundary" and method=="PATCH":
        need(user,"farmer"); plot_id=int(p[2]); raw_points=body.get("points")
        if not isinstance(raw_points,list) or not 3<=len(raw_points)<=200:
            raise APIError(400,"Une limite de parcelle doit contenir entre 3 et 200 points.")
        points=[]
        for pair in raw_points:
            if not isinstance(pair,(list,tuple)) or len(pair)!=2:
                raise APIError(400,"Chaque point doit contenir une latitude et une longitude.")
            try: lat,lon=float(pair[0]),float(pair[1])
            except (TypeError,ValueError): raise APIError(400,"Coordonnées de parcelle invalides.")
            if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
                raise APIError(400,"Coordonnées de parcelle hors limites.")
            points.append([round(lat,7),round(lon,7)])
        if config.STORAGE_BACKEND == "basex":
            code=BaseXDomainStore().update_plot_boundary(plot_id,user["id"],points)
            if code is None: raise APIError(404,"Parcelle introuvable.")
            security.audit(user["id"],"set-boundary","plot",plot_id,f"{code} · {len(points)} points")
            return {"id":plot_id,"point_count":len(points)}
        with database.connect() as db:
            row=db.execute("SELECT p.id,p.code,o.owner_id FROM plots p JOIN orchards o ON o.id=p.orchard_id WHERE p.id=?",(plot_id,)).fetchone()
            if not row or row["owner_id"]!=user["id"]: raise APIError(404,"Parcelle introuvable.")
            geometry=json.dumps(points,separators=(",",":"))
            db.execute("UPDATE plots SET geometry_json=? WHERE id=?",(geometry,plot_id))
            audit(db,user,"set-boundary","plot",plot_id,f"{row['code']} · {len(points)} points")
            return {"id":plot_id,"point_count":len(points)}
    if path=="/api/harvests" and method=="GET": need(user); return harvests(user)
    if path=="/api/harvests" and method=="POST":
        need(user,"farmer"); oid=int(body.get("orchard_id",0)); typ=body.get("harvest_type","planned")
        if typ not in ("planned","urgent"): raise APIError(400,"Type invalide.")
        day=dte(body.get("desired_date"),"desired_date",True); kg=num(body,"estimated_kg",1,1e8)
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); orchard_row=domain.orchard_by_id(oid)
            if not orchard_row or orchard_row.get("owner_id")!=user["id"]:
                raise APIError(404,"Verger introuvable.")
            created=domain.create_harvest(orchard_id=oid,owner_id=user["id"],harvest_type=typ,
                desired_date=day,estimated_kg=kg,actor_id=user["id"])
            root=xml_service.etree.Element("harvest",{"id":str(created["id"]),"orchardRef":str(oid),
                "type":typ,"status":"pending_review","desiredDate":day,"estimatedKg":str(kg),
                "createdAt":created["created_at"]})
            record_generated_xml(None,user,"harvest",f"recolte-{created['id']}.xml",root)
            BaseXIdentityStore().notify_role("collection_manager","Nouvelle demande",
                f"Récolte déclarée pour {orchard_row['name']}.","/harvests")
            security.audit(user["id"],"create","harvest",created["id"],typ)
            return {"id":created["id"],"status":"pending_review"}
        with database.connect() as db:
            o=orchard(db,oid,user)
            c=db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg) VALUES(?,?,?,?,?)",
                         (oid,user["id"],typ,day,kg))
            harvest_history(db,c.lastrowid,user,"pending_review","Demande de récolte créée.")
            root=xml_service.etree.Element("harvest",{"id":str(c.lastrowid),"orchardRef":str(oid),"type":typ,
                "status":"pending_review","desiredDate":day,"estimatedKg":str(kg),
                "createdAt":datetime.now(timezone.utc).isoformat()})
            record_generated_xml(db,user,"harvest",f"recolte-{c.lastrowid}.xml",root)
            notify_role(db,"collection_manager","Nouvelle demande",f"Récolte déclarée pour {o['name']}.","/harvests")
            audit(db,user,"create","harvest",c.lastrowid,typ)
            return {"id":c.lastrowid,"status":"pending_review"}
    if len(p)==4 and p[1]=="harvests" and p[3]=="decision" and method=="PATCH":
        need(user,"collection_manager","admin"); hid=int(p[2]); decision=body.get("decision")
        if decision not in ("approved","rejected"): raise APIError(400,"Décision invalide.")
        note=txt(body,"note",decision=="rejected",1000)
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore()
            current=domain.harvest_by_id(hid)
            if not current or current.get("status")!="pending_review":
                raise APIError(409,"Demande non disponible.")
            updated=domain.decide_harvest(hid,status=decision,note=note,actor_id=user["id"])
            if updated is None: raise APIError(409,"Demande non disponible.")
            message="Demande acceptée." if decision=="approved" else f"Demande refusée : {note}"
            BaseXIdentityStore().notify_user(current["owner_id"],"Décision de récolte",message,"/harvests")
            security.audit(user["id"],decision,"harvest",hid,note)
            return {"id":hid,"status":decision}
        with database.connect() as db:
            h=db.execute("SELECT * FROM harvest_requests WHERE id=? AND status='pending_review'",(hid,)).fetchone()
            if not h: raise APIError(409,"Demande non disponible.")
            db.execute("UPDATE harvest_requests SET status=?,decision_note=?,reviewed_by=?,reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                       (decision,note,user["id"],hid))
            harvest_history(db,hid,user,decision,note or "Demande acceptée.")
            notify(db,h["owner_id"],"Décision de récolte","Demande acceptée." if decision=="approved" else f"Demande refusée : {note}","/harvests")
            audit(db,user,decision,"harvest",hid,note)
            return {"id":hid,"status":decision}
    if len(p)==3 and p[1]=="harvests" and method=="PATCH":
        need(user,"farmer"); hid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); current=domain.harvest_by_id(hid)
            if not current or current["owner_id"]!=user["id"]: raise APIError(404,"Collecte introuvable.")
            action="cancel" if body.get("action")=="cancel" else "update"
            day=current["desired_date"]; kg=current["estimated_kg"]
            if action!="cancel":
                day=dte(body.get("desired_date",day),"desired_date",True)
                kg=num({"kg":body.get("estimated_kg",kg)},"kg",1,1e8)
            result=domain.update_harvest_request(hid,action=action,desired_date=day,
                estimated_kg=kg,actor=user)
            if result.get("error")=="missing": raise APIError(404,"Collecte introuvable.")
            if result.get("error")=="started": raise APIError(409,"Tournée déjà démarrée.")
            if result.get("error")=="not_editable": raise APIError(409,"Collecte non modifiable.")
            return result
        with database.connect() as db:
            h=db.execute("SELECT * FROM harvest_requests WHERE id=? AND owner_id=?",(hid,user["id"])).fetchone()
            if not h: raise APIError(404,"Collecte introuvable.")
            t=db.execute("SELECT t.id,t.status FROM tours t JOIN tour_harvests x ON x.tour_id=t.id WHERE x.harvest_id=?",(hid,)).fetchone()
            if t and t["status"] in ("in_progress","completed"): raise APIError(409,"Tournée déjà démarrée.")
            if body.get("action")=="cancel":
                db.execute("UPDATE harvest_requests SET status='cancelled',updated_at=CURRENT_TIMESTAMP WHERE id=?",(hid,)); db.execute("DELETE FROM tour_harvests WHERE harvest_id=?",(hid,))
                harvest_history(db,hid,user,"cancelled","Demande annulée par l'agriculteur.")
                if t and t["status"]=="planned" and not db.execute("SELECT 1 FROM tour_harvests WHERE tour_id=? LIMIT 1",(t["id"],)).fetchone():
                    db.execute("UPDATE tours SET status='cancelled',updated_at=CURRENT_TIMESTAMP WHERE id=?",(t["id"],))
                    db.execute("DELETE FROM deliveries WHERE tour_id=?",(t["id"],))
                    db.execute("DELETE FROM assignments WHERE tour_id=?",(t["id"],))
                notify_role(db,"collection_manager","Collecte annulée",f"Demande {hid} annulée.","/harvests")
                audit(db,user,"cancel","harvest",hid,"Demande annulée par l’agriculteur.")
                return {"id":hid,"status":"cancelled"}
            if h["status"] not in ("pending_review","approved","scheduled"): raise APIError(409,"Collecte non modifiable.")
            day=dte(body.get("desired_date",h["desired_date"]),"desired_date",True)
            kg=num({"kg":body.get("estimated_kg",h["estimated_kg"])},"kg",1,1e8)
            if t:
                db.execute("DELETE FROM tour_harvests WHERE harvest_id=?",(hid,))
                if t["status"]=="planned" and not db.execute("SELECT 1 FROM tour_harvests WHERE tour_id=? LIMIT 1",(t["id"],)).fetchone():
                    db.execute("UPDATE tours SET status='cancelled',updated_at=CURRENT_TIMESTAMP WHERE id=?",(t["id"],))
                    db.execute("DELETE FROM deliveries WHERE tour_id=?",(t["id"],))
                    db.execute("DELETE FROM assignments WHERE tour_id=?",(t["id"],))
            db.execute("UPDATE harvest_requests SET desired_date=?,estimated_kg=?,status='pending_review',updated_at=CURRENT_TIMESTAMP WHERE id=?",(day,kg,hid))
            harvest_history(db,hid,user,"pending_review",json.dumps({"desired_date":day,"estimated_kg":kg},ensure_ascii=False))
            notify_role(db,"collection_manager","Collecte modifiée",f"Demande {hid} modifiée.","/harvests")
            audit(db,user,"update","harvest",hid,json.dumps({"desired_date":day,"estimated_kg":kg},ensure_ascii=False))
            return {"id":hid,"status":"pending_review"}
    if len(p)==4 and p[1]=="harvests" and p[3]=="history" and method=="GET":
        need(user); hid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); harvest=domain.harvest_by_id(hid)
            if not harvest: raise APIError(404,"Collecte introuvable.")
            if user["role"]=="farmer" and harvest["owner_id"]!=user["id"]:
                raise APIError(404,"Collecte introuvable.")
            if user["role"]=="team_lead" and not domain.team_lead_has_harvest(user["id"],hid):
                raise APIError(404,"Collecte introuvable.")
            if user["role"] not in ("farmer","team_lead","collection_manager","admin"):
                raise APIError(403,"Votre profil ne permet pas de consulter cet historique.")
            events=domain.harvest_history(hid)
            return events if events is not None else []
        with database.connect() as db:
            h=db.execute("SELECT owner_id FROM harvest_requests WHERE id=?",(hid,)).fetchone()
            if not h: raise APIError(404,"Collecte introuvable.")
            if user["role"]=="farmer" and h["owner_id"]!=user["id"]: raise APIError(404,"Collecte introuvable.")
            if user["role"]=="team_lead" and not db.execute("""SELECT 1 FROM tour_harvests x JOIN tours t ON t.id=x.tour_id
                 WHERE x.harvest_id=? AND t.lead_user_id=? LIMIT 1""",(hid,user["id"])).fetchone():
                raise APIError(404,"Collecte introuvable.")
            if user["role"] not in ("farmer","team_lead","collection_manager","admin"):
                raise APIError(403,"Votre profil ne permet pas de consulter cet historique.")
            return rows(db.execute("""SELECT hh.status,hh.note,hh.created_at,u.name actor_name FROM harvest_history hh
                LEFT JOIN users u ON u.id=hh.actor_id WHERE hh.harvest_id=? ORDER BY hh.id""",(hid,)).fetchall())
    if path=="/api/alerts" and method=="GET": need(user); return alerts(user)
    if path=="/api/alerts" and method=="POST":
        need(user,"farmer"); oid=int(body.get("orchard_id",0)); typ=txt(body,"alert_type",limit=60); desc=txt(body,"description",limit=1600)
        if config.STORAGE_BACKEND == "basex":
            raw_alert_types=BaseXIdentityStore().setting("alert_types")
        else:
            with database.connect() as db:
                row=db.execute("SELECT value FROM settings WHERE key='alert_types'").fetchone()
            raw_alert_types=row["value"] if row else None
        try: allowed_alert_types=json.loads(raw_alert_types) if raw_alert_types else ["maturité optimale","pluie","ravageurs","autre"]
        except (TypeError,ValueError): allowed_alert_types=["maturité optimale","pluie","ravageurs","autre"]
        aliases={"weather":"pluie","rain":"pluie","pests":"ravageurs","maturity":"maturité optimale","optimal_maturity":"maturité optimale"}
        typ=aliases.get(typ.casefold(),typ)
        if typ not in allowed_alert_types: raise APIError(400,"Type d'alerte non disponible dans les paramètres de la coopérative.")
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); o=domain.orchard_by_id(oid)
            if not o or o["owner_id"]!=user["id"]: raise APIError(404,"Verger introuvable.")
            lat=num(body,"latitude",-90,90,o["latitude"]); lon=num(body,"longitude",-180,180,o["longitude"])
            alert=domain.create_alert(orchard_id=oid,owner_id=user["id"],alert_type=typ,
                description=desc,latitude=lat,longitude=lon,actor_id=user["id"])
            root=xml_service.etree.Element("orchardAlert",{"id":str(alert["id"]),"orchardRef":str(oid),"type":typ,
                "status":"new","description":desc,"latitude":str(lat),"longitude":str(lon),
                "createdAt":datetime.now(timezone.utc).isoformat()})
            record_generated_xml(None,user,"alert",f"alerte-{alert['id']}.xml",root)
            identity=BaseXIdentityStore()
            identity.notify_role("collection_manager","Nouvelle alerte",f"{typ} signalée pour {o['name']}.","/alerts")
            identity.log_audit(user["id"],"create","alert",alert["id"],typ)
            return {"id":alert["id"],"status":"new"}
        with database.connect() as db:
            o=orchard(db,oid,user); lat=num(body,"latitude",-90,90,o["latitude"]); lon=num(body,"longitude",-180,180,o["longitude"])
            c=db.execute("INSERT INTO alerts(orchard_id,owner_id,alert_type,description,latitude,longitude) VALUES(?,?,?,?,?,?)",
                         (oid,user["id"],typ,desc,lat,lon))
            alert_history(db,c.lastrowid,user,"new","Signalement initial.")
            root=xml_service.etree.Element("orchardAlert",{"id":str(c.lastrowid),"orchardRef":str(oid),"type":typ,
                "status":"new","description":desc,"latitude":str(lat),"longitude":str(lon),
                "createdAt":datetime.now(timezone.utc).isoformat()})
            record_generated_xml(db,user,"alert",f"alerte-{c.lastrowid}.xml",root)
            notify_role(db,"collection_manager","Nouvelle alerte",f"{typ} signalée pour {o['name']}.","/alerts")
            audit(db,user,"create","alert",c.lastrowid,typ)
            return {"id":c.lastrowid,"status":"new"}
    if len(p)==4 and p[1]=="alerts" and p[3]=="treat" and method=="PATCH":
        need(user,"collection_manager","admin"); aid=int(p[2])
        action_kind=body.get("action_kind")
        if action_kind is not None and action_kind not in ("urgent_harvest","intervention","close"):
            raise APIError(400,"Action de traitement invalide.")
        status=body.get("status","in_progress"); action=txt(body,"action",status=="treated",800)
        if action_kind=="intervention": status="in_progress"; action="Intervention : "+txt(body,"note",True,700)
        elif action_kind=="close": status="treated"; action="Clôture : "+txt(body,"note",True,700)
        elif action_kind=="urgent_harvest": status="in_progress"; action="Récolte urgente déclenchée."
        if status not in ("in_progress","treated"): raise APIError(400,"Statut d'alerte invalide.")
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); identity=BaseXIdentityStore(); alert=domain.alert_by_id(aid)
            if not alert: raise APIError(404,"Alerte introuvable.")
            if alert["status"]=="treated": raise APIError(409,"Cette alerte est déjà clôturée.")
            if action_kind=="urgent_harvest":
                day=dte(body.get("desired_date",(date.today()+timedelta(days=1)).isoformat()),"desired_date",True)
                kg=num(body,"estimated_kg",1,1e8)
                harvest=domain.create_harvest(orchard_id=alert["orchard_id"],owner_id=alert["owner_id"],
                    harvest_type="urgent",desired_date=day,estimated_kg=kg,actor_id=user["id"])
                hroot=xml_service.etree.Element("harvest",{"id":str(harvest["id"]),"orchardRef":str(alert["orchard_id"]),
                    "type":"urgent","status":"pending_review","desiredDate":day,"estimatedKg":str(kg),
                    "createdAt":datetime.now(timezone.utc).isoformat()})
                record_generated_xml(None,user,"harvest",f"recolte-{harvest['id']}.xml",hroot)
                action+=f" Demande urgente #{harvest['id']} ({kg:g} kg) pour le {day}."
                identity.notify_role("collection_manager","Récolte urgente",f"Demande urgente depuis l'alerte #{aid}.","/harvests")
                identity.notify_user(alert["owner_id"],"Récolte urgente créée",action,"/harvests")
            saved=domain.treat_alert(aid,status=status,action=action,actor_id=user["id"])
            if saved is None: raise APIError(409,"Cette alerte est déjà clôturée.")
            identity.notify_user(alert["owner_id"],"Alerte mise à jour",action,"/alerts")
            identity.log_audit(user["id"],"treat","alert",aid,action)
            return {"id":aid,"status":status}
        with database.connect() as db:
            a=db.execute("SELECT * FROM alerts WHERE id=?",(aid,)).fetchone()
            if not a: raise APIError(404,"Alerte introuvable.")
            if a["status"]=="treated": raise APIError(409,"Cette alerte est déjà clôturée.")
            if action_kind=="urgent_harvest":
                day=dte(body.get("desired_date",(date.today()+timedelta(days=1)).isoformat()),"desired_date",True)
                kg=num(body,"estimated_kg",1,1e8)
                cur=db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg) VALUES(?,?,'urgent',?,?)",
                               (a["orchard_id"],a["owner_id"],day,kg))
                harvest_history(db,cur.lastrowid,user,"pending_review",f"Créée depuis l'alerte #{aid}.")
                hroot=xml_service.etree.Element("harvest",{"id":str(cur.lastrowid),"orchardRef":str(a["orchard_id"]),
                    "type":"urgent","status":"pending_review","desiredDate":day,"estimatedKg":str(kg),
                    "createdAt":datetime.now(timezone.utc).isoformat()})
                record_generated_xml(db,user,"harvest",f"recolte-{cur.lastrowid}.xml",hroot)
                action+=f" Demande urgente #{cur.lastrowid} ({kg:g} kg) pour le {day}."
                notify_role(db,"collection_manager","Récolte urgente",f"Demande urgente depuis l'alerte #{aid}.","/harvests")
                notify(db,a["owner_id"],"Récolte urgente créée",action,"/harvests")
            db.execute("UPDATE alerts SET status=?,action=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,action,aid))
            alert_history(db,aid,user,status,action)
            notify(db,a["owner_id"],"Alerte mise à jour",action,"/alerts")
            audit(db,user,"treat","alert",aid,action)
            return {"id":aid,"status":status}
    if len(p)==4 and p[1]=="alerts" and p[3]=="history" and method=="GET":
        need(user); aid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); alert=domain.alert_by_id(aid)
            if not alert: raise APIError(404,"Alerte introuvable.")
            if user["role"]=="farmer" and alert["owner_id"]!=user["id"]:
                raise APIError(404,"Alerte introuvable.")
            if user["role"] not in ("farmer","collection_manager","admin"):
                raise APIError(403,"Votre profil ne permet pas de consulter cet historique.")
            history=domain.alert_history(aid)
            return history if history is not None else []
        with database.connect() as db:
            a=db.execute("SELECT owner_id FROM alerts WHERE id=?",(aid,)).fetchone()
            if not a: raise APIError(404,"Alerte introuvable.")
            if user["role"]=="farmer" and a["owner_id"]!=user["id"]: raise APIError(404,"Alerte introuvable.")
            if user["role"] not in ("farmer","collection_manager","admin"):
                raise APIError(403,"Votre profil ne permet pas de consulter cet historique.")
            return rows(db.execute("""SELECT ah.status,ah.note,ah.created_at,u.name actor_name FROM alert_history ah
                LEFT JOIN users u ON u.id=ah.actor_id WHERE ah.alert_id=? ORDER BY ah.id""",(aid,)).fetchall())
    if path=="/api/maturity/check" and method=="POST":
        need(user,"collection_manager","admin"); ids=[int(x) for x in body.get("harvest_ids",[])]
        if config.STORAGE_BACKEND == "basex": return {"issues":BaseXDomainStore().maturity_issues(ids)}
        with database.connect() as db: return {"issues":maturity_issues(db,ids)}
    if path=="/api/tours" and method=="GET": return tours(user)
    if path=="/api/tours" and method=="POST":
        need(user,"collection_manager","admin"); ids=[int(x) for x in body.get("harvest_ids",[])]
        if not ids or len(ids)!=len(set(ids)): raise APIError(400,"Sélectionnez des demandes distinctes.")
        day=dte(body.get("scheduled_date"),"scheduled_date",True)
        if config.STORAGE_BACKEND == "basex":
            lead=body.get("lead_user_id") or None
            try: lead=int(lead) if lead is not None else None
            except (TypeError,ValueError): raise APIError(400,"Chef d'équipe invalide.")
            result=BaseXDomainStore().create_tour(harvest_ids=ids,scheduled_date=day,lead_user_id=lead,
                manager_id=user["id"],notes=str(body.get("notes", ""))[:800],
                maturity_override=bool(body.get("maturity_override")))
            if result.get("error")=="harvests": raise APIError(409,"Seules les demandes validées sont planifiables.")
            if result.get("error")=="lead": raise APIError(400,"Chef d'équipe invalide.")
            if result.get("error")=="maturity": raise APIError(409,"Maturité insuffisante.",result.get("issues"))
            return result
        with database.connect() as db:
            marks=",".join("?" for _ in ids)
            hs=db.execute(f"SELECT * FROM harvest_requests WHERE id IN ({marks})",ids).fetchall()
            if len(hs)!=len(ids) or any(h["status"]!="approved" for h in hs): raise APIError(409,"Seules les demandes validées sont planifiables.")
            issues=maturity_issues(db,ids)
            if issues and not body.get("maturity_override"): raise APIError(409,"Maturité insuffisante.",issues)
            lead=body.get("lead_user_id") or None
            if lead and not db.execute("SELECT 1 FROM users WHERE id=? AND role='team_lead' AND active=1",(int(lead),)).fetchone():
                raise APIError(400,"Chef d'équipe invalide.")
            c=db.execute("INSERT INTO tours(scheduled_date,lead_user_id,manager_id,notes) VALUES(?,?,?,?)",(day,lead,user["id"],body.get("notes","")[:800]))
            tid=c.lastrowid
            for h in hs:
                db.execute("INSERT INTO tour_harvests(tour_id,harvest_id) VALUES(?,?)",(tid,h["id"]))
                db.execute("UPDATE harvest_requests SET status='scheduled' WHERE id=?",(h["id"],))
                harvest_history(db,h["id"],user,"scheduled",f"Planifiée le {day} · tournée #{tid}.")
                notify(db,h["owner_id"],"Collecte prévue",f"Collecte planifiée le {day}.","/harvests")
            audit(db,user,"plan","tour",tid,str(ids))
            return {"id":tid,"scheduled_date":day,"harvest_ids":ids,"maturity_warnings":issues}
    if path=="/api/tours/assign" and method=="POST":
        need(user,"collection_manager","admin"); tid=int(body.get("tour_id",0)); items=body.get("assignments",[])
        if not isinstance(items,list) or not items: raise APIError(400,"Affectez au moins une ressource à la tournée.")
        ids=[]
        for item in items:
            try: rid=int(item["resource_id"]); qty=int(item.get("quantity",1))
            except (KeyError,TypeError,ValueError): raise APIError(400,"Affectation de ressource invalide.")
            if rid<=0 or qty<=0: raise APIError(400,"Une ressource et une quantité positive sont requises.")
            ids.append(rid)
        if len(ids)!=len(set(ids)): raise APIError(400,"Chaque ressource ne peut être sélectionnée qu'une fois.")
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().assign_resources(tid,[{"resource_id":int(item["resource_id"]),
                "quantity":int(item.get("quantity",1))} for item in items],user["id"])
            errors={"tour":(409,"Tournée non modifiable."),"unavailable":(409,"Ressource indisponible."),
                "availability":(409,"Ressource indisponible sur la période de la tournée."),
                "blocked":(409,"La ressource est bloquée sur cette date."),
                "conflict":(409,"La ressource est déjà affectée à une tournée."),
                "quantity":(409,"La quantité demandée dépasse le stock disponible.")}
            if result.get("error") in errors:
                code,message=errors[result["error"]]; raise APIError(code,message)
            return result
        with database.connect() as db:
            t=db.execute("SELECT * FROM tours WHERE id=? AND status='planned'",(tid,)).fetchone()
            if not t: raise APIError(409,"Tournée non modifiable.")
            for x in items: resource_check(db,int(x["resource_id"]),tid,t["scheduled_date"],int(x.get("quantity",1)))
            db.execute("DELETE FROM deliveries WHERE tour_id=?",(tid,))
            db.execute("DELETE FROM assignments WHERE tour_id=?",(tid,))
            for x in items:
                rid=int(x["resource_id"]); qty=int(x.get("quantity",1))
                db.execute("INSERT INTO assignments(tour_id,resource_id,quantity) VALUES(?,?,?)",(tid,rid,qty))
                r=db.execute("SELECT kind FROM resources WHERE id=?",(rid,)).fetchone()
                if r["kind"]=="bin": db.execute("INSERT INTO deliveries(tour_id,bin_id) VALUES(?,?)",(tid,rid))
            audit(db,user,"assign","tour",tid,json.dumps(items))
            return {"tour_id":tid,"count":len(items)}
    if path=="/api/tours/progress" and method=="PATCH":
        need(user,"team_lead","admin"); tid=int(body.get("tour_id",0)); status=body.get("status")
        if status not in ("in_progress","completed"): raise APIError(400,"Avancement invalide.")
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().progress_tour(tid,status=status,actor=user)
            if result.get("error")=="not_found": raise APIError(404,"Tournée introuvable.")
            if result.get("error")=="transition": raise APIError(409,"Transition impossible : vérifiez l’état actuel de la tournée.")
            return result
        with database.connect() as db:
            t=db.execute("SELECT * FROM tours WHERE id=?",(tid,)).fetchone()
            if not t or user["role"]=="team_lead" and t["lead_user_id"]!=user["id"]: raise APIError(404,"Tournée introuvable.")
            expected="planned" if status=="in_progress" else "in_progress"
            if t["status"]!=expected: raise APIError(409,"Transition impossible : vérifiez l’état actuel de la tournée.")
            if status=="in_progress":
                db.execute("UPDATE tours SET status=?,started_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,tid))
            else:
                db.execute("UPDATE tours SET status=?,completed_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,tid))
            hs=db.execute("SELECT h.id,h.owner_id FROM harvest_requests h JOIN tour_harvests x ON x.harvest_id=h.id WHERE x.tour_id=?",(tid,)).fetchall()
            state="in_progress" if status=="in_progress" else "completed"
            db.execute("UPDATE harvest_requests SET status=? WHERE id IN (SELECT harvest_id FROM tour_harvests WHERE tour_id=?)",(state,tid))
            for h in hs:
                harvest_history(db,h["id"],user,state,f"Tournée #{tid} {state}.")
                notify(db,h["owner_id"],"Avancement de la récolte",f"La tournée est {state}.","/tracking")
            audit(db,user,"progress","tour",tid,status)
            return {"id":tid,"status":status}
    if path=="/api/recolte-entries" and method=="POST":
        need(user,"team_lead","admin"); tid=int(body.get("tour_id",0)); hid=int(body.get("harvest_id",0))
        kg=num(body,"quantity_kg",.1,1e8); bid=int(body.get("bin_id",0)) or None
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().harvest_entry(tour_id=tid,harvest_id=hid,quantity_kg=kg,bin_id=bid,actor=user)
            errors={"tour":(409,"Tournée non démarrée ou non affectée."),"harvest":(400,"Récolte absente de cette tournée."),
                    "bin":(400,"Benne non affectée."),"capacity":(409,"Quantité supérieure à la capacité de la benne.")}
            if result.get("error") in errors:
                code,message=errors[result["error"]]; raise APIError(code,message)
            return result
        with database.connect() as db:
            t=db.execute("SELECT * FROM tours WHERE id=? AND status='in_progress'",(tid,)).fetchone()
            if not t or user["role"]=="team_lead" and t["lead_user_id"]!=user["id"]: raise APIError(409,"Tournée non démarrée ou non affectée.")
            h=db.execute("SELECT h.orchard_id,h.owner_id FROM harvest_requests h JOIN tour_harvests x ON x.harvest_id=h.id WHERE h.id=? AND x.tour_id=?",(hid,tid)).fetchone()
            if not h: raise APIError(400,"Récolte absente de cette tournée.")
            warning=""
            if bid:
                if not db.execute("SELECT 1 FROM assignments WHERE tour_id=? AND resource_id=?",(tid,bid)).fetchone(): raise APIError(400,"Benne non affectée.")
                b=db.execute("SELECT capacity_kg FROM resources WHERE id=? AND kind='bin'",(bid,)).fetchone()
                used=db.execute("SELECT COALESCE(SUM(quantity_kg),0) FROM harvest_entries WHERE tour_id=? AND bin_id=?",(tid,bid)).fetchone()[0]
                if b and used+kg>b["capacity_kg"]: warning="Quantité supérieure à la capacité de la benne."
            c=db.execute("INSERT INTO harvest_entries(tour_id,harvest_id,orchard_id,bin_id,quantity_kg,recorded_by) VALUES(?,?,?,?,?,?)",
                         (tid,hid,h["orchard_id"],bid,kg,user["id"]))
            notify(db,h["owner_id"],"Récolte enregistrée",f"{kg:g} kg saisis.","/tracking")
            return {"id":c.lastrowid,"warning":warning}
    if path=="/api/resources" and method=="GET":
        need(user,"logistics_manager","collection_manager","admin","team_lead")
        if config.STORAGE_BACKEND == "basex": return BaseXDomainStore().resources()
        with database.connect() as db: return rows(db.execute("SELECT * FROM resources ORDER BY kind,name").fetchall())
    if path=="/api/resources" and method=="POST":
        need(user,"logistics_manager","admin"); kind=body.get("kind")
        if kind not in ("worker","tractor","bin","equipment"): raise APIError(400,"Type de ressource invalide.")
        code=txt(body,"code",limit=60); name=txt(body,"name",limit=120)
        cap=num(body,"capacity_kg",0,1e8,0); qty_value=num(body,"quantity",1,1e6,1); qty=int(qty_value)
        if qty!=qty_value: raise APIError(400,"La quantité doit être un nombre entier.")
        if kind=="bin" and cap<=0: raise APIError(400,"Capacité de benne positive requise.")
        if qty<1: raise APIError(400,"La quantité doit être positive.")
        state=body.get("state","available")
        if state not in ("available","unavailable","maintenance"): raise APIError(400,"État invalide.")
        start=dte(body["availability_start"],"availability_start") if body.get("availability_start") else None
        end=dte(body["availability_end"],"availability_end") if body.get("availability_end") else None
        if start and end and end<start: raise APIError(400,"Période de disponibilité invalide.")
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().create_resource(kind=kind,code=code,name=name,
                specialty=body.get("specialty", ""),plate=body.get("plate", ""),capacity_kg=cap,
                quantity=qty,state=state,availability_start=start,availability_end=end,
                notes=body.get("notes", ""),actor_id=user["id"])
            if result is None: raise APIError(409,"Code de ressource déjà utilisé.")
            return result
        with database.connect() as db:
            try: c=db.execute("""INSERT INTO resources(kind,code,name,specialty,plate,capacity_kg,quantity,state,availability_start,availability_end,notes)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                              (kind,code,name,body.get("specialty","")[:100],body.get("plate","")[:40],cap,qty,state,start,end,body.get("notes","")[:500]))
            except Exception: raise APIError(409,"Code de ressource déjà utilisé.")
            audit(db,user,"create","resource",c.lastrowid,kind)
            return {"id":c.lastrowid}
    if len(p)==3 and p[1]=="resources" and method=="PATCH":
        need(user,"logistics_manager","admin"); rid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            domain=BaseXDomainStore(); resource=domain.resource_by_id(rid)
            if not resource: raise APIError(404,"Ressource introuvable.")
            state=body.get("state",resource["state"])
            if state not in ("available","unavailable","maintenance"): raise APIError(400,"État invalide.")
            qty_value=num(body,"quantity",1,1e6,resource["quantity"]); qty=int(qty_value)
            cap=num(body,"capacity_kg",0,1e8,resource.get("capacity_kg",0))
            if qty!=qty_value: raise APIError(400,"La quantité doit être un nombre entier.")
            if qty<1: raise APIError(400,"La quantité doit être positive.")
            if resource["kind"]=="bin" and cap<=0: raise APIError(400,"Capacité de benne positive requise.")
            start=dte(body["availability_start"],"availability_start") if body.get("availability_start") else None if "availability_start" in body else resource.get("availability_start")
            end=dte(body["availability_end"],"availability_end") if body.get("availability_end") else None if "availability_end" in body else resource.get("availability_end")
            if start and end and end<start: raise APIError(400,"Période de disponibilité invalide.")
            result=domain.update_resource(rid,name=txt(body,"name",False,120) or resource["name"],
                specialty=body.get("specialty",resource.get("specialty", "")),plate=body.get("plate",resource.get("plate", "")),
                state=state,quantity=qty,capacity_kg=cap,availability_start=start,availability_end=end,
                notes=body.get("notes",resource.get("notes", "")),actor_id=user["id"])
            return result
        with database.connect() as db:
            r=db.execute("SELECT * FROM resources WHERE id=?",(rid,)).fetchone()
            if not r: raise APIError(404,"Ressource introuvable.")
            state=body.get("state",r["state"])
            if state not in ("available","unavailable","maintenance"): raise APIError(400,"État invalide.")
            kind=r["kind"]; qty_value=num(body,"quantity",1,1e6,r["quantity"]); qty=int(qty_value); cap=num(body,"capacity_kg",0,1e8,r["capacity_kg"])
            if qty!=qty_value: raise APIError(400,"La quantité doit être un nombre entier.")
            if qty<1: raise APIError(400,"La quantité doit être positive.")
            if kind=="bin" and cap<=0: raise APIError(400,"Capacité de benne positive requise.")
            start=(dte(body["availability_start"],"availability_start") if body["availability_start"] else None) if "availability_start" in body else r["availability_start"]
            end=(dte(body["availability_end"],"availability_end") if body["availability_end"] else None) if "availability_end" in body else r["availability_end"]
            if start and end and end<start: raise APIError(400,"Période de disponibilité invalide.")
            db.execute("""UPDATE resources SET name=?,specialty=?,plate=?,state=?,quantity=?,capacity_kg=?,
                          availability_start=?,availability_end=?,notes=? WHERE id=?""",
                       (txt(body,"name",False,120) or r["name"],body.get("specialty",r["specialty"])[:100],
                        body.get("plate",r["plate"])[:40],state,qty,cap,start,end,body.get("notes",r["notes"])[:500],rid))
            audit(db,user,"update","resource",rid,json.dumps({"state":state,"quantity":qty,"capacity_kg":cap}))
            return {"id":rid,"state":state}
    if len(p)==3 and p[1]=="resources" and method=="DELETE":
        need(user,"logistics_manager","admin"); rid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().delete_resource(rid,user["id"])
            if result=="missing": raise APIError(404,"Ressource introuvable.")
            if result=="linked": raise APIError(409,"Cette ressource est liée à une tournée ou à une réception et ne peut pas être supprimée.")
            return {"id":rid,"deleted":True}
        with database.connect() as db:
            r=db.execute("SELECT * FROM resources WHERE id=?",(rid,)).fetchone()
            if not r: raise APIError(404,"Ressource introuvable.")
            linked=db.execute("""SELECT 1 FROM assignments WHERE resource_id=?
                               UNION ALL SELECT 1 FROM deliveries WHERE bin_id=?
                               UNION ALL SELECT 1 FROM harvest_entries WHERE bin_id=? LIMIT 1""",(rid,rid,rid)).fetchone()
            if linked: raise APIError(409,"Cette ressource est liée à une tournée ou à une réception et ne peut pas être supprimée.")
            audit(db,user,"delete","resource",rid,r["code"])
            db.execute("DELETE FROM resource_blocks WHERE resource_id=?",(rid,))
            db.execute("DELETE FROM resources WHERE id=?",(rid,))
            return {"id":rid,"deleted":True}
    if path=="/api/calendar" and method=="GET":
        need(user,"logistics_manager","collection_manager","admin")
        if config.STORAGE_BACKEND == "basex": return BaseXDomainStore().calendar()
        with database.connect() as db:
            return {"assignments":rows(db.execute("""SELECT r.id resource_id,r.name,r.kind,t.id tour_id,t.scheduled_date,t.status,a.quantity
               FROM resources r LEFT JOIN assignments a ON a.resource_id=r.id LEFT JOIN tours t ON t.id=a.tour_id
               WHERE r.active=1 ORDER BY r.kind,r.name,t.scheduled_date""").fetchall()),
               "blocks":rows(db.execute("SELECT b.*,r.name resource_name FROM resource_blocks b JOIN resources r ON r.id=b.resource_id").fetchall())}
    if path=="/api/calendar/blocks" and method=="POST":
        need(user,"logistics_manager","admin"); rid=int(body.get("resource_id",0)); start=dte(body.get("start_date")); end=dte(body.get("end_date"))
        if end<start: raise APIError(400,"Période invalide.")
        if config.STORAGE_BACKEND == "basex":
            result=BaseXDomainStore().block_resource(resource_id=rid,start_date=start,end_date=end,
                reason=txt(body,"reason",True,500),actor_id=user["id"])
            if result.get("error")=="missing": raise APIError(404,"Ressource introuvable.")
            if result.get("error")=="assigned": raise APIError(409,"La ressource est déjà affectée à une tournée pendant cette période.")
            return result
        with database.connect() as db:
            if not db.execute("SELECT 1 FROM resources WHERE id=? AND active=1",(rid,)).fetchone():
                raise APIError(404,"Ressource introuvable.")
            assigned=db.execute("""SELECT t.id FROM assignments a JOIN tours t ON t.id=a.tour_id
                WHERE a.resource_id=? AND t.status NOT IN ('completed','cancelled')
                AND t.scheduled_date BETWEEN ? AND ? LIMIT 1""",(rid,start,end)).fetchone()
            if assigned: raise APIError(409,"La ressource est déjà affectée à une tournée pendant cette période.")
            c=db.execute("INSERT INTO resource_blocks(resource_id,start_date,end_date,reason) VALUES(?,?,?,?)",
                         (rid,start,end,txt(body,"reason",True,500)))
            return {"id":c.lastrowid}
    if path=="/api/deliveries" and method=="GET":
        need(user,"mill_manager","admin","collection_manager")
        if config.STORAGE_BACKEND == "basex": return BaseXDomainStore().deliveries()
        with database.connect() as db:
            return rows(db.execute("""SELECT d.*,r.code bin_code,r.name bin_name,t.scheduled_date FROM deliveries d
               JOIN resources r ON r.id=d.bin_id JOIN tours t ON t.id=d.tour_id ORDER BY d.created_at DESC""").fetchall())
    if path=="/api/deliveries/receive" and method=="PATCH":
        need(user,"mill_manager","admin"); did=int(body.get("id",0))
        if config.STORAGE_BACKEND == "basex":
            if not BaseXDomainStore().receive_delivery(did,user["id"]):
                raise APIError(409,"Benne inconnue ou déjà réceptionnée.")
            return {"id":did,"status":"received"}
        with database.connect() as db:
            c=db.execute("UPDATE deliveries SET status='received',arrived_at=CURRENT_TIMESTAMP,received_by=? WHERE id=? AND status='in_transit'",(user["id"],did))
            if not c.rowcount: raise APIError(409,"Benne inconnue ou déjà réceptionnée.")
        return {"id":did,"status":"received"}
    if path=="/api/deliveries/weight" and method=="PATCH":
        need(user,"mill_manager","admin"); did=int(body.get("id",0)); kg=num(body,"weight_kg",.1,1e8); quality=txt(body,"quality",limit=100)
        if config.STORAGE_BACKEND == "basex":
            if not BaseXDomainStore().weigh_delivery(did,weight_kg=kg,quality=quality,
                    notes=body.get("notes", ""),actor_id=user["id"]):
                raise APIError(409,"Confirmez d'abord la réception.")
            return {"id":did,"weight_kg":kg}
        with database.connect() as db:
            c=db.execute("UPDATE deliveries SET weight_kg=?,quality=?,notes=? WHERE id=? AND status='received'",
                         (kg,quality,body.get("notes","")[:500],did))
            if not c.rowcount: raise APIError(409,"Confirmez d'abord la réception.")
        return {"id":did,"weight_kg":kg}
    if path=="/api/capacities" and method=="GET":
        need(user,"mill_manager","collection_manager","admin")
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                items=[]
                for node in db.find("mills"):
                    try: identifier=int(node.get("id"))
                    except (TypeError,ValueError): identifier=None
                    items.append({"id":identifier,"mill_name":node.get("millName", ""),
                        "capacity_kg":float(node.get("capacityKg",0)),"period_start":node.get("periodStart"),
                        "period_end":node.get("periodEnd"),"source":node.get("source","xml")})
            return sorted(items,key=lambda item:item.get("period_start", ""),reverse=True)
        with database.connect() as db: return rows(db.execute("SELECT * FROM mill_capacities ORDER BY period_start DESC").fetchall())
    if path=="/api/capacities" and method=="POST":
        need(user,"mill_manager","admin"); name=txt(body,"mill_name",limit=140); kg=num(body,"capacity_kg",0,1e8)
        a=dte(body.get("period_start")); z=dte(body.get("period_end"))
        if z<a: raise APIError(400,"Période invalide.")
        if config.STORAGE_BACKEND == "basex":
            node=ET.Element("millCapacity",{"millName":name,"capacityKg":str(kg),
                "periodStart":a,"periodEnd":z,"source":"manual"})
            with BaseXDB() as db: identifier=db.put_next_id("mills",node)
            security.audit(user["id"],"create","mill_capacity",identifier,name)
            return {"id":identifier}
        with database.connect() as db:
            c=db.execute("INSERT INTO mill_capacities(mill_name,capacity_kg,period_start,period_end) VALUES(?,?,?,?)",(name,kg,a,z))
            return {"id":c.lastrowid}
    if path=="/api/notifications" and method=="GET":
        need(user)
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            try: days=max(1,int(float(store.setting("notification_retention_days","365"))))
            except (TypeError,ValueError): days=365
            return store.notifications_for_user(user["id"],100,days)
        with database.connect() as db:
            setting=db.execute("SELECT value FROM settings WHERE key='notification_retention_days'").fetchone()
            try: days=max(1,int(float(setting["value"]))) if setting else 365
            except (TypeError,ValueError): days=365
            db.execute("DELETE FROM notifications WHERE created_at<datetime('now',?)",(f"-{days} days",))
            return rows(db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC,id DESC LIMIT 100",(user["id"],)).fetchall())
    if path=="/api/notifications/read" and method=="PATCH":
        need(user); nid=int(body.get("id",0))
        if config.STORAGE_BACKEND == "basex":
            if not BaseXIdentityStore().mark_notification_read(nid,user["id"]):
                raise APIError(404,"Notification introuvable.")
            return {"id":nid,"read":True}
        with database.connect() as db:
            c=db.execute("UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?",(nid,user["id"]))
            if not c.rowcount: raise APIError(404,"Notification introuvable.")
        return {"id":nid,"read":True}
    if path=="/api/performance" and method=="GET":
        need(user,"collection_manager","admin")
        period=query.get("period",["season"])[0]
        if config.STORAGE_BACKEND == "basex":
            try: return BaseXDomainStore().performance_metrics(period)
            except ValueError as exc: raise APIError(400,str(exc)) from exc
        with database.connect() as db: return performance_metrics(db,period)
    if path=="/api/dashboard" and method=="GET":
        need(user)
        if config.STORAGE_BACKEND == "basex": return BaseXDomainStore().dashboard(user)
        with database.connect() as db:
            own=" AND owner_id=?" if user["role"]=="farmer" else ""
            arg=(user["id"],) if own else ()
            return {"orchards":db.execute("SELECT COUNT(*) FROM orchards WHERE 1=1"+own,arg).fetchone()[0],
                    "open_harvests":db.execute("SELECT COUNT(*) FROM harvest_requests WHERE status IN ('pending_review','approved','scheduled')"+own,arg).fetchone()[0],
                    "open_alerts":db.execute("SELECT COUNT(*) FROM alerts WHERE status<>'treated'"+own,arg).fetchone()[0],
                    "completed_harvests":db.execute("SELECT COUNT(*) FROM harvest_requests WHERE status='completed'"+own,arg).fetchone()[0],
                    "unread_notifications":db.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL",(user["id"],)).fetchone()[0],
                    "active_tours":db.execute("SELECT COUNT(*) FROM tours WHERE status IN ('planned','in_progress')").fetchone()[0],
                    "deliveries":db.execute("SELECT COUNT(*) FROM deliveries WHERE status='in_transit'").fetchone()[0]}
    if path=="/api/users" and method=="GET":
        need(user,"admin")
        if config.STORAGE_BACKEND == "basex":
            visible=({key:item[key] for key in ("id","name","email","role","active","created_at")
                     if key in item} for item in BaseXIdentityStore().users())
            return list(visible)
        with database.connect() as db: return rows(db.execute("SELECT id,name,email,role,active,created_at FROM users ORDER BY name").fetchall())
    if path=="/api/users" and method=="POST":
        need(user,"admin"); name=txt(body,"name",limit=140); email=txt(body,"email",limit=254).lower()
        role=body.get("role"); pw=txt(body,"password",limit=200)
        if role not in security.ROLES or len(pw)<12: raise APIError(400,"Profil invalide ou mot de passe de 12 caractères minimum.")
        digest,salt=security.password_record(pw)
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            if store.user_by_email(email): raise APIError(409,"E-mail déjà utilisé.")
            created=store.create_user(name=name,email=email,password_hash=digest,salt=salt,role=role)
            security.audit(user["id"],"create","user",created["id"],role)
            store.notify_user(created["id"],"Compte créé","Votre compte OliveConnect est actif. Connectez-vous avec l'adresse et le mot de passe communiqués par l'administrateur.","/login")
            return {"id":created["id"],"name":name,"email":email,"role":role}
        with database.connect() as db:
            try: c=db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",(name,email,digest,salt,role))
            except Exception: raise APIError(409,"E-mail déjà utilisé.")
            audit(db,user,"create","user",c.lastrowid,role)
            notify(db,c.lastrowid,"Compte créé","Votre compte OliveConnect est actif. Connectez-vous avec l'adresse et le mot de passe communiqués par l'administrateur.","/login")
            return {"id":c.lastrowid,"name":name,"email":email,"role":role}
    if len(p)==3 and p[1]=="users" and method=="PATCH":
        need(user,"admin"); uid=int(p[2])
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            target=store.user_by_id(uid)
            if not target: raise APIError(404,"Compte introuvable.")
            role=body.get("role",target["role"])
            if role not in security.ROLES: raise APIError(400,"Profil invalide.")
            active_value=body.get("active",target["active"])
            if isinstance(active_value,str): active=active_value.strip().lower() in ("true","1","yes","on")
            else: active=bool(active_value)
            if uid==user["id"] and (role!=target["role"] or active!=bool(target["active"])):
                raise APIError(409,"Pour modifier votre propre accès, un autre administrateur doit intervenir.")
            if target["role"]=="admin" and target["active"] and (role!="admin" or not active):
                remaining=sum(1 for item in store.users()
                              if item["id"]!=uid and item["role"]=="admin" and item["active"])
                if not remaining: raise APIError(409,"Conservez au moins un compte administrateur actif.")
            target["role"],target["active"]=role,active
            store.save_user(target)
            store.delete_sessions_for_user(uid)
            security.audit(user["id"],"update","user",uid,json.dumps({"role":role,"active":active}))
            return {"id":uid,"role":role,"active":active}
        with database.connect() as db:
            target=db.execute("SELECT id,name,email,role,active FROM users WHERE id=?",(uid,)).fetchone()
            if not target: raise APIError(404,"Compte introuvable.")
            role=body.get("role",target["role"])
            if role not in security.ROLES: raise APIError(400,"Profil invalide.")
            active_value=body.get("active",bool(target["active"]))
            if isinstance(active_value,str): active=active_value.strip().lower() in ("true","1","yes","on")
            else: active=bool(active_value)
            if uid==user["id"] and (role!=target["role"] or active!=bool(target["active"])):
                raise APIError(409,"Pour modifier votre propre accès, un autre administrateur doit intervenir.")
            if target["role"]=="admin" and target["active"] and (role!="admin" or not active):
                remaining=db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND id<>?",(uid,)).fetchone()[0]
                if not remaining: raise APIError(409,"Conservez au moins un compte administrateur actif.")
            db.execute("UPDATE users SET role=?,active=? WHERE id=?",(role,int(active),uid))
            db.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
            audit(db,user,"update","user",uid,json.dumps({"role":role,"active":active}))
            return {"id":uid,"role":role,"active":active}
    if path=="/api/registration-requests" and method=="GET":
        need(user,"admin")
        if config.STORAGE_BACKEND == "basex":
            return BaseXIdentityStore().registration_requests()
        with database.connect() as db: return rows(db.execute("SELECT * FROM registration_requests ORDER BY created_at DESC").fetchall())
    if path=="/api/registration-requests/review" and method=="PATCH":
        need(user,"admin"); rid=int(body.get("id",0)); decision=body.get("decision")
        if decision not in ("approved","rejected"): raise APIError(400,"Décision invalide.")
        if config.STORAGE_BACKEND == "basex":
            store=BaseXIdentityStore()
            request=store.registration_request(rid)
            if not request or request.get("status")!="pending": raise APIError(404,"Demande introuvable.")
            role=request["role"] if request["role"] in security.ROLES and request["role"]!="admin" else "farmer"
            if decision=="approved":
                password=txt(body,"password",limit=200)
                if len(password)<12: raise APIError(400,"Mot de passe de 12 caractères minimum.")
                if store.user_by_email(request["email"]): raise APIError(409,"Cette adresse dispose déjà d'un compte actif.")
                digest,salt=security.password_record(password)
                account=store.create_user(name=request["name"],email=request["email"],
                    password_hash=digest,salt=salt,role=role)
                store.notify_user(account["id"],"Inscription validée",
                    f"Votre compte {security.ROLES[role]} est activé. Vous pouvez maintenant vous connecter.","/login")
            request.update({"status":decision,"reviewed_by":user["id"],
                            "reviewed_at":datetime.now(timezone.utc).isoformat(),
                            "note":str(body.get("note",""))[:800]})
            store.save_registration_request(request)
            security.audit(user["id"],"review-registration","registration_request",rid,decision)
            return {"id":rid,"status":decision,"role":role,"active":decision=="approved"}
        with database.connect() as db:
            r=db.execute("SELECT * FROM registration_requests WHERE id=? AND status='pending'",(rid,)).fetchone()
            if not r: raise APIError(404,"Demande introuvable.")
            if decision=="approved":
                pw=txt(body,"password",limit=200)
                if len(pw)<12: raise APIError(400,"Mot de passe de 12 caractères minimum.")
                if db.execute("SELECT 1 FROM users WHERE lower(email)=lower(?)",(r["email"],)).fetchone():
                    raise APIError(409,"Cette adresse dispose déjà d'un compte actif.")
                digest,salt=security.password_record(pw)
                role=r["role"] if r["role"] in security.ROLES and r["role"]!="admin" else "farmer"
                cur=db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",(r["name"],r["email"],digest,salt,role))
                notify(db,cur.lastrowid,"Inscription validée",f"Votre compte {security.ROLES[role]} est activé. Vous pouvez maintenant vous connecter.","/login")
            audit(db,user,"review-registration","registration_request",rid,decision)
            db.execute("UPDATE registration_requests SET status=?,reviewed_by=?,reviewed_at=?,note=? WHERE id=?",
                       (decision,user["id"],datetime.now(timezone.utc).isoformat(),body.get("note","")[:800],rid))
            return {"id":rid,"status":decision,"role":r["role"] if r["role"] in security.ROLES else "farmer","active":decision=="approved"}
    if path=="/api/settings" and method=="GET":
        need(user,"admin")
        if config.STORAGE_BACKEND == "basex": return BaseXIdentityStore().settings()
        with database.connect() as db: return {r["key"]:r["value"] for r in db.execute("SELECT key,value FROM settings")}
    if path=="/api/settings" and method in ("PUT","PATCH"):
        need(user,"admin"); allowed={"maturity_threshold","max_login_attempts","login_lock_minutes","notification_retention_days","import_frequency_minutes","alert_types"}; vals=body.get("settings",{})
        if not isinstance(vals,dict) or not vals: raise APIError(400,"Indiquez au moins un paramètre à enregistrer.")
        unknown=set(vals)-allowed
        if unknown: raise APIError(400,"Paramètre non reconnu : "+", ".join(sorted(unknown)))
        if config.STORAGE_BACKEND == "basex":
            normalized={}
            for key,value in vals.items():
                if key=="alert_types":
                    choices=("maturité optimale","pluie","ravageurs","autre")
                    types=value if isinstance(value,list) else [value]
                    types=list(dict.fromkeys(str(item).strip() for item in types if str(item).strip()))
                    if not types or any(item not in choices for item in types):
                        raise APIError(400,"Choisissez un ou plusieurs types d'alerte valides.")
                    normalized[key]=json.dumps(types,ensure_ascii=False)
                    continue
                try: number=float(value)
                except (TypeError,ValueError): raise APIError(400,f"Paramètre invalide : {key}.")
                if key=="maturity_threshold" and not 0<=number<=1 or key!="maturity_threshold" and number<1:
                    raise APIError(400,f"Valeur invalide : {key}.")
                if key!="maturity_threshold" and not number.is_integer():
                    raise APIError(400,f"Le paramètre {key} doit être un entier.")
                normalized[key]=str(value)
            result=BaseXIdentityStore().update_settings(normalized,user["id"])
            security.audit(user["id"],"configure","settings",None,json.dumps(vals))
            return result
        with database.connect() as db:
            for k,v in vals.items():
                if k=="alert_types":
                    choices=("maturité optimale","pluie","ravageurs","autre")
                    types=v if isinstance(v,list) else [v]
                    types=list(dict.fromkeys(str(x).strip() for x in types if str(x).strip()))
                    if not types or any(x not in choices for x in types): raise APIError(400,"Choisissez un ou plusieurs types d'alerte valides.")
                    value=json.dumps(types,ensure_ascii=False)
                    db.execute("""INSERT INTO settings(key,value,updated_by) VALUES(?,?,?) ON CONFLICT(key)
                                  DO UPDATE SET value=excluded.value,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",
                               (k,value,user["id"]))
                    continue
                try: n=float(v)
                except: raise APIError(400,f"Paramètre invalide : {k}.")
                if k=="maturity_threshold" and not 0<=n<=1 or k!="maturity_threshold" and n<1: raise APIError(400,f"Valeur invalide : {k}.")
                if k!="maturity_threshold" and not n.is_integer(): raise APIError(400,f"Le paramètre {k} doit être un entier.")
                db.execute("""INSERT INTO settings(key,value,updated_by) VALUES(?,?,?) ON CONFLICT(key)
                              DO UPDATE SET value=excluded.value,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",(k,str(v),user["id"]))
            audit(db,user,"configure","settings",None,json.dumps(vals))
            return {r["key"]:r["value"] for r in db.execute("SELECT key,value FROM settings")}
    if path=="/api/xml/validate" and method=="POST":
        need(user,"admin","collection_manager"); kind=txt(body,"kind",limit=40); xml=txt(body,"xml",limit=2_000_000)
        try:
            objet=xml_service.deserialiser(kind,xml); root=objet.to_xml()
            if config.STORAGE_BACKEND == "basex":
                BaseXIdentityStore().log_xml_exchange(direction="validation",kind=kind,filename=body.get("filename",""),
                    status="success",message="Conforme au XSD.",actor_id=user["id"],payload=xml)
            else:
                with database.connect() as db: db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('validation',?,?, 'success','Conforme au XSD.',?)",(kind,body.get("filename",""),user["id"]))
            return {"valid":True,"root":root.tag}
        except ValueError as e:
            if config.STORAGE_BACKEND == "basex":
                BaseXIdentityStore().log_xml_exchange(direction="validation",kind=kind,filename=body.get("filename",""),
                    status="rejected",message=str(e)[:1000],actor_id=user["id"],payload=xml)
            else:
                with database.connect() as db: db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('validation',?,?,'rejected',?,?)",(kind,body.get("filename",""),str(e)[:1000],user["id"]))
            raise APIError(422,str(e))
    if path=="/api/xml/import" and method=="POST":
        need(user,"admin"); kind=txt(body,"kind",limit=40); xml=txt(body,"xml",limit=2_000_000)
        retry_of=body.get("_retry_of")
        if retry_of is not None:
            try: retry_of=int(retry_of)
            except (TypeError,ValueError): raise APIError(400,"Référence de reprise invalide.")
        filename=txt(body,"filename",False,255)
        try: root=xml_service.deserialiser(kind,xml).to_xml()
        except ValueError as e:
            log_xml_import_failure(kind,filename,str(e),user,xml,retry_of)
            raise APIError(422,str(e))
        if config.STORAGE_BACKEND == "basex":
            try:
                count=import_xml_basex(kind,root)
            except APIError as exc:
                log_xml_import_failure(kind,filename,str(exc),user,xml,retry_of)
                raise
            except (ValueError,TypeError,KeyError,OverflowError) as exc:
                message="Import XML rejeté : "+str(exc)
                log_xml_import_failure(kind,filename,message,user,xml,retry_of)
                raise APIError(400,message) from exc
            BaseXIdentityStore().log_xml_exchange(direction="import",kind=kind,filename=filename,
                status="success",message=f"{count} lignes importées.",actor_id=user["id"],payload=xml,retry_of=retry_of)
            return {"imported":count,"kind":kind}
        count=0
        with xml_import_transaction(kind,filename,user,xml,retry_of) as db:
            if kind=="references":
                for v in root.findall("./varieties/variety"):
                    db.execute("INSERT INTO olive_varieties(name,optimal_maturity) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET optimal_maturity=excluded.optimal_maturity",
                               (txt({"name":v.get("name")},"name",limit=100),float(v.get("optimalMaturity"))))
                    count+=1
                for n in root.findall("./orchards/orchard"):
                    owner=db.execute("SELECT id FROM users WHERE lower(email)=?",((n.get("ownerEmail") or "").lower(),)).fetchone()
                    if not owner: raise APIError(400,"E-mail propriétaire XML inconnu.")
                    values=(float(n.get("latitude")),float(n.get("longitude")),float(n.get("areaHa")),n.get("variety"),int(n.get("treeCount","0")),int(n.get("publiclyVisible","false").lower()=="true"),n.get("status","available"))
                    existing=db.execute("SELECT id FROM orchards WHERE owner_id=? AND lower(name)=lower(?)",(owner["id"],n.get("name"))).fetchone()
                    if existing:
                        oid=existing["id"]
                        db.execute("UPDATE orchards SET latitude=?,longitude=?,area_ha=?,variety=?,tree_count=?,publicly_visible=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",values+(oid,))
                    else:
                        cur=db.execute("INSERT INTO orchards(owner_id,name,latitude,longitude,area_ha,variety,tree_count,publicly_visible,status) VALUES(?,?,?,?,?,?,?,?,?)",
                            (owner["id"],n.get("name"))+values)
                        oid=cur.lastrowid
                    plots=n.findall("./plots/plot")
                    if not plots:
                        plots=[None]
                    plot_area=0
                    for index,plot in enumerate(plots,1):
                        code=(plot.get("number") if plot is not None else "P1") or f"P{index}"
                        area=float(plot.get("areaHa")) if plot is not None else values[2]
                        variety=plot.get("variety") if plot is not None else values[3]
                        trees=int(plot.get("treeCount","0")) if plot is not None else values[4]
                        boundary=None
                        if plot is not None:
                            points=plot.findall("./boundary/point")
                            if points: boundary=json.dumps([[round(float(point.get("latitude")),7),round(float(point.get("longitude")),7)] for point in points],separators=(",",":"))
                        plot_area+=area
                        db.execute("INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count,geometry_json) VALUES(?,?,?,?,?,?) ON CONFLICT(orchard_id,code) DO UPDATE SET area_ha=excluded.area_ha,variety=excluded.variety,tree_count=excluded.tree_count,geometry_json=COALESCE(excluded.geometry_json,plots.geometry_json)",
                                   (oid,code,area,variety,trees,boundary))
                    if plot_area>values[2]+0.0001: raise APIError(400,"La surface des parcelles dépasse celle du verger.")
                    # Return the number of top-level orchard reference records; plots are nested details.
                    count+=1
                for n in root.findall("./resources/*"):
                    db.execute("""INSERT INTO resources(kind,code,name,specialty,plate,capacity_kg,quantity,state,active,availability_start,availability_end,notes)
                                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET kind=excluded.kind,name=excluded.name,
                                  specialty=excluded.specialty,plate=excluded.plate,capacity_kg=excluded.capacity_kg,quantity=excluded.quantity,
                                  state=excluded.state,active=excluded.active,availability_start=excluded.availability_start,
                                  availability_end=excluded.availability_end,notes=excluded.notes""",
                               (n.tag,n.get("code"),n.get("name"),n.get("specialty","")[:100],n.get("plate","")[:40],float(n.get("capacityKg","0")),int(n.get("quantity","1")),n.get("state","available"),int(n.get("active","true").lower() in ("true","1")),n.get("availabilityStart"),n.get("availabilityEnd"),n.get("notes","")[:500]))
                    count+=1
                for n in root.findall("./mills/mill"):
                    if n.get("periodEnd")<n.get("periodStart"): raise APIError(400,"Période de capacité du pressoir invalide.")
                    inserted=db.execute("""INSERT INTO mill_capacities(mill_name,capacity_kg,period_start,period_end,source)
                                            SELECT ?,?,?,?,'xml' WHERE NOT EXISTS (
                                              SELECT 1 FROM mill_capacities WHERE mill_name=? AND capacity_kg=?
                                              AND period_start=? AND period_end=?)""",
                                        (n.get("name"),float(n.get("capacityKg")),n.get("periodStart"),n.get("periodEnd"),
                                         n.get("name"),float(n.get("capacityKg")),n.get("periodStart"),n.get("periodEnd")))
                    count+=inserted.rowcount
            elif kind in ("weather","maturity"):
                for n in root.findall("./measurement"):
                    if n.get("orchardRef"):
                        o=db.execute("SELECT id FROM orchards WHERE id=?",(int(n.get("orchardRef")),)).fetchone()
                    else:
                        o=db.execute("SELECT id FROM orchards WHERE lower(name)=lower(?)",(n.get("orchard"),)).fetchone()
                    if not o: raise APIError(400,"Verger XML inconnu; utilisez orchardRef ou son nom exact.")
                    if kind=="maturity":
                        score=float(n.get("score")); db.execute("INSERT INTO maturity_measurements(orchard_id,score,observed_at,source) VALUES(?,?,?,'xml')",(o["id"],score,n.get("observedAt")))
                        db.execute("UPDATE orchards SET maturity_score=? WHERE id=?",(score,o["id"]))
                    else:
                        db.execute("INSERT INTO weather_measurements(orchard_id,rain_mm,temperature_c,observed_at,source) VALUES(?,?,?,?,'xml')",(o["id"],float(n.get("rainMm")),float(n.get("temperatureC")),n.get("observedAt")))
                    count+=1
            elif kind=="capacity":
                for n in root.findall("./capacity"):
                    if n.get("periodEnd")<n.get("periodStart"): raise APIError(400,"Période de capacité invalide.")
                    db.execute("INSERT INTO mill_capacities(mill_name,capacity_kg,period_start,period_end,source) VALUES(?,?,?,?, 'xml')",
                        (n.get("mill"),float(n.get("capacityKg")),n.get("periodStart"),n.get("periodEnd"))); count+=1
            elif kind=="tour":
                for tour in root.findall("./tours/tour"):
                    harvest_refs=[int(x.get("ref")) for x in tour.findall("./harvestRef")]
                    assignments=tour.findall("./assignment")
                    harvest_rows=[]
                    for hid in harvest_refs:
                        row=db.execute("SELECT id FROM harvest_requests WHERE id=?",(hid,)).fetchone()
                        if not row: raise APIError(400,f"La récolte {hid} n'existe pas dans la base.")
                        harvest_rows.append(hid)
                    resource_rows=[]
                    for assignment in assignments:
                        resource=db.execute("SELECT id FROM resources WHERE code=?",(assignment.get("resourceRef"),)).fetchone()
                        if not resource: raise APIError(400,f"La ressource {assignment.get('resourceRef')} n'existe pas dans la base.")
                        resource_rows.append((resource["id"],int(assignment.get("quantity","1"))))
                    existing=db.execute("SELECT id FROM tours WHERE id=?",(int(tour.get("id")),)).fetchone()
                    if existing:
                        tid=existing["id"]
                        db.execute("UPDATE tours SET scheduled_date=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                                   (tour.get("scheduledDate"),tour.get("status"),tid))
                        db.execute("DELETE FROM assignments WHERE tour_id=?",(tid,))
                        db.execute("DELETE FROM tour_harvests WHERE tour_id=?",(tid,))
                    else:
                        cur=db.execute("INSERT INTO tours(id,scheduled_date,lead_user_id,manager_id,status,notes) VALUES(?,?,?,?,?,'Import XML')",
                                       (int(tour.get("id")),tour.get("scheduledDate"),None,user["id"],tour.get("status")))
                        tid=cur.lastrowid
                    for hid in harvest_rows:
                        db.execute("INSERT INTO tour_harvests(tour_id,harvest_id) VALUES(?,?)",(tid,hid))
                    for rid,quantity in resource_rows:
                        db.execute("INSERT INTO assignments(tour_id,resource_id,quantity) VALUES(?,?,?)",(tid,rid,quantity))
                    count+=1
            elif kind=="harvest":
                orchard_id=int(root.get("orchardRef")); parent_orchard=db.execute("SELECT id,owner_id FROM orchards WHERE id=?",(orchard_id,)).fetchone()
                if not parent_orchard: raise APIError(400,f"Ligne 1 : le verger orchardRef={orchard_id} n'existe pas dans la base.")
                hid=int(root.get("id")); existing=db.execute("SELECT orchard_id FROM harvest_requests WHERE id=?",(hid,)).fetchone()
                if existing and int(existing["orchard_id"])!=orchard_id: raise APIError(400,"La récolte existe déjà pour un autre verger.")
                values=(root.get("type"),root.get("desiredDate"),float(root.get("estimatedKg")),root.get("status"))
                if existing:
                    db.execute("UPDATE harvest_requests SET harvest_type=?,desired_date=?,estimated_kg=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",values+(hid,))
                else:
                    db.execute("INSERT INTO harvest_requests(id,orchard_id,owner_id,harvest_type,desired_date,estimated_kg,status) VALUES(?,?,?,?,?,?,?)",
                               (hid,orchard_id,parent_orchard["owner_id"])+values)
                count=1
            elif kind=="alert":
                orchard_id=int(root.get("orchardRef")); parent_orchard=db.execute("SELECT id,owner_id FROM orchards WHERE id=?",(orchard_id,)).fetchone()
                if not parent_orchard: raise APIError(400,f"Ligne 1 : le verger orchardRef={orchard_id} n'existe pas dans la base.")
                aid=int(root.get("id")); existing=db.execute("SELECT orchard_id FROM alerts WHERE id=?",(aid,)).fetchone()
                if existing and int(existing["orchard_id"])!=orchard_id: raise APIError(400,"L'alerte existe déjà pour un autre verger.")
                values=(root.get("type"),root.get("description"),float(root.get("latitude")),float(root.get("longitude")),root.get("status"))
                if existing:
                    db.execute("UPDATE alerts SET alert_type=?,description=?,latitude=?,longitude=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",values+(aid,))
                else:
                    db.execute("INSERT INTO alerts(id,orchard_id,owner_id,alert_type,description,latitude,longitude,status) VALUES(?,?,?,?,?,?,?,?)",
                               (aid,orchard_id,parent_orchard["owner_id"])+values)
                count=1
            else: raise APIError(400,"Import non disponible pour ce XML.")
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,retry_of) VALUES('import',?,?, 'success',?,?,?)",
                       (kind,filename,f"{count} lignes importées.",user["id"],retry_of))
            return {"imported":count,"kind":kind}
    sync_kinds={"/api/xml/sync/weather":"weather","/api/xml/sync/maturity":"maturity","/api/xml/sync/mill-capacity":"capacity"}
    if path in sync_kinds and method=="POST":
        need(user,"admin"); kind=sync_kinds[path]
        if kind=="capacity": xml=simulators.PressoirSimule.generer_xml()
        else:
            if config.STORAGE_BACKEND == "basex":
                vergers=[{"id": identifier} for identifier in BaseXDomainStore().orchard_ids()]
            else:
                with database.connect() as db: vergers=db.execute("SELECT id FROM orchards ORDER BY id").fetchall()
            maker=simulators.StationMeteoSimulee if kind=="weather" else simulators.CapteurMaturiteSimule
            xml=maker.generer_xml(vergers)
        xml_service.validate_xml(kind,xml)
        imported=handle("POST","/api/xml/import",query,{"kind":kind,"xml":xml,"filename":"simulation.xml"},headers,user,token)
        if config.STORAGE_BACKEND == "basex":
            BaseXIdentityStore().log_xml_exchange(direction="sync",kind=kind,filename="simulation.xml",
                status="success",message=f"{imported['imported']} mesure(s) synchronisée(s).",
                actor_id=user["id"],payload=xml)
        else:
            with database.connect() as db:
                db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,payload) VALUES('sync',?,'simulation.xml','success',?,?,?)",
                           (kind,f"{imported['imported']} mesure(s) synchronisée(s).",user["id"],xml))
        return {"imported":imported["imported"],"kind":kind,"xml":xml}
    if path=="/api/xml/export/tours" and method=="POST":
        need(user,"collection_manager","logistics_manager","admin")
        if config.STORAGE_BACKEND == "basex":
            tour_records=BaseXDomainStore().tours_for_user(user)
            exportable=[tour for tour in tour_records if tour.get("assignments")]
            with BaseXDB() as db:
                harvest_nodes={int(node.get("id")):node for node in db.find("harvests")}
                orchards={int(node.get("id")):node for node in db.find("orchards")}
                resources={node.get("code"):node for node in db.find("resources")}
                users={int(node.get("id")):node for node in db.find("users")}
            root=xml_service.etree.Element("tourPlan",{"generatedAt":datetime.now(timezone.utc).isoformat()})
            orchards_el=xml_service.etree.SubElement(root,"orchards")
            harvests_el=xml_service.etree.SubElement(root,"harvests")
            resources_el=xml_service.etree.SubElement(root,"resources")
            tours_el=xml_service.etree.SubElement(root,"tours")
            orchard_xml={}; harvest_xml={}; resource_xml={}
            for tour in exportable:
                refs=[]
                for hid in tour.get("harvest_ids",[]):
                    harvest=harvest_nodes.get(int(hid))
                    if harvest is None: continue
                    oid=int(harvest.get("orchardId")); orchard_node=orchards.get(oid)
                    owner=users.get(int(orchard_node.get("ownerId"))) if orchard_node is not None else None
                    if orchard_node is None or owner is None:
                        raise APIError(400,f"La récolte {hid} référence un verger ou propriétaire absent.")
                    if oid not in orchard_xml:
                        orchard_xml[oid]={"attrs":{"id":str(oid),"name":orchard_node.get("name",""),"ownerEmail":owner.get("email",""),
                        "latitude":orchard_node.get("latitude","0"),"longitude":orchard_node.get("longitude","0"),
                        "areaHa":orchard_node.get("areaHa","0"),"variety":orchard_node.get("variety",""),
                        "treeCount":orchard_node.get("treeCount","0"),"status":orchard_node.get("status","available"),
                        "publiclyVisible":orchard_node.get("publiclyVisible","false")},
                        "plots":[xml_service.etree.fromstring(xml_service.etree.tostring(plot))
                                 for plot in orchard_node.findall("./plots/plot")]}
                    harvest_xml.setdefault(int(hid),{"id":str(hid),"orchardRef":str(oid),
                        "type":harvest.get("harvestType","planned"),"status":harvest.get("status","pending_review"),
                        "desiredDate":harvest.get("desiredDate",""),"estimatedKg":harvest.get("estimatedKg","1"),
                        "createdAt":harvest.get("createdAt",datetime.now(timezone.utc).isoformat())})
                    refs.append(int(hid))
                if not refs: continue
                attrs={"id":str(tour["id"]),"scheduledDate":tour.get("scheduled_date",""),"status":tour.get("status","planned")}
                lead=users.get(tour.get("lead_user_id"))
                if lead is not None: attrs["leadUser"]=lead.get("email","")
                element=xml_service.etree.SubElement(tours_el,"tour",attrs)
                for hid in refs: xml_service.etree.SubElement(element,"harvestRef",{"ref":str(hid)})
                for assignment in tour.get("assignments",[]):
                    code=assignment.get("resource_ref") or assignment.get("resourceRef")
                    resource=resources.get(code)
                    if resource is None: raise APIError(400,f"Ressource {code} affectée introuvable.")
                    if resource.tag=="bin" and float(resource.get("capacityKg",0) or 0)<=0:
                        raise APIError(400,f"La benne {code} n'a pas de capacité : export impossible.")
                    resource_xml.setdefault(code,(resource.tag,{key:value for key,value in resource.attrib.items()
                        if key in ("code","name","quantity","state","active","specialty","plate","capacityKg","availabilityStart","availabilityEnd","notes")}))
                    xml_service.etree.SubElement(element,"assignment",{"resourceRef":code,
                        "quantity":str(assignment.get("quantity",1))})
            for record in orchard_xml.values():
                orchard_element=xml_service.etree.SubElement(orchards_el,"orchard",record["attrs"])
                plots_element=xml_service.etree.SubElement(orchard_element,"plots")
                for plot in record["plots"]:
                    plots_element.append(plot)
            for attrs in harvest_xml.values(): xml_service.etree.SubElement(harvests_el,"harvest",attrs)
            for _code,(tag,attrs) in resource_xml.items(): xml_service.etree.SubElement(resources_el,tag,attrs)
            try: xml=xml_service.serialiser(models.XMLObject.from_xml(root),"tour")
            except ValueError as exc: raise APIError(500,"Export XML non conforme au XSD : "+str(exc)) from exc
            skipped=len(tour_records)-len(exportable)
            message=f"{len(exportable)} tournée(s) exportée(s); {skipped} tournée(s) sans affectation non exportée(s)."
            BaseXIdentityStore().log_xml_exchange(direction="export",kind="tour",filename="tournees-export.xml",
                status="success",message=message,actor_id=user["id"])
            security.audit(user["id"],"export","tour",None,message)
            return {"filename":"tournees-export.xml","xml":xml,"message":message}
        with database.connect() as db:
            root=xml_service.etree.Element("tourPlan",{"generatedAt":datetime.now(timezone.utc).isoformat()})
            orchards_el=xml_service.etree.SubElement(root,"orchards")
            harvests_el=xml_service.etree.SubElement(root,"harvests")
            resources_el=xml_service.etree.SubElement(root,"resources")
            tours_el=xml_service.etree.SubElement(root,"tours")
            tour_rows=db.execute("SELECT t.* FROM tours t WHERE EXISTS(SELECT 1 FROM assignments a WHERE a.tour_id=t.id) ORDER BY t.scheduled_date,t.id").fetchall()
            total=db.execute("SELECT COUNT(*) FROM tours").fetchone()[0]
            skipped=total-len(tour_rows); orchards={}; harvest_xml_by_id={}; resources={}
            for t in tour_rows:
                refs=[]
                harvest_db_rows=db.execute("SELECT h.*,o.id oid,o.name orchard_name,o.owner_id,o.latitude,o.longitude,o.area_ha,o.variety,o.tree_count,o.status orchard_status,o.publicly_visible,u.email FROM tour_harvests th JOIN harvest_requests h ON h.id=th.harvest_id JOIN orchards o ON o.id=h.orchard_id JOIN users u ON u.id=o.owner_id WHERE th.tour_id=?",(t["id"],)).fetchall()
                for h in harvest_db_rows:
                    oid=int(h["oid"]); hid=int(h["id"]); refs.append(hid)
                    if oid not in orchards:
                        plot_rows=db.execute("SELECT code,area_ha,variety,tree_count,geometry_json FROM plots WHERE orchard_id=? ORDER BY id",(oid,)).fetchall()
                        plots=[]
                        for plot_row in plot_rows:
                            plot=xml_service.etree.Element("plot",{"number":plot_row["code"],"areaHa":str(plot_row["area_ha"]),
                                "variety":plot_row["variety"],"treeCount":str(plot_row["tree_count"])})
                            if plot_row["geometry_json"]:
                                boundary=xml_service.etree.SubElement(plot,"boundary")
                                for latitude,longitude in json.loads(plot_row["geometry_json"]):
                                    xml_service.etree.SubElement(boundary,"point",{"latitude":str(latitude),"longitude":str(longitude)})
                            plots.append(plot)
                        orchards[oid]={"attrs":{"id":str(oid),"name":h["orchard_name"],"ownerEmail":h["email"],"latitude":str(h["latitude"]),"longitude":str(h["longitude"]),"areaHa":str(h["area_ha"]),"variety":h["variety"],"treeCount":str(h["tree_count"]),"status":h["orchard_status"],"publiclyVisible":"true" if h["publicly_visible"] else "false"},"plots":plots}
                    harvest_xml_by_id.setdefault(hid,{"id":str(hid),"orchardRef":str(oid),"type":h["harvest_type"],"status":h["status"],"desiredDate":h["desired_date"],"estimatedKg":str(h["estimated_kg"]),"createdAt":h["created_at"].replace(" ","T")+"Z"})
                if not refs: continue
                lead=db.execute("SELECT email FROM users WHERE id=?",(t["lead_user_id"],)).fetchone() if t["lead_user_id"] else None
                te=xml_service.etree.SubElement(tours_el,"tour",{"id":str(t["id"]),"scheduledDate":t["scheduled_date"],"status":t["status"]})
                if lead: te.set("leadUser",lead["email"])
                for hid in refs: xml_service.etree.SubElement(te,"harvestRef",{"ref":str(hid)})
                assigned=db.execute("SELECT a.quantity,r.* FROM assignments a JOIN resources r ON r.id=a.resource_id WHERE a.tour_id=?",(t["id"],)).fetchall()
                for r in assigned:
                    if r["kind"]=="bin" and float(r["capacity_kg"] or 0)<=0: raise APIError(400,f"La benne {r['code']} n'a pas de capacité : export impossible.")
                    attrs={"code":r["code"],"name":r["name"],"quantity":str(r["quantity"]),"state":r["state"],"active":"true" if r["active"] else "false"}
                    if r["kind"]=="bin": attrs["capacityKg"]=str(r["capacity_kg"])
                    if r["kind"]=="worker" and r["specialty"]: attrs["specialty"]=r["specialty"]
                    if r["kind"]=="tractor" and r["plate"]: attrs["plate"]=r["plate"]
                    resources.setdefault(r["code"],(r["kind"],attrs))
                    xml_service.etree.SubElement(te,"assignment",{"resourceRef":r["code"],"quantity":str(r["quantity"])})
            for record in orchards.values():
                orchard_element=xml_service.etree.SubElement(orchards_el,"orchard",record["attrs"])
                plots_element=xml_service.etree.SubElement(orchard_element,"plots")
                for plot in record["plots"]:
                    plots_element.append(plot)
            for attrs in harvest_xml_by_id.values(): xml_service.etree.SubElement(harvests_el,"harvest",attrs)
            for code,(kind,attrs) in resources.items(): xml_service.etree.SubElement(resources_el,kind,attrs)
            try: xml=xml_service.serialiser(models.XMLObject.from_xml(root),"tour")
            except ValueError as e: raise APIError(500,"Export XML non conforme au XSD : "+str(e))
            message=f"{len(tour_rows)} tournée(s) exportée(s); {skipped} tournée(s) sans affectation non exportée(s)."
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,payload) VALUES('export','tour','tournees-export.xml','success',?,?,?)",(message,user["id"],xml))
            audit(db,user,"export","tour",None,message)
            return {"filename":"tournees-export.xml","xml":xml,"message":message}
    if path=="/api/xml/export/resources" and method=="POST":
        need(user,"logistics_manager","admin")
        if config.STORAGE_BACKEND == "basex":
            root=xml_service.etree.Element("referenceData",{"generatedAt":datetime.now(timezone.utc).isoformat()})
            resources_el=xml_service.etree.SubElement(root,"resources")
            with BaseXDB() as db:
                resources=db.find("resources")
                mills=db.find("mills")
            for resource in resources:
                if resource.tag=="bin" and float(resource.get("capacityKg",0) or 0)<=0:
                    raise APIError(400,f"La benne {resource.get('code')} n'a pas de capacité : export impossible.")
                attrs={key:value for key,value in resource.attrib.items()
                       if key in ("code","name","quantity","state","active","specialty","plate","capacityKg","availabilityStart","availabilityEnd","notes")}
                xml_service.etree.SubElement(resources_el,resource.tag,attrs)
            if mills:
                mills_el=xml_service.etree.SubElement(root,"mills")
                for mill in mills:
                    xml_service.etree.SubElement(mills_el,"mill",{"name":mill.get("millName",""),
                        "capacityKg":mill.get("capacityKg","0"),"periodStart":mill.get("periodStart",""),
                        "periodEnd":mill.get("periodEnd","")})
            try: xml=xml_service.serialiser(models.XMLObject.from_xml(root),"references")
            except ValueError as exc: raise APIError(500,"Export XML non conforme au XSD : "+str(exc)) from exc
            message=f"{len(resources)} ressource(s) et {len(mills)} capacité(s) exportée(s)."
            BaseXIdentityStore().log_xml_exchange(direction="export",kind="references",filename="referentiels-export.xml",
                status="success",message=message,actor_id=user["id"])
            security.audit(user["id"],"export","references",None,message)
            return {"filename":"referentiels-export.xml","xml":xml}
        with database.connect() as db:
            root=xml_service.etree.Element("referenceData", {
                "generatedAt": datetime.now(timezone.utc).isoformat()
            })
            resources_el=xml_service.etree.SubElement(root,"resources")
            resources=db.execute("SELECT * FROM resources ORDER BY kind,code").fetchall()
            for r in resources:
                if r["kind"] == "bin" and (r["capacity_kg"] is None or float(r["capacity_kg"]) <= 0):
                    raise APIError(400,f"La benne {r['code']} n'a pas de capacité : export impossible.")
                attrs={"code":r["code"],"name":r["name"],"quantity":str(r["quantity"]),
                       "state":r["state"],"active":"true" if r["active"] else "false"}
                if r["kind"] == "bin": attrs["capacityKg"]=str(r["capacity_kg"])
                if r["kind"] == "worker" and r["specialty"]: attrs["specialty"]=r["specialty"]
                if r["kind"] == "tractor" and r["plate"]: attrs["plate"]=r["plate"]
                for key,column in (("availabilityStart","availability_start"),("availabilityEnd","availability_end"),
                                   ("notes","notes")):
                    if r[column]: attrs[key]=str(r[column])
                xml_service.etree.SubElement(resources_el,r["kind"],attrs)
            mills=db.execute("SELECT mill_name,capacity_kg,period_start,period_end FROM mill_capacities ORDER BY mill_name,period_start").fetchall()
            if mills:
                mills_el=xml_service.etree.SubElement(root,"mills")
                for m in mills:
                    xml_service.etree.SubElement(mills_el,"mill",{
                        "name":m["mill_name"],"capacityKg":str(m["capacity_kg"]),
                        "periodStart":m["period_start"],"periodEnd":m["period_end"]})
            try: xml=xml_service.serialiser(models.XMLObject.from_xml(root),"references")
            except ValueError as e: raise APIError(500,"Export XML non conforme au XSD : "+str(e))
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('export','references','referentiels-export.xml','success',?,?)",
                       (f"{len(resources)} ressource(s) et {len(mills)} capacité(s) exportée(s).",user["id"]))
            audit(db,user,"export","references",None,f"{len(resources)} ressources, {len(mills)} capacités")
            return {"filename":"referentiels-export.xml","xml":xml}
    if path=="/api/xml/export/report" and method=="POST":
        need(user,"admin","collection_manager")
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                vals={"orchardCount":len(db.find("orchards")),
                    "harvestCount":len(db.find("harvests")),
                    "completedHarvestCount":sum(item.get("status")=="completed" for item in db.find("harvests")),
                    "alertCount":len(db.find("alerts")), "tourCount":len(db.find("tours")),
                    "deliveredKg":sum(float(item.get("weightKg",0) or 0) for item in db.find("deliveries"))}
            try:
                metrics=BaseXDomainStore().performance_metrics(body.get("period","season"))
            except ValueError as exc:
                raise APIError(400,str(exc)) from exc
            vals.update({"yieldKgPerHa":metrics["yield_kg_ha"] or 0,
                "averageTourDurationHours":metrics["average_delay_hours"] or 0,
                "binFillPercent":metrics["bin_fill_percent"] or 0})
            root=xml_service.etree.Element("campaignReport")
            for key,value in vals.items():
                # XSD xs:decimal n'accepte pas la notation scientifique des petits float Python.
                text=format(Decimal(str(value)), "f") if isinstance(value, float) else str(value)
                xml_service.etree.SubElement(root,key).text=text
            if metrics["start_date"]: root.set("periodStart",metrics["start_date"])
            root.set("periodEnd",metrics["end_date"]); root.set("period",metrics["period"])
            xml=xml_service.serialiser(models.XMLObject.from_xml(root),"report")
            BaseXIdentityStore().log_xml_exchange(direction="export",kind="report",filename="bilan-campagne.xml",
                status="success",message="Rapport XML valide.",actor_id=user["id"])
            security.audit(user["id"],"export","report",None,"Rapport XML valide.")
            return {"filename":"bilan-campagne.xml","xml":xml}
        with database.connect() as db:
            vals={"orchardCount":db.execute("SELECT COUNT(*) FROM orchards").fetchone()[0],
                  "harvestCount":db.execute("SELECT COUNT(*) FROM harvest_requests").fetchone()[0],
                  "completedHarvestCount":db.execute("SELECT COUNT(*) FROM harvest_requests WHERE status='completed'").fetchone()[0],
                  "alertCount":db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0],
                  "tourCount":db.execute("SELECT COUNT(*) FROM tours").fetchone()[0],
                  "deliveredKg":db.execute("SELECT COALESCE(SUM(weight_kg),0) FROM deliveries").fetchone()[0]}
            metrics=performance_metrics(db,body.get("period","season"))
            vals.update({"yieldKgPerHa":metrics["yield_kg_ha"] or 0,
                         "averageTourDurationHours":metrics["average_delay_hours"] or 0,
                         "binFillPercent":metrics["bin_fill_percent"] or 0})
            root=xml_service.etree.Element("campaignReport")
            for k,v in vals.items(): xml_service.etree.SubElement(root,k).text=str(v)
            if metrics["start_date"]: root.set("periodStart",metrics["start_date"])
            root.set("periodEnd",metrics["end_date"])
            root.set("period",metrics["period"])
            xml=xml_service.serialiser(models.XMLObject.from_xml(root),"report")
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('export','report','bilan-campagne.xml','success','Rapport XML valide.',?)",(user["id"],))
            return {"filename":"bilan-campagne.xml","xml":xml}
    if path=="/api/xml/consistency" and method=="GET":
        need(user,"admin"); results=[]
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                total_h=len(db.find("harvests")); total_a=len(db.find("alerts"))
                has_assigned_tour=any(node.findall("assignment") for node in db.find("tours"))
                harvest_nodes=db.find("harvests"); alert_nodes=db.find("alerts")
            for kind in ("references","tour","report","harvest","alert"):
                try:
                    if kind=="tour" and not has_assigned_tour:
                        results.append({"kind":kind,"objets":0,"valide":True,"identiques":True,
                            "message":"Aucune tournée affectée à vérifier."}); continue
                    if kind in ("references","tour","report"):
                        endpoint={"references":"/api/xml/export/resources","tour":"/api/xml/export/tours",
                                  "report":"/api/xml/export/report"}[kind]
                        payload=handle("POST",endpoint,query,{"period":"season"},headers,user,token)
                        xml=payload["xml"]
                        total=1
                    else:
                        nodes=harvest_nodes if kind=="harvest" else alert_nodes
                        if not nodes:
                            results.append({"kind":kind,"objets":0,"valide":True,"identiques":True,
                                "message":"Aucun objet à vérifier."}); continue
                        node=nodes[0]
                        if kind=="harvest":
                            root=xml_service.etree.Element("harvest",{"id":node.get("id"),
                                "orchardRef":node.get("orchardId"),"type":node.get("harvestType"),
                                "status":node.get("status"),"desiredDate":node.get("desiredDate"),
                                "estimatedKg":node.get("estimatedKg"),"createdAt":node.get("createdAt")})
                            total=total_h
                        else:
                            root=xml_service.etree.Element("orchardAlert",{"id":node.get("id"),
                                "orchardRef":node.get("orchardId"),
                                "type":node.get("alertType") or node.get("type"),
                                "status":node.get("status"),"description":node.get("description"),
                                "latitude":node.get("latitude"),"longitude":node.get("longitude"),
                                "createdAt":node.get("createdAt")})
                            total=total_a
                        xml=xml_service.serialiser(models.XMLObject.from_xml(root),kind)
                    obj=xml_service.deserialiser(kind,xml)
                    rebuilt=xml_service.serialiser(obj,kind)
                    same=obj==xml_service.deserialiser(kind,rebuilt)
                    results.append({"kind":kind,"objets":total,"valide":True,"identiques":same,
                        "message":"Objet → XML XSD → objet."})
                except Exception as exc:
                    results.append({"kind":kind,"objets":0,"valide":False,"identiques":False,
                        "message":str(exc)[:400]})
            return results
        exporters={
            "references": lambda: handle("POST","/api/xml/export/resources",query,{},headers,user,token)["xml"],
            "tour": lambda: handle("POST","/api/xml/export/tours",query,{},headers,user,token)["xml"],
            "report": lambda: handle("POST","/api/xml/export/report",query,{"period":"season"},headers,user,token)["xml"],
        }
        with database.connect() as db:
            total_h=db.execute("SELECT COUNT(*) FROM harvest_requests").fetchone()[0]
            total_a=db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        for kind in ("references","tour","report","harvest","alert"):
            try:
                if kind=="tour":
                    with database.connect() as db: active_tours=db.execute("SELECT COUNT(DISTINCT t.id) FROM tours t JOIN assignments a ON a.tour_id=t.id").fetchone()[0]
                    if not active_tours:
                        results.append({"kind":kind,"objets":0,"valide":True,"identiques":True,"message":"Aucune tournée affectée à vérifier."}); continue
                if kind in exporters: xml=exporters[kind]()
                elif kind=="harvest":
                    with database.connect() as db: row=db.execute("SELECT h.*,o.id orchard_ref FROM harvest_requests h JOIN orchards o ON o.id=h.orchard_id ORDER BY h.id LIMIT 1").fetchone()
                    if not row: results.append({"kind":kind,"objets":0,"valide":True,"identiques":True,"message":"Aucun objet à vérifier."}); continue
                    root=xml_service.etree.Element("harvest",{"id":str(row["id"]),"orchardRef":str(row["orchard_ref"]),"type":row["harvest_type"],"status":row["status"],"desiredDate":row["desired_date"],"estimatedKg":str(row["estimated_kg"]),"createdAt":row["created_at"].replace(" ","T")+"Z"})
                    xml=xml_service.serialiser(models.XMLObject.from_xml(root),kind)
                else:
                    with database.connect() as db: row=db.execute("SELECT a.* FROM alerts a ORDER BY a.id LIMIT 1").fetchone()
                    if not row: results.append({"kind":kind,"objets":0,"valide":True,"identiques":True,"message":"Aucun objet à vérifier."}); continue
                    root=xml_service.etree.Element("orchardAlert",{"id":str(row["id"]),"orchardRef":str(row["orchard_id"]),"type":row["alert_type"],"status":row["status"],"description":row["description"],"latitude":str(row["latitude"]),"longitude":str(row["longitude"]),"createdAt":row["created_at"].replace(" ","T")+"Z"})
                    xml=xml_service.serialiser(models.XMLObject.from_xml(root),kind)
                obj=xml_service.deserialiser(kind,xml); rebuilt=xml_service.serialiser(obj,kind); same=obj==xml_service.deserialiser(kind,rebuilt)
                results.append({"kind":kind,"objets":(total_h if kind=="harvest" else total_a if kind=="alert" else 1),"valide":True,"identiques":same,"message":"Objet → XML XSD → objet."})
            except Exception as exc:
                results.append({"kind":kind,"objets":0,"valide":False,"identiques":False,"message":str(exc)[:400]})
        return results
    if len(p)==4 and p[1]=="xml" and p[2]=="retry" and method=="POST":
        need(user,"admin"); exchange_id=int(p[3])
        if config.STORAGE_BACKEND == "basex":
            exchange=BaseXIdentityStore().xml_exchange(exchange_id)
            if not exchange: raise APIError(404,"Échange XML introuvable.")
            if exchange.get("direction")!="import" or exchange.get("status")=="success" or not exchange.get("payload"):
                raise APIError(409,"Cet échange ne peut pas être relancé.")
            retry_body={"kind":exchange["kind"],"filename":exchange.get("filename", ""),
                "xml":exchange["payload"],"_retry_of":exchange["id"]}
            return handle("POST","/api/xml/import",query,retry_body,headers,user,token)
        with database.connect() as db:
            x=db.execute("SELECT id,direction,kind,filename,status,payload FROM xml_exchanges WHERE id=?",(exchange_id,)).fetchone()
            if not x: raise APIError(404,"Échange XML introuvable.")
            if x["direction"]!="import" or x["status"]=="success" or not x["payload"]:
                raise APIError(409,"Cet échange ne peut pas être relancé.")
            retry_body={"kind":x["kind"],"filename":x["filename"],"xml":x["payload"],"_retry_of":x["id"]}
        return handle("POST","/api/xml/import",query,retry_body,headers,user,token)
    if path=="/api/xml/logs" and method=="GET":
        need(user,"admin")
        if config.STORAGE_BACKEND == "basex": return BaseXIdentityStore().xml_exchanges(200)
        with database.connect() as db:
            result=rows(db.execute("SELECT id,direction,kind,filename,status,message,actor_id,retry_of,created_at,(payload IS NOT NULL) can_retry FROM xml_exchanges ORDER BY created_at DESC,id DESC LIMIT 200").fetchall())
            return result
    if path=="/api/help/chat" and method=="POST":
        msg=txt(body,"message",limit=3000)
        if not config.GEMINI_API_KEY: raise APIError(503,"Aide IA non configurée. Ajoutez GEMINI_API_KEY dans .env. L'aide écrite reste disponible.")
        cid=body.get("conversation_id") or uuid.uuid4().hex
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                conversation=db.get("ai_conversations",cid)
                if conversation is not None and (user and conversation.get("userId")!=str(user["id"]) or not user and conversation.get("userId") is not None):
                    raise APIError(404,"Conversation inconnue.")
                if conversation is None:
                    attrs={"id":cid,"createdAt":datetime.now().astimezone().isoformat(),
                           "updatedAt":datetime.now().astimezone().isoformat()}
                    if user: attrs["userId"]=str(user["id"])
                    conversation=ET.Element("aiConversation",attrs)
                user_message=ET.Element("aiMessage",{"conversationId":cid,"role":"user",
                    "createdAt":datetime.now().astimezone().isoformat()})
                ET.SubElement(user_message,"content").text=msg
                db.put_next_id("ai_messages",user_message)
                message_nodes=db.find("ai_messages",conversationId=cid)
                message_nodes.sort(key=lambda node:int(node.get("id","0")))
                hist=[{"role":node.get("role","user"),"content":node.findtext("content","")}
                      for node in message_nodes[-10:]]
                context="Visiteur non connecté. L'inscription publique se fait depuis la page Inscription. Le visiteur peut choisir Agriculteur, Responsable de collecte, Chef d’équipe de récolte, Responsable logistique ou Responsable du pressoir. L’administrateur valide chaque demande; aucun compte ni accès n’est actif avant approbation. Le rôle Administrateur ne peut pas être choisi lors de l’inscription publique. Utilise ces règles exactes pour répondre aux questions sur la création de compte." if not user else f"Profil connecté : {security.ROLES.get(user['role'],'utilisateur')}."
                if user and user["role"]=="farmer":
                    orchard_count=len(db.find("orchards",ownerId=user["id"]))
                    request_count=sum(node.get("ownerId")==str(user["id"]) and node.get("status")=="pending_review" for node in db.find("harvests"))
                    alert_count=sum(node.get("ownerId")==str(user["id"]) and node.get("status")!="treated" for node in db.find("alerts"))
                    context+=f" Vue privée résumée : {orchard_count} vergers, {request_count} demandes à traiter, {alert_count} alertes actives."
                conversation.set("updatedAt",datetime.now().astimezone().isoformat())
                db.put("ai_conversations",cid,conversation)
        else:
            with database.connect() as db:
                r=db.execute("SELECT * FROM ai_conversations WHERE id=?",(cid,)).fetchone()
                if r and (user and r["user_id"]!=user["id"] or not user and r["user_id"] is not None): raise APIError(404,"Conversation inconnue.")
                if not r: db.execute("INSERT INTO ai_conversations(id,user_id) VALUES(?,?)",(cid,user["id"] if user else None))
                db.execute("INSERT INTO ai_messages(conversation_id,role,content) VALUES(?,'user',?)",(cid,msg))
                hist=rows(db.execute("SELECT role,content FROM ai_messages WHERE conversation_id=? ORDER BY id DESC LIMIT 10",(cid,)).fetchall())[::-1]
                context="Visiteur non connecté. L'inscription publique se fait depuis la page Inscription. Le visiteur peut choisir Agriculteur, Responsable de collecte, Chef d’équipe de récolte, Responsable logistique ou Responsable du pressoir. L’administrateur valide chaque demande; aucun compte ni accès n’est actif avant approbation. Le rôle Administrateur ne peut pas être choisi lors de l’inscription publique. Utilise ces règles exactes pour répondre aux questions sur la création de compte." if not user else f"Profil connecté : {security.ROLES.get(user['role'],'utilisateur')}."
                if user and user["role"]=="farmer":
                    stats=db.execute("SELECT (SELECT COUNT(*) FROM orchards WHERE owner_id=?) orchards,(SELECT COUNT(*) FROM harvest_requests WHERE owner_id=? AND status='pending_review') requests,(SELECT COUNT(*) FROM alerts WHERE owner_id=? AND status<>'treated') alerts",(user["id"],user["id"],user["id"])).fetchone()
                    context+=f" Vue privée résumée : {stats['orchards']} vergers, {stats['requests']} demandes à traiter, {stats['alerts']} alertes actives."
        contents=[{"role":"model" if x["role"]=="model" else "user","parts":[{"text":x["content"][:3000]}]} for x in hist]
        req=urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
            data=json.dumps({"systemInstruction":{"parts":[{"text":"Assistant d'aide OliveConnect. Réponds en français, explique le produit, n'invente pas de faits et n'effectue pas d'actions. Ne demande pas de secrets. Contexte autorisé : "+context}]},
                             "contents":contents,"generationConfig":{"temperature":0.3,"maxOutputTokens":700,
                             "thinkingConfig":{"thinkingLevel":"minimal"}}}).encode(),
            headers={"Content-Type":"application/json","x-goog-api-key":config.GEMINI_API_KEY},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=60,context=_gemini_ssl_context()) as resp:
                result=json.loads(resp.read(800000))
            parts=result.get("candidates",[{}])[0].get("content",{}).get("parts",[])
            answer="\n".join(x.get("text","") for x in parts if x.get("text")).strip()
            if not answer:
                raise APIError(503,"Gemini n’a pas renvoyé de réponse. Réessayez ou consultez les pages d’aide écrite.")
        except urllib.error.HTTPError as e:
            detail=""
            try:
                err=json.loads(e.read(8000).decode("utf-8","replace")).get("error",{})
                detail=(str(err.get("status",""))+" "+str(err.get("message",""))).lower()
            except Exception:
                pass
            if e.code==429 or any(x in detail for x in ("quota","resource_exhausted","rate limit")):
                raise APIError(429,"Quota Gemini atteint. Réessayez après le délai de renouvellement de la limite.")
            if e.code in (400,401,403):
                raise APIError(502,"Gemini a refusé la requête. Vérifiez la clé GEMINI_API_KEY et le modèle configuré.")
            raise APIError(503,"Service Gemini temporairement indisponible. Consultez les pages d’aide écrite.")
        except TimeoutError:
            raise APIError(504,"Gemini met trop de temps à répondre. Réessayez dans un instant.")
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                raise APIError(503,"Certificats TLS Python indisponibles. Installez ou configurez un certificat CA de confiance.")
            raise APIError(503,"Connexion à Gemini indisponible. Réessayez plus tard ou consultez les pages d’aide écrite.")
        except OSError:
            raise APIError(503,"Connexion à Gemini indisponible. Réessayez plus tard ou consultez les pages d’aide écrite.")
        except APIError:
            raise
        except Exception:
            raise APIError(503,"Réponse Gemini invalide ou indisponible. Consultez les pages d’aide écrite.")
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                conversation=db.get("ai_conversations",cid)
                if conversation is not None:
                    conversation.set("updatedAt",datetime.now().astimezone().isoformat())
                    db.put("ai_conversations",cid,conversation)
                response_message=ET.Element("aiMessage",{"conversationId":cid,"role":"model",
                    "createdAt":datetime.now().astimezone().isoformat()})
                ET.SubElement(response_message,"content").text=answer[:6000]
                db.put_next_id("ai_messages",response_message)
        else:
            with database.connect() as db:
                db.execute("INSERT INTO ai_messages(conversation_id,role,content) VALUES(?,'model',?)",(cid,answer[:6000]))
                db.execute("UPDATE ai_conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?",(cid,))
        return {"conversation_id":cid,"answer":answer}
    if path=="/api/help/history" and method=="GET":
        cid=query.get("conversation_id",[""])[0]
        if not cid: return []
        if config.STORAGE_BACKEND == "basex":
            with BaseXDB() as db:
                conversation=db.get("ai_conversations",cid)
                if conversation is None or user and conversation.get("userId")!=str(user["id"]) or not user and conversation.get("userId") is not None:
                    raise APIError(404,"Conversation inconnue.")
                message_nodes=db.find("ai_messages",conversationId=cid)
                message_nodes.sort(key=lambda node:int(node.get("id","0")))
                return [{"role":node.get("role","user"),"content":node.findtext("content",""),
                         "created_at":node.get("createdAt")} for node in message_nodes]
        with database.connect() as db:
            r=db.execute("SELECT * FROM ai_conversations WHERE id=?",(cid,)).fetchone()
            if not r or user and r["user_id"]!=user["id"] or not user and r["user_id"] is not None: raise APIError(404,"Conversation inconnue.")
            return rows(db.execute("SELECT role,content,created_at FROM ai_messages WHERE conversation_id=? ORDER BY id",(cid,)).fetchall())
    raise APIError(404,"Route API inconnue.")
