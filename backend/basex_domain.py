"""Lectures BaseX qui assemblent les documents XML en vues métier de l'API."""
from .basex_db import BaseXDB
from .basex_identity import BaseXIdentityStore, _attrs
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET


class BaseXDomainStore:
    """Requêtes de lecture composées en XQuery et assemblées en objets API."""

    def __init__(self, database=None):
        self.database = database

    def _db(self):
        return self.database if self.database is not None else BaseXDB()

    def orchard_ids(self):
        with self._db() as db:
            return sorted(int(node.get("id")) for node in db.find("orchards"))

    def orchard_by_id(self, orchard_id):
        with self._db() as db:
            node=db.get("orchards",int(orchard_id))
            return self._orchard(node) if node is not None else None

    def create_harvest(self, *, orchard_id, owner_id, harvest_type, desired_date, estimated_kg, actor_id):
        now=datetime.now().astimezone().isoformat()
        node=ET.Element("harvest",{"id":"1","orchardId":str(int(orchard_id)),
            "ownerId":str(int(owner_id)),"harvestType":harvest_type,"desiredDate":desired_date,
            "estimatedKg":str(estimated_kg),"status":"pending_review","decisionNote":"",
            "createdAt":now,"updatedAt":now})
        ET.SubElement(node,"history",{"status":"pending_review","actorId":str(int(actor_id)),
            "note":"Demande de récolte créée.","createdAt":now})
        with self._db() as db:
            identifier=db.put_next_id("harvests",node)
            return _attrs(db.get("harvests",identifier))

    def harvest_by_id(self, harvest_id):
        with self._db() as db:
            node=db.get("harvests",int(harvest_id))
            return _attrs(node) if node is not None else None

    def alert_by_id(self, alert_id):
        with self._db() as db:
            node=db.get("alerts",int(alert_id))
            return _attrs(node) if node is not None else None

    def alert_history(self, alert_id):
        with self._db() as db:
            node=db.get("alerts",int(alert_id))
            if node is None:
                return None
            users={int(item.get("id")):_attrs(item) for item in db.find("users")}
            return [{"status":_attrs(entry).get("status"), "note":_attrs(entry).get("note", ""),
                     "created_at":_attrs(entry).get("created_at"),
                     "actor_name":users.get(_attrs(entry).get("actor_id"),{}).get("name")}
                    for entry in node.findall("history")]

    def alerts_for_user(self, user):
        with self._db() as db:
            alerts=[_attrs(item) | {"_node":item} for item in db.find("alerts")]
            orchards={int(item.get("id")):_attrs(item) for item in db.find("orchards")}
            users={int(item.get("id")):_attrs(item) for item in db.find("users")}
            weather=[_attrs(item) for item in db.find("weather_measurements")]
        if user["role"]=="farmer":
            alerts=[item for item in alerts if item.get("owner_id")==user["id"]]
        elif user["role"] not in ("collection_manager","admin"):
            raise PermissionError("Votre profil ne permet pas de consulter les alertes.")
        result=[]
        for alert in alerts:
            orchard=orchards.get(alert.get("orchard_id"),{})
            farmer=users.get(alert.get("owner_id"),{})
            observations=[item for item in weather if item.get("orchard_id")==alert.get("orchard_id")]
            observations.sort(key=lambda item:(item.get("observed_at", ""),item.get("id",0)),reverse=True)
            latest=observations[0] if observations else {}
            node=alert.pop("_node")
            history=[]
            for entry in node.findall("history"):
                event=_attrs(entry); actor=users.get(event.get("actor_id"),{})
                history.append({"status":event.get("status"),"note":event.get("note", ""),
                                "created_at":event.get("created_at"),"actor_name":actor.get("name")})
            result.append(alert | {"orchard_name":orchard.get("name"),"farmer_name":farmer.get("name"),
                "weather_rain_mm":latest.get("rain_mm"),"weather_temperature_c":latest.get("temperature_c"),
                "weather_observed_at":latest.get("observed_at"),"history":history})
        return sorted(result,key=lambda item:(item.get("created_at", ""),item.get("id",0)),reverse=True)

    def create_alert(self, *, orchard_id, owner_id, alert_type, description, latitude, longitude, actor_id):
        now=datetime.now().astimezone().isoformat()
        node=ET.Element("orchardAlert",{"id":"1","orchardId":str(int(orchard_id)),
            "ownerId":str(int(owner_id)),"type":alert_type,"status":"new","description":description,
            "latitude":str(latitude),"longitude":str(longitude),"action":"","createdAt":now,"updatedAt":now})
        ET.SubElement(node,"history",{"actorId":str(int(actor_id)),"status":"new",
            "note":"Signalement initial.","createdAt":now})
        with self._db() as db:
            identifier=db.put_next_id("alerts",node)
            return _attrs(db.get("alerts",identifier))

    def treat_alert(self, alert_id, *, status, action, actor_id):
        now=datetime.now().astimezone().isoformat()
        with self._db() as db:
            node=db.get("alerts",int(alert_id))
            if node is None or node.get("status")=="treated":
                return None
            node.set("status",status); node.set("action",action); node.set("updatedAt",now)
            ET.SubElement(node,"history",{"actorId":str(int(actor_id)),"status":status,
                "note":action[:800],"createdAt":now})
            db.put("alerts",int(alert_id),node)
            return _attrs(node)

    def tours_for_user(self, user):
        with self._db() as db:
            tours=[_attrs(item) | {"_node":item} for item in db.find("tours")]
            harvests={int(item.get("id")):_attrs(item) for item in db.find("harvests")}
            users={int(item.get("id")):_attrs(item) for item in db.find("users")}
        result=[]
        for tour in tours:
            refs={int(ref.get("ref")) for ref in tour["_node"].findall("harvestRef")
                  if (ref.get("ref") or "").isdigit()}
            linked=[harvests[hid] for hid in refs if hid in harvests]
            if user["role"]=="farmer" and not any(item.get("owner_id")==user["id"] for item in linked):
                continue
            if user["role"]=="team_lead" and tour.get("lead_user_id")!=user["id"]:
                continue
            if user["role"] not in ("farmer","team_lead","collection_manager","admin","logistics_manager","mill_manager"):
                continue
            node=tour.pop("_node")
            tour["lead_name"]=users.get(tour.get("lead_user_id"),{}).get("name")
            tour["harvest_count"]=len(refs)
            tour["harvest_ids"]=sorted(refs)
            tour["assignments"]=[_attrs(item) for item in node.findall("assignment")]
            tour["deliveries"]=[_attrs(item) for item in node.findall("delivery")]
            result.append(tour)
        return sorted(result,key=lambda item:item.get("scheduled_date", ""),reverse=True)

    def maturity_issues(self, harvest_ids):
        with self._db() as db:
            harvests={int(item.get("id")):_attrs(item) for item in db.find("harvests")}
            orchards={int(item.get("id")):_attrs(item) for item in db.find("orchards")}
            varieties={item.get("name", "").casefold():_attrs(item) for item in db.find("varieties")}
            settings=db.get("settings","settings")
        try:
            default=float(next(item.get("value") for item in settings.findall("setting")
                               if item.get("key")=="maturity_threshold"))
        except (AttributeError,StopIteration,TypeError,ValueError):
            default=.72
        issues=[]
        for harvest_id in harvest_ids:
            harvest=harvests.get(int(harvest_id)); orchard=orchards.get(harvest.get("orchard_id")) if harvest else None
            if not harvest or not orchard:
                continue
            variety=varieties.get(str(orchard.get("variety", "")).casefold())
            threshold=variety.get("optimal_maturity") if variety else default
            score=orchard.get("maturity_score")
            if score is None or score<float(threshold):
                issues.append({"harvest_id":int(harvest_id),"orchard":orchard.get("name"),
                    "maturity":score,"variety":orchard.get("variety"),"threshold":float(threshold),
                    "suggested_date":(date.fromisoformat(harvest["desired_date"])+timedelta(days=7)).isoformat()})
        return issues

    def create_tour(self, *, harvest_ids, scheduled_date, lead_user_id, manager_id, notes, maturity_override=False):
        with self._db() as db:
            harvest_nodes={int(item.get("id")):item for item in db.find("harvests")}
            if any(hid not in harvest_nodes or harvest_nodes[hid].get("status")!="approved" for hid in harvest_ids):
                return {"error":"harvests"}
            if lead_user_id is not None:
                lead=db.get("users",int(lead_user_id))
                if lead is None or lead.get("role")!="team_lead" or lead.get("active")!="true":
                    return {"error":"lead"}
        issues=self.maturity_issues(harvest_ids)
        if issues and not maturity_override:
            return {"error":"maturity","issues":issues}
        now=datetime.now().astimezone().isoformat()
        tour=ET.Element("tour",{"id":"1","scheduledDate":scheduled_date,"status":"planned",
            "managerId":str(int(manager_id)),"notes":notes[:800],"createdAt":now,"updatedAt":now})
        if lead_user_id is not None:
            tour.set("leadUserId",str(int(lead_user_id)))
        for hid in harvest_ids:
            ET.SubElement(tour,"harvestRef",{"ref":str(int(hid))})
        with self._db() as db:
            tour_id=db.put_next_id("tours",tour)
            for hid in harvest_ids:
                harvest=db.get("harvests",int(hid)); harvest.set("status","scheduled"); harvest.set("updatedAt",now)
                ET.SubElement(harvest,"history",{"status":"scheduled","actorId":str(int(manager_id)),
                    "note":f"Planifiée le {scheduled_date} · tournée #{tour_id}.","createdAt":now})
                db.put("harvests",int(hid),harvest)
        identity=BaseXIdentityStore()
        for hid in harvest_ids:
            owner_id=int(harvest_nodes[hid].get("ownerId"))
            identity.notify_user(owner_id,"Collecte prévue",f"Collecte planifiée le {scheduled_date}.","/harvests")
        identity.log_audit(manager_id,"plan","tour",tour_id,str(harvest_ids))
        return {"id":tour_id,"scheduled_date":scheduled_date,"harvest_ids":harvest_ids,"maturity_warnings":issues}

    def progress_tour(self, tour_id, *, status, actor):
        expected="planned" if status=="in_progress" else "in_progress"
        harvest_refs=[]
        now=datetime.now().astimezone().isoformat()
        with self._db() as db:
            tour=db.get("tours",int(tour_id))
            if tour is None or (actor["role"]=="team_lead" and tour.get("leadUserId")!=str(int(actor["id"]))):
                return {"error":"not_found"}
            if tour.get("status")!=expected:
                return {"error":"transition"}
            tour.set("status",status); tour.set("updatedAt",now)
            tour.set("startedAt" if status=="in_progress" else "completedAt",now)
            db.put("tours",int(tour_id),tour)
            harvest_refs=[int(item.get("ref")) for item in tour.findall("harvestRef")
                          if (item.get("ref") or "").isdigit()]
            state="in_progress" if status=="in_progress" else "completed"
            for harvest_id in harvest_refs:
                harvest=db.get("harvests",harvest_id)
                if harvest is None:
                    continue
                harvest.set("status",state); harvest.set("updatedAt",now)
                ET.SubElement(harvest,"history",{"status":state,"actorId":str(int(actor["id"])),
                    "note":f"Tournée #{int(tour_id)} {state}.","createdAt":now})
                db.put("harvests",harvest_id,harvest)
        identity=BaseXIdentityStore()
        for harvest_id in harvest_refs:
            harvest=BaseXDomainStore().harvest_by_id(harvest_id)
            if harvest:
                identity.notify_user(harvest["owner_id"],"Avancement de la récolte",
                    f"La tournée est {state}.","/tracking")
        identity.log_audit(actor["id"],"progress","tour",int(tour_id),status)
        return {"id":int(tour_id),"status":status}

    def update_harvest_request(self, harvest_id, *, action, desired_date, estimated_kg, actor):
        now=datetime.now().astimezone().isoformat(); tour_id=None; tour_status=None
        with self._db() as db:
            harvest=db.get("harvests",int(harvest_id))
            if harvest is None or harvest.get("ownerId")!=str(int(actor["id"])):
                return {"error":"missing"}
            for tour in db.find("tours"):
                if any(ref.get("ref")==str(int(harvest_id)) for ref in tour.findall("harvestRef")):
                    tour_id=int(tour.get("id")); tour_status=tour.get("status")
                    break
            if tour_status in ("in_progress","completed"):
                return {"error":"started"}
            old_status=harvest.get("status")
            if action=="cancel":
                if old_status in ("cancelled","completed"):
                    return {"error":"not_editable"}
                harvest.set("status","cancelled")
                note="Demande annulée par l'agriculteur."
            else:
                if old_status not in ("pending_review","approved","scheduled"):
                    return {"error":"not_editable"}
                harvest.set("desiredDate",desired_date); harvest.set("estimatedKg",str(estimated_kg))
                harvest.set("status","pending_review")
                note=str({"desired_date":desired_date,"estimated_kg":estimated_kg})
            harvest.set("updatedAt",now)
            ET.SubElement(harvest,"history",{"status":harvest.get("status"),"actorId":str(int(actor["id"])),
                "note":note[:800],"createdAt":now})
            db.put("harvests",int(harvest_id),harvest)
            if tour_id is not None:
                tour=db.get("tours",tour_id)
                for ref in list(tour.findall("harvestRef")):
                    if ref.get("ref")==str(int(harvest_id)): tour.remove(ref)
                remaining=tour.findall("harvestRef")
                if not remaining and tour.get("status")=="planned":
                    tour.set("status","cancelled"); tour.set("updatedAt",now)
                    for delivery_ref in list(tour.findall("delivery")):
                        ref=delivery_ref.get("ref")
                        if ref and db.get("deliveries",ref) is not None:
                            db.delete("deliveries",ref)
                        tour.remove(delivery_ref)
                    for assignment in list(tour.findall("assignment")): tour.remove(assignment)
                db.put("tours",tour_id,tour)
            owner_id=int(harvest.get("ownerId"))
            result_status=harvest.get("status")
        identity=BaseXIdentityStore()
        if action=="cancel":
            identity.notify_role("collection_manager","Collecte annulée",f"Demande {harvest_id} annulée.","/harvests")
            identity.log_audit(actor["id"],"cancel","harvest",int(harvest_id),note)
        else:
            identity.notify_role("collection_manager","Collecte modifiée",f"Demande {harvest_id} modifiée.","/harvests")
            identity.log_audit(actor["id"],"update","harvest",int(harvest_id),note)
        return {"id":int(harvest_id),"status":result_status}

    def resources(self):
        with self._db() as db:
            items=[]
            for node in db.find("resources"):
                item=_attrs(node); item["kind"]=node.tag
                items.append(item)
        return sorted(items,key=lambda item:(item.get("kind", ""),item.get("name", "").casefold()))

    def resource_by_id(self, resource_id):
        return next((item for item in self.resources() if item.get("id")==int(resource_id)),None)

    def create_resource(self, *, kind, code, name, specialty="", plate="", capacity_kg=0,
                        quantity=1, state="available", availability_start=None,
                        availability_end=None, notes="", actor_id=None):
        with self._db() as db:
            if db.get("resources",code) is not None:
                return None
            identifier=db.next_id("resources")
            attrs={"id":str(identifier),"code":code,"name":name,"quantity":str(int(quantity)),
                "state":state,"active":"true","notes":notes[:500]}
            if specialty: attrs["specialty"]=specialty[:100]
            if plate: attrs["plate"]=plate[:40]
            if kind=="bin": attrs["capacityKg"]=str(capacity_kg)
            if availability_start: attrs["availabilityStart"]=availability_start
            if availability_end: attrs["availabilityEnd"]=availability_end
            db.put("resources",code,ET.Element(kind,attrs))
        BaseXIdentityStore().log_audit(actor_id,"create","resource",identifier,kind)
        return {"id":identifier}

    def update_resource(self, resource_id, *, name, specialty, plate, state, quantity,
                        capacity_kg, availability_start, availability_end, notes, actor_id):
        with self._db() as db:
            node=next((item for item in db.find("resources") if item.get("id")==str(int(resource_id))),None)
            if node is None: return None
            node.set("name",name)
            if node.tag=="worker" and specialty: node.set("specialty",specialty)
            elif node.get("specialty") is not None: del node.attrib["specialty"]
            if node.tag=="tractor" and plate: node.set("plate",plate)
            elif node.get("plate") is not None: del node.attrib["plate"]
            node.set("state",state); node.set("quantity",str(int(quantity))); node.set("notes",notes[:500])
            node.set("availabilityStart",availability_start) if availability_start else node.attrib.pop("availabilityStart",None)
            node.set("availabilityEnd",availability_end) if availability_end else node.attrib.pop("availabilityEnd",None)
            if node.tag=="bin": node.set("capacityKg",str(capacity_kg))
            db.put("resources",node.get("code"),node)
        BaseXIdentityStore().log_audit(actor_id,"update","resource",int(resource_id),state)
        return {"id":int(resource_id),"state":state}

    def delete_resource(self, resource_id, actor_id):
        with self._db() as db:
            node=next((item for item in db.find("resources") if item.get("id")==str(int(resource_id))),None)
            if node is None: return "missing"
            code=node.get("code")
            for tour in db.find("tours"):
                if any(item.get("resourceRef")==code for item in tour.findall("assignment")):
                    return "linked"
            for collection,attr in (("deliveries","binId"),("harvest_entries","binId")):
                if any(item.get(attr)==str(int(resource_id)) for item in db.find(collection)):
                    return "linked"
            for block in db.find("resource_blocks",resourceId=int(resource_id)):
                db.delete("resource_blocks",block.get("id"))
            db.delete("resources",code)
        BaseXIdentityStore().log_audit(actor_id,"delete","resource",int(resource_id),code)
        return "deleted"

    def assign_resources(self, tour_id, assignments, actor_id):
        with self._db() as db:
            tour=db.get("tours",int(tour_id))
            if tour is None or tour.get("status")!="planned": return {"error":"tour"}
            day=tour.get("scheduledDate", "")
            all_resources={item.get("code"):item for item in db.find("resources")}
            tours=db.find("tours")
            blocks=db.find("resource_blocks")
            for item in assignments:
                resource=next((node for node in all_resources.values() if node.get("id")==str(item["resource_id"])),None)
                if resource is None or resource.get("active")!="true" or resource.get("state")!="available":
                    return {"error":"unavailable"}
                start=resource.get("availabilityStart"); end=resource.get("availabilityEnd")
                if start and day<start or end and day>end:
                    return {"error":"availability","name":resource.get("name")}
                if any(block.get("resourceId")==str(item["resource_id"]) and block.get("startDate","")<=day<=block.get("endDate","") for block in blocks):
                    return {"error":"blocked","name":resource.get("name")}
                code=resource.get("code")
                for other in tours:
                    if other.get("id")==str(int(tour_id)) or other.get("scheduledDate")!=day or other.get("status") in ("completed","cancelled"):
                        continue
                    if any(assignment.get("resourceRef")==code for assignment in other.findall("assignment")):
                        return {"error":"conflict","name":resource.get("name")}
                if resource.tag=="equipment":
                    used=sum(int(assignment.get("quantity","0")) for other in tours
                        if other.get("id")!=str(int(tour_id)) and other.get("scheduledDate")==day
                        and other.get("status") not in ("completed","cancelled")
                        for assignment in other.findall("assignment") if assignment.get("resourceRef")==code)
                    if used+item["quantity"]>int(resource.get("quantity","1")):
                        return {"error":"quantity","name":resource.get("name")}
            for node in tour.findall("assignment")+tour.findall("delivery"):
                tour.remove(node)
            for item in assignments:
                resource=next(node for node in all_resources.values() if node.get("id")==str(item["resource_id"]))
                ET.SubElement(tour,"assignment",{"resourceRef":resource.get("code"),"quantity":str(item["quantity"])})
                if resource.tag=="bin":
                    delivery=ET.Element("delivery",{"tourId":str(int(tour_id)),"binId":str(item["resource_id"]),
                        "status":"in_transit","createdAt":datetime.now().astimezone().isoformat()})
                    delivery_id=db.put_next_id("deliveries",delivery)
                    delivery.set("id",str(delivery_id))
                    # Link the collection record to the tour for tour and calendar views.
                    ET.SubElement(tour,"delivery",{"ref":str(delivery_id)})
            tour.set("updatedAt",datetime.now().astimezone().isoformat())
            db.put("tours",int(tour_id),tour)
        BaseXIdentityStore().log_audit(actor_id,"assign","tour",int(tour_id),str(assignments))
        return {"tour_id":int(tour_id),"count":len(assignments)}

    def harvest_entry(self, *, tour_id, harvest_id, quantity_kg, bin_id, actor):
        with self._db() as db:
            tour=db.get("tours",int(tour_id))
            if tour is None or tour.get("status")!="in_progress" or (actor["role"]=="team_lead" and tour.get("leadUserId")!=str(int(actor["id"]))):
                return {"error":"tour"}
            harvest=db.get("harvests",int(harvest_id))
            if harvest is None or not any(ref.get("ref")==str(int(harvest_id)) for ref in tour.findall("harvestRef")):
                return {"error":"harvest"}
            selected_bin=None
            if bin_id:
                assigned=next((resource for item in tour.findall("assignment") for resource in db.find("resources",code=item.get("resourceRef"))
                               if resource.get("id")==str(int(bin_id)) and resource.tag=="bin"),None)
                if assigned is None: return {"error":"bin"}
                selected_bin=assigned
                capacity=float(selected_bin.get("capacityKg",0))
                used=sum(float(item.get("quantityKg",0)) for item in db.find("harvest_entries",tourId=int(tour_id),binId=int(bin_id)))
                if used+quantity_kg>capacity:
                    return {"error":"capacity"}
            now=datetime.now().astimezone().isoformat()
            attrs={"tourId":str(int(tour_id)),"harvestId":str(int(harvest_id)),
                "orchardId":harvest.get("orchardId"),"quantityKg":str(quantity_kg),
                "recordedBy":str(int(actor["id"])),"recordedAt":now}
            if bin_id: attrs["binId"]=str(int(bin_id))
            entry=ET.Element("harvestEntry",attrs)
            identifier=db.put_next_id("harvest_entries",entry)
            owner_id=int(harvest.get("ownerId"))
        BaseXIdentityStore().notify_user(owner_id,"Récolte enregistrée",f"{quantity_kg:g} kg saisis.","/tracking")
        BaseXIdentityStore().log_audit(actor["id"],"record","harvest_entry",identifier,f"{quantity_kg:g} kg")
        return {"id":identifier,"warning":""}

    def deliveries(self):
        with self._db() as db:
            deliveries=[_attrs(item) for item in db.find("deliveries")]
            resources={int(item.get("id")):_attrs(item) for item in db.find("resources")}
            tours={int(item.get("id")):_attrs(item) for item in db.find("tours")}
        for item in deliveries:
            resource=resources.get(item.get("bin_id"),{}); tour=tours.get(item.get("tour_id"),{})
            item["bin_code"]=resource.get("code"); item["bin_name"]=resource.get("name")
            item["scheduled_date"]=tour.get("scheduled_date")
        return sorted(deliveries,key=lambda item:(item.get("created_at", ""),item.get("id",0)),reverse=True)

    def receive_delivery(self, delivery_id, receiver_id):
        with self._db() as db:
            node=db.get("deliveries",int(delivery_id))
            if node is None or node.get("status")!="in_transit": return False
            node.set("status","received"); node.set("arrivedAt",datetime.now().astimezone().isoformat())
            node.set("receivedBy",str(int(receiver_id))); db.put("deliveries",int(delivery_id),node)
        BaseXIdentityStore().log_audit(receiver_id,"receive","delivery",int(delivery_id),"")
        return True

    def weigh_delivery(self, delivery_id, *, weight_kg, quality, notes, actor_id):
        with self._db() as db:
            node=db.get("deliveries",int(delivery_id))
            if node is None or node.get("status")!="received": return False
            node.set("weightKg",str(weight_kg)); node.set("quality",quality); node.set("notes",notes[:500])
            db.put("deliveries",int(delivery_id),node)
        BaseXIdentityStore().log_audit(actor_id,"weigh","delivery",int(delivery_id),f"{weight_kg:g} kg")
        return True

    def calendar(self):
        with self._db() as db:
            resources=[_attrs(item) | {"kind":item.tag} for item in db.find("resources")]
            tours=[item for item in db.find("tours")]
            blocks=[_attrs(item) for item in db.find("resource_blocks")]
        assignments=[]
        for resource in resources:
            resource_id=resource.get("id")
            related=[]
            for tour in tours:
                for item in tour.findall("assignment"):
                    if item.get("resourceRef")==resource.get("code"):
                        related.append({"resource_id":resource_id,"name":resource.get("name"),
                            "kind":resource.get("kind"),"tour_id":int(tour.get("id")),
                            "scheduled_date":tour.get("scheduledDate"),"status":tour.get("status"),
                            "quantity":int(item.get("quantity","1"))})
            assignments.extend(related or [{"resource_id":resource_id,"name":resource.get("name"),
                "kind":resource.get("kind"),"tour_id":None,"scheduled_date":None,"status":None,"quantity":None}])
        resource_names={item.get("id"):item.get("name") for item in resources}
        for block in blocks:
            block["resource_name"]=resource_names.get(block.get("resource_id"))
        return {"assignments":sorted(assignments,key=lambda item:(item.get("kind", ""),item.get("name", ""),item.get("scheduled_date") or "")),
                "blocks":sorted(blocks,key=lambda item:(item.get("start_date", ""),item.get("id",0)))}

    def block_resource(self, *, resource_id, start_date, end_date, reason, actor_id):
        with self._db() as db:
            resource=next((item for item in db.find("resources") if item.get("id")==str(int(resource_id))),None)
            if resource is None or resource.get("active")!="true": return {"error":"missing"}
            for tour in db.find("tours"):
                if tour.get("status") in ("completed","cancelled") or not start_date<=tour.get("scheduledDate","")<=end_date:
                    continue
                if any(item.get("resourceRef")==resource.get("code") for item in tour.findall("assignment")):
                    return {"error":"assigned"}
            block=ET.Element("resourceBlock",{"resourceId":str(int(resource_id)),"startDate":start_date,
                "endDate":end_date,"reason":reason[:500],"createdAt":datetime.now().astimezone().isoformat()})
            identifier=db.put_next_id("resource_blocks",block)
        BaseXIdentityStore().log_audit(actor_id,"block","resource",int(resource_id),reason)
        return {"id":identifier}

    def dashboard(self, user):
        with self._db() as db:
            orchards=[_attrs(item) for item in db.find("orchards")]
            harvests=[_attrs(item) for item in db.find("harvests")]
            alerts=[_attrs(item) for item in db.find("alerts")]
            tours=[_attrs(item) for item in db.find("tours")]
            deliveries=[_attrs(item) for item in db.find("deliveries")]
            notifications=[_attrs(item) for item in db.find("notifications",userId=int(user["id"]))]
        if user["role"]=="farmer":
            orchards=[item for item in orchards if item.get("owner_id")==user["id"]]
            harvests=[item for item in harvests if item.get("owner_id")==user["id"]]
            alerts=[item for item in alerts if item.get("owner_id")==user["id"]]
        return {"orchards":len(orchards),
            "open_harvests":sum(item.get("status") in ("pending_review","approved","scheduled") for item in harvests),
            "open_alerts":sum(item.get("status")!="treated" for item in alerts),
            "completed_harvests":sum(item.get("status")=="completed" for item in harvests),
            "unread_notifications":sum(not item.get("read_at") for item in notifications),
            "active_tours":sum(item.get("status") in ("planned","in_progress") for item in tours),
            "deliveries":sum(item.get("status")=="in_transit" for item in deliveries)}

    def performance_metrics(self, period):
        today=date.today()
        if period=="month": start=today-timedelta(days=30)
        elif period=="season": start=date(today.year if today.month>=10 else today.year-1,10,1)
        elif period=="all": start=None
        else: raise ValueError("Période de tableau de bord invalide.")
        with self._db() as db:
            entries=[_attrs(item) for item in db.find("harvest_entries")]
            orchards={int(item.get("id")):_attrs(item) for item in db.find("orchards")}
            tours=[_attrs(item) for item in db.find("tours")]
            resources={int(item.get("id")):_attrs(item) | {"kind":item.tag} for item in db.find("resources")}
        if start:
            entries=[item for item in entries if item.get("recorded_at", "")[:10]>=start.isoformat()]
        total_kg=sum(float(item.get("quantity_kg",0)) for item in entries)
        orchard_areas={item.get("orchard_id"):float(orchards[item["orchard_id"]].get("area_ha",0))
                       for item in entries if item.get("orchard_id") in orchards}
        total_area=sum(orchard_areas.values())
        durations=[]
        completed=[]
        for tour in tours:
            if tour.get("status")!="completed" or not tour.get("completed_at"):
                continue
            if start and tour["completed_at"][:10]<start.isoformat():
                continue
            completed.append(tour)
            try:
                seconds=(datetime.fromisoformat(tour["completed_at"])-datetime.fromisoformat(tour["started_at"])).total_seconds()
                if seconds>=0: durations.append(seconds/3600)
            except (TypeError,ValueError):
                continue
        fills={}
        for entry in entries:
            resource=resources.get(entry.get("bin_id"),{})
            capacity=float(resource.get("capacity_kg",0) or 0)
            if resource.get("kind")=="bin" and capacity>0:
                key=(entry.get("tour_id"),entry.get("bin_id"))
                fills[key]=fills.get(key,0)+float(entry.get("quantity_kg",0))
        fill_values=[used/float(resources[bin_id]["capacity_kg"])*100 for (_tour_id,bin_id),used in fills.items()
                     if bin_id in resources and float(resources[bin_id].get("capacity_kg",0) or 0)>0]
        week_start=today-timedelta(days=35); week_start-=timedelta(days=week_start.weekday())
        weekly={(week_start+timedelta(weeks=i)).isoformat():0.0 for i in range(6)}
        for item in entries:
            try:
                day=date.fromisoformat(item.get("recorded_at","")[:10]); monday=day-timedelta(days=day.weekday())
                if monday.isoformat() in weekly: weekly[monday.isoformat()]+=float(item.get("quantity_kg",0))
            except (TypeError,ValueError):
                continue
        return {"period":period,"start_date":start.isoformat() if start else None,"end_date":today.isoformat(),
            "harvested_kg":total_kg,"yield_kg_ha":total_kg/total_area if total_area else None,
            "orchards_measured":len(orchard_areas),"average_delay_hours":sum(durations)/len(durations) if durations else None,
            "completed_tours":len(completed),"bin_fill_percent":sum(fill_values)/len(fill_values) if fill_values else None,
            "bins_measured":len(fill_values),"weekly":[{"week_start":day,"harvested_kg":round(kg,1)} for day,kg in weekly.items()],
            "has_data":bool(entries or completed)}

    def harvest_history(self, harvest_id):
        with self._db() as db:
            node=db.get("harvests",int(harvest_id))
            if node is None:
                return None
            users={int(item.get("id")):_attrs(item) for item in db.find("users")}
            events=[]
            for entry in node.findall("history"):
                event=_attrs(entry)
                actor=users.get(event.get("actor_id"),{})
                events.append({"status":event.get("status"),"note":event.get("note",""),
                    "created_at":event.get("created_at"),"actor_name":actor.get("name")})
            return events

    def decide_harvest(self, harvest_id, *, status, note, actor_id):
        now=datetime.now().astimezone().isoformat()
        with self._db() as db:
            node=db.get("harvests",int(harvest_id))
            if node is None or node.get("status")!="pending_review":
                return None
            node.set("status",status)
            node.set("decisionNote",note)
            node.set("reviewedBy",str(int(actor_id)))
            node.set("reviewedAt",now)
            node.set("updatedAt",now)
            ET.SubElement(node,"history",{"status":status,"actorId":str(int(actor_id)),
                "note":note or "Demande acceptée.","createdAt":now})
            db.put("harvests",int(harvest_id),node)
            return _attrs(node)

    def orchards_owned_by(self, user_id):
        with self._db() as db:
            return [self._orchard(node) for node in db.find("orchards", ownerId=int(user_id))]

    def create_orchard(self, *, owner_id, owner_email, name, latitude, longitude, area_ha,
                       variety, tree_count, publicly_visible, plot_code="P1"):
        now = datetime.now().astimezone().isoformat()
        orchard = ET.Element("orchard", {
            "id": "1", "ownerId": str(int(owner_id)), "ownerEmail": owner_email,
            "name": name, "latitude": str(latitude), "longitude": str(longitude),
            "areaHa": str(area_ha), "variety": variety, "treeCount": str(int(tree_count)),
            "status": "available", "publiclyVisible": "true" if publicly_visible else "false",
            "createdAt": now, "updatedAt": now,
        })
        plots = ET.SubElement(orchard, "plots")
        with self._db() as db:
            plot_id = db.next_id("plots")
            ET.SubElement(plots, "plot", {"id": str(plot_id), "number": plot_code, "areaHa": str(area_ha),
                                      "variety": variety, "treeCount": str(int(tree_count))})
            identifier = db.put_next_id("orchards", orchard)
            return self._orchard(db.get("orchards", identifier))

    def update_plot_boundary(self, plot_id, owner_id, points):
        with self._db() as db:
            for orchard in db.find("orchards"):
                if orchard.get("ownerId") != str(int(owner_id)):
                    continue
                plots = orchard.find("plots")
                if plots is None:
                    continue
                plot = next((item for item in plots.findall("plot")
                             if item.get("id") == str(int(plot_id))), None)
                if plot is None:
                    continue
                previous = plot.find("boundary")
                if previous is not None:
                    plot.remove(previous)
                boundary = ET.SubElement(plot, "boundary")
                for latitude, longitude in points:
                    ET.SubElement(boundary, "point", {"latitude": str(latitude),
                                                       "longitude": str(longitude)})
                db.put("orchards", orchard.get("id"), orchard)
                return plot.get("number")
            return None

    def set_orchard_status(self, orchard_id, status, publicly_visible):
        with self._db() as db:
            orchard = db.get("orchards", int(orchard_id))
            if orchard is None:
                return None
            orchard.set("status", status)
            orchard.set("publiclyVisible", "true" if publicly_visible else "false")
            orchard.set("updatedAt", datetime.now().astimezone().isoformat())
            db.put("orchards", int(orchard_id), orchard)
            return _attrs(orchard)

    def team_lead_has_active_orchard(self, user_id, orchard_id):
        with self._db() as db:
            harvest_ids = {int(item.get("id")) for item in db.find("harvests")
                           if item.get("orchardId") == str(int(orchard_id))}
            if not harvest_ids:
                return False
            for tour in db.find("tours", leadUserId=int(user_id), status="in_progress"):
                if any(item.get("ref", "").isdigit() and int(item.get("ref")) in harvest_ids
                       for item in tour.findall("harvestRef")):
                    return True
            return False

    def team_lead_has_harvest(self, user_id, harvest_id):
        with self._db() as db:
            for tour in db.find("tours", leadUserId=int(user_id)):
                if any(ref.get("ref")==str(int(harvest_id)) for ref in tour.findall("harvestRef")):
                    return True
            return False

    def harvests_for_user(self, user):
        """Joint les demandes XML à leurs vergers, agriculteurs et tournées."""
        with self._db() as db:
            harvests = [_attrs(item) for item in db.find("harvests")]
            orchards = {int(item.get("id")): _attrs(item) for item in db.find("orchards")}
            users = {int(item.get("id")): _attrs(item) for item in db.find("users")}
            tours = []
            for node in db.find("tours"):
                item = _attrs(node)
                item["harvest_refs"] = {int(ref.get("ref")) for ref in node.findall("harvestRef")
                                        if (ref.get("ref") or "").isdigit()}
                tours.append(item)

        if user["role"] == "farmer":
            harvests = [item for item in harvests if item.get("owner_id") == user["id"]]
        elif user["role"] == "team_lead":
            assigned = {harvest_id for tour in tours if tour.get("lead_user_id") == user["id"]
                        for harvest_id in tour["harvest_refs"]}
            harvests = [item for item in harvests if item.get("id") in assigned]
        result = []
        for harvest in harvests:
            orchard = orchards.get(harvest.get("orchard_id"), {})
            farmer = users.get(harvest.get("owner_id"), {})
            related = [tour for tour in tours if harvest.get("id") in tour["harvest_refs"]]
            related.sort(key=lambda item: item.get("scheduled_date", ""), reverse=True)
            current = related[0] if related else {}
            result.append(harvest | {"orchard_name": orchard.get("name"),
                "farmer_name": farmer.get("name"), "scheduled_date": current.get("scheduled_date"),
                "tour_status": current.get("status")})
        return sorted(result, key=lambda item: item.get("desired_date", ""), reverse=True)

    def visible_orchards(self, user):
        """Construit la carte avec maturité, parcelles et récolte la plus récente."""
        with self._db() as db:
            orchards = [_attrs(node) | {"_node": node} for node in db.find("orchards")]
            users = {int(item.get("id")): _attrs(item) for item in db.find("users")}
            varieties = {item.get("name", "").casefold(): _attrs(item)
                         for item in db.find("varieties")}
            maturities = [_attrs(item) for item in db.find("maturity_measurements")]
            weather = [_attrs(item) for item in db.find("weather_measurements")]
            harvests = [_attrs(item) | {"_node": item} for item in db.find("harvests")]
            tours = [_attrs(item) | {"_node": item} for item in db.find("tours")]
            settings = db.get("settings", "settings")

        try:
            setting = next(item.get("value") for item in settings.findall("setting")
                           if item.get("key") == "maturity_threshold")
            default_optimal = float(setting)
        except (AttributeError, StopIteration, TypeError, ValueError):
            default_optimal = .72

        if user is None:
            orchards = [item for item in orchards if item.get("publicly_visible")]
        elif user["role"] == "farmer":
            orchards = [item for item in orchards
                        if item.get("owner_id") == user["id"] or item.get("publicly_visible")]

        weather_role = bool(user and user["role"] in
                            ("farmer", "collection_manager", "team_lead", "admin"))
        public_fields = {"id", "name", "latitude", "longitude", "area_ha", "variety", "status",
                         "maturity_score", "maturity_optimal", "maturity_uses_variety_optimum",
                         "maturity_observed_at", "harvest_status", "harvest_date", "plot_count",
                         "plot_area_ha", "plots"}
        result = []
        for orchard in orchards:
            node = orchard.pop("_node")
            orchard_id = orchard["id"]
            owner = users.get(orchard.get("owner_id"), {})
            orchard["owner_name"] = owner.get("name", "")

            recent_measurements = [item for item in maturities if item.get("orchard_id") == orchard_id]
            recent_measurements.sort(key=lambda item: (item.get("observed_at", ""), item.get("id", 0)), reverse=True)
            if recent_measurements:
                orchard["maturity_score"] = recent_measurements[0].get("score")
                orchard["maturity_observed_at"] = recent_measurements[0].get("observed_at")
            variety = varieties.get(str(orchard.get("variety", "")).casefold())
            orchard["maturity_optimal"] = variety.get("optimal_maturity") if variety else default_optimal
            orchard["maturity_uses_variety_optimum"] = bool(variety)

            related_harvests = [item for item in harvests
                                if item.get("orchard_id") == orchard_id and item.get("status") != "cancelled"]
            related_harvests.sort(key=lambda item: (item.get("updated_at", ""), item.get("id", 0)), reverse=True)
            current_harvest = related_harvests[0] if related_harvests else None
            orchard["harvest_status"] = current_harvest.get("status") if current_harvest else "not_scheduled"
            orchard["harvest_date"] = current_harvest.get("desired_date") if current_harvest else None

            plot_container = node.find("plots")
            plot_nodes = plot_container.findall("plot") if plot_container is not None else []
            orchard["plot_count"] = len(plot_nodes)
            orchard["plot_area_ha"] = sum(float(plot.get("areaHa", 0)) for plot in plot_nodes)
            orchard["plots"] = [self._plot(plot) for plot in plot_nodes]

            orchard["can_update_status"] = bool(user and user["role"] == "team_lead" and any(
                tour.get("lead_user_id") == user["id"] and tour.get("status") == "in_progress"
                and any(harvest.get("id") in self._harvest_refs(tour["_node"])
                        and harvest.get("orchard_id") == orchard_id for harvest in harvests)
                for tour in tours))
            if weather_role:
                observations = [item for item in weather if item.get("orchard_id") == orchard_id]
                observations.sort(key=lambda item: (item.get("observed_at", ""), item.get("id", 0)), reverse=True)
                latest = observations[0] if observations else {}
                orchard["weather_rain_mm"] = latest.get("rain_mm")
                orchard["weather_temperature_c"] = latest.get("temperature_c")
                orchard["weather_observed_at"] = latest.get("observed_at")

            is_mine = bool(user and user["role"] == "farmer" and orchard.get("owner_id") == user["id"])
            orchard["is_mine"] = is_mine
            orchard.pop("owner_email", None)
            if user is None or (user["role"] == "farmer" and not is_mine):
                orchard = {key: value for key, value in orchard.items() if key in public_fields}
            else:
                orchard.pop("owner_id", None)
            result.append(orchard)
        return sorted(result, key=lambda item: item.get("name", "").casefold())

    @staticmethod
    def _orchard(node):
        orchard = _attrs(node)
        result = {key: orchard.get(key) for key in (
            "id", "name", "latitude", "longitude", "area_ha", "variety", "tree_count",
            "status", "maturity_score", "publicly_visible")}
        result.update(owner_id=orchard.get("owner_id"), created_at=orchard.get("created_at"),
                      updated_at=orchard.get("updated_at"))
        return result

    @staticmethod
    def _plot(node):
        boundary = node.find("boundary")
        points = [] if boundary is None else [
            {"latitude": float(point.get("latitude")), "longitude": float(point.get("longitude"))}
            for point in boundary.findall("point")]
        return {"id": int(node.get("id")) if (node.get("id") or "").isdigit() else None,
                "code": node.get("number"), "area_ha": float(node.get("areaHa", 0)),
                "variety": node.get("variety"), "tree_count": int(node.get("treeCount", 0)),
                "boundary": points}

    @staticmethod
    def _harvest_refs(tour):
        return {int(item.get("ref")) for item in tour.findall("harvestRef") if item.get("ref", "").isdigit()}
