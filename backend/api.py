import json, math, os, re, secrets, ssl, sys, urllib.request, urllib.error, uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from . import config, database, security, xml_service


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
def need(u,*roles):
    security.require_user(u)
    if roles and u["role"] not in roles: raise APIError(403,"Votre profil ne permet pas cette action.")
def orchard(db,oid,u):
    r=db.execute("SELECT * FROM orchards WHERE id=?",(oid,)).fetchone()
    if not r or (u["role"]=="farmer" and r["owner_id"]!=u["id"]): raise APIError(404,"Verger introuvable.")
    return r
def visible_orchards(u):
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
                try: boundary=json.loads(plot["geometry_json"]) if plot["geometry_json"] else None
                except (TypeError,ValueError): boundary=None
                item["plots"].append({"id":plot["id"],"code":plot["code"],"area_ha":float(plot["area_ha"]),
                                      "variety":plot["variety"],"tree_count":plot["tree_count"],"boundary":boundary})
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
    with database.connect() as db:
        q="""SELECT a.*,o.name orchard_name,u.name farmer_name FROM alerts a
             JOIN orchards o ON o.id=a.orchard_id JOIN users u ON u.id=a.owner_id"""
        if u["role"]=="farmer": q+=" WHERE a.owner_id=?"; args=(u["id"],)
        else: need(u,"collection_manager","admin"); args=()
        return rows(db.execute(q+" ORDER BY a.created_at DESC",args).fetchall())
def tours(u):
    need(u)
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
    if path=="/api/auth/login" and method=="POST":
        email=txt(body,"email",limit=254).lower(); password=txt(body,"password",limit=200)
        with database.connect() as db:
            r=db.execute("SELECT * FROM users WHERE lower(email)=?",(email,)).fetchone()
            if not r or not r["active"]: raise APIError(401,"Identifiants incorrects ou compte inactif.")
            if r["locked_until"] and datetime.fromisoformat(r["locked_until"])>datetime.now(timezone.utc):
                raise APIError(423,"Compte bloqué temporairement.")
            if not security.verify_password(password,r["password_hash"],r["salt"]):
                n=r["failed_attempts"]+1; lock=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat() if n>=5 else None
                db.execute("UPDATE users SET failed_attempts=?,locked_until=? WHERE id=?",(n,lock,r["id"]))
                raise APIError(401,"Identifiants incorrects.")
            db.execute("UPDATE users SET failed_attempts=0,locked_until=NULL WHERE id=?",(r["id"],))
        st,csrf,expiry=security.issue_session(r["id"])
        return {"user":{"id":r["id"],"name":r["name"],"email":r["email"],"role":r["role"]},"csrf":csrf,"token":st,"expires_at":expiry}
    if path=="/api/auth/logout" and method=="POST":
        security.revoke_session(token); return {"ok":True}
    if path=="/api/registration-requests" and method=="POST":
        name=txt(body,"name",limit=140); email=txt(body,"email",limit=254).lower()
        if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$",email): raise APIError(400,"Adresse e-mail invalide.")
        with database.connect() as db:
            if db.execute("SELECT 1 FROM users WHERE lower(email)=?",(email,)).fetchone(): raise APIError(409,"Adresse déjà utilisée.")
            if db.execute("SELECT 1 FROM registration_requests WHERE lower(email)=? AND status='pending'",(email,)).fetchone():
                raise APIError(409,"Une demande d’adhésion est déjà en attente pour cette adresse.")
            cur=db.execute("INSERT INTO registration_requests(name,email,phone,orchard_summary) VALUES(?,?,?,?)",
                           (name,email,txt(body,"phone",False,40),txt(body,"orchard_summary",True,1000)))
            notify_role(db,"admin","Demande d'adhésion",f"Nouvelle demande de {name}.","/accounts")
            return {"id":cur.lastrowid,"status":"pending"}
    if path in ("/api/public/info","/api/public/help") and method=="GET":
        return {"name":"OliveConnect","region":"Sfax","description":"Plateforme coopérative de gestion des vergers, récoltes, alertes, tournées et réceptions.",
                "help":["Demandez votre compte depuis la page Inscription.","Les récoltes passent par examen et validation avant planification.",
                        "L'agriculteur ne voit que ses propres données privées.","L'aide IA fonctionne après configuration d'une clé côté serveur."]}
    if path=="/api/orchards/mine" and method=="GET":
        need(user,"farmer")
        with database.connect() as db:
            return rows(db.execute("SELECT id,name,latitude,longitude,area_ha,variety,tree_count,status,maturity_score,publicly_visible FROM orchards WHERE owner_id=? ORDER BY name",(user["id"],)).fetchall())
    if path in ("/api/map","/api/orchards") and method=="GET": return visible_orchards(user)
    if path=="/api/orchards" and method=="POST":
        need(user,"farmer")
        name=txt(body,"name",limit=140); lat=num(body,"latitude",-90,90); lon=num(body,"longitude",-180,180)
        area=num(body,"area_ha",.01,1e6); variety=txt(body,"variety",limit=100); trees=int(body.get("tree_count",0))
        with database.connect() as db:
            c=db.execute("""INSERT INTO orchards(owner_id,name,latitude,longitude,area_ha,variety,tree_count,publicly_visible)
                            VALUES(?,?,?,?,?,?,?,?)""",(user["id"],name,lat,lon,area,variety,trees,int(bool(body.get("publicly_visible")))))
            db.execute("INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count) VALUES(?,?,?,?,?)",
                       (c.lastrowid,txt(body,"plot_code",False,40) or "P1",area,variety,trees))
            audit(db,user,"create","orchard",c.lastrowid,name)
            return dict(db.execute("SELECT * FROM orchards WHERE id=?",(c.lastrowid,)).fetchone())
    if len(p)==3 and p[1]=="orchards" and method=="PATCH":
        need(user,"farmer","collection_manager","team_lead","admin"); oid=int(p[2])
        with database.connect() as db:
            o=orchard(db,oid,user)
            status=body.get("status",o["status"])
            if status not in ("available","planned","in_progress","completed","attention"): raise APIError(400,"Statut invalide.")
            public=int(bool(body.get("publicly_visible",o["publicly_visible"])))
            db.execute("UPDATE orchards SET status=?,publicly_visible=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,public,oid))
            audit(db,user,"update-status","orchard",oid,status)
            return {"id":oid,"status":status}
    if path=="/api/staff" and method=="GET":
        need(user,"collection_manager","admin")
        role=query.get("role",["team_lead"])[0]
        if role!="team_lead": raise APIError(400,"Profil de recherche invalide.")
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
        with database.connect() as db:
            o=orchard(db,oid,user)
            c=db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg) VALUES(?,?,?,?,?)",
                         (oid,user["id"],typ,day,kg))
            notify_role(db,"collection_manager","Nouvelle demande",f"Récolte déclarée pour {o['name']}.","/harvests")
            audit(db,user,"create","harvest",c.lastrowid,typ)
            return {"id":c.lastrowid,"status":"pending_review"}
    if len(p)==4 and p[1]=="harvests" and p[3]=="decision" and method=="PATCH":
        need(user,"collection_manager","admin"); hid=int(p[2]); decision=body.get("decision")
        if decision not in ("approved","rejected"): raise APIError(400,"Décision invalide.")
        note=txt(body,"note",decision=="rejected",1000)
        with database.connect() as db:
            h=db.execute("SELECT * FROM harvest_requests WHERE id=? AND status='pending_review'",(hid,)).fetchone()
            if not h: raise APIError(409,"Demande non disponible.")
            db.execute("UPDATE harvest_requests SET status=?,decision_note=?,reviewed_by=?,reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                       (decision,note,user["id"],hid))
            notify(db,h["owner_id"],"Décision de récolte","Demande acceptée." if decision=="approved" else f"Demande refusée : {note}","/harvests")
            audit(db,user,decision,"harvest",hid,note)
            return {"id":hid,"status":decision}
    if len(p)==3 and p[1]=="harvests" and method=="PATCH":
        need(user,"farmer"); hid=int(p[2])
        with database.connect() as db:
            h=db.execute("SELECT * FROM harvest_requests WHERE id=? AND owner_id=?",(hid,user["id"])).fetchone()
            if not h: raise APIError(404,"Collecte introuvable.")
            t=db.execute("SELECT t.status FROM tours t JOIN tour_harvests x ON x.tour_id=t.id WHERE x.harvest_id=?",(hid,)).fetchone()
            if t and t["status"] in ("in_progress","completed"): raise APIError(409,"Tournée déjà démarrée.")
            if body.get("action")=="cancel":
                db.execute("UPDATE harvest_requests SET status='cancelled' WHERE id=?",(hid,)); db.execute("DELETE FROM tour_harvests WHERE harvest_id=?",(hid,))
                notify_role(db,"collection_manager","Collecte annulée",f"Demande {hid} annulée.","/harvests")
                audit(db,user,"cancel","harvest",hid,"Demande annulée par l’agriculteur.")
                return {"id":hid,"status":"cancelled"}
            if h["status"] not in ("pending_review","approved","scheduled"): raise APIError(409,"Collecte non modifiable.")
            day=dte(body.get("desired_date",h["desired_date"]),"desired_date",True)
            kg=num({"kg":body.get("estimated_kg",h["estimated_kg"])},"kg",1,1e8)
            db.execute("UPDATE harvest_requests SET desired_date=?,estimated_kg=?,status='pending_review',updated_at=CURRENT_TIMESTAMP WHERE id=?",(day,kg,hid))
            notify_role(db,"collection_manager","Collecte modifiée",f"Demande {hid} modifiée.","/harvests")
            audit(db,user,"update","harvest",hid,json.dumps({"desired_date":day,"estimated_kg":kg},ensure_ascii=False))
            return {"id":hid,"status":"pending_review"}
    if path=="/api/alerts" and method=="GET": need(user); return alerts(user)
    if path=="/api/alerts" and method=="POST":
        need(user,"farmer"); oid=int(body.get("orchard_id",0)); typ=txt(body,"alert_type",limit=60); desc=txt(body,"description",limit=1600)
        with database.connect() as db:
            o=orchard(db,oid,user); lat=num(body,"latitude",-90,90,o["latitude"]); lon=num(body,"longitude",-180,180,o["longitude"])
            c=db.execute("INSERT INTO alerts(orchard_id,owner_id,alert_type,description,latitude,longitude) VALUES(?,?,?,?,?,?)",
                         (oid,user["id"],typ,desc,lat,lon))
            db.execute("INSERT INTO alert_history(alert_id,actor_id,status,note) VALUES(?,?,'new','Signalement initial')",(c.lastrowid,user["id"]))
            notify_role(db,"collection_manager","Nouvelle alerte",f"{typ} signalée pour {o['name']}.","/alerts")
            return {"id":c.lastrowid,"status":"new"}
    if len(p)==4 and p[1]=="alerts" and p[3]=="treat" and method=="PATCH":
        need(user,"collection_manager","admin"); aid=int(p[2]); status=body.get("status","in_progress"); action=txt(body,"action",status=="treated",800)
        if status not in ("in_progress","treated"): raise APIError(400,"Statut d'alerte invalide.")
        with database.connect() as db:
            a=db.execute("SELECT * FROM alerts WHERE id=?",(aid,)).fetchone()
            if not a: raise APIError(404,"Alerte introuvable.")
            db.execute("UPDATE alerts SET status=?,action=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,action,aid))
            db.execute("INSERT INTO alert_history(alert_id,actor_id,status,note) VALUES(?,?,?,?)",(aid,user["id"],status,action))
            notify(db,a["owner_id"],"Alerte mise à jour",action,"/alerts")
            return {"id":aid,"status":status}
    if path=="/api/maturity/check" and method=="POST":
        need(user,"collection_manager","admin"); ids=[int(x) for x in body.get("harvest_ids",[])]
        with database.connect() as db: return {"issues":maturity_issues(db,ids)}
    if path=="/api/tours" and method=="GET": return tours(user)
    if path=="/api/tours" and method=="POST":
        need(user,"collection_manager","admin"); ids=[int(x) for x in body.get("harvest_ids",[])]
        if not ids or len(ids)!=len(set(ids)): raise APIError(400,"Sélectionnez des demandes distinctes.")
        day=dte(body.get("scheduled_date"),"scheduled_date",True)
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
                notify(db,h["owner_id"],"Collecte prévue",f"Collecte planifiée le {day}.","/harvests")
            audit(db,user,"plan","tour",tid,str(ids))
            return {"id":tid,"scheduled_date":day,"harvest_ids":ids,"maturity_warnings":issues}
    if path=="/api/tours/assign" and method=="POST":
        need(user,"collection_manager","admin"); tid=int(body.get("tour_id",0)); items=body.get("assignments",[])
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
            for h in hs: notify(db,h["owner_id"],"Avancement de la récolte",f"La tournée est {state}.","/tracking")
            return {"id":tid,"status":status}
    if path=="/api/harvest-entries" and method=="POST":
        need(user,"team_lead","admin"); tid=int(body.get("tour_id",0)); hid=int(body.get("harvest_id",0))
        kg=num(body,"quantity_kg",.1,1e8); bid=int(body.get("bin_id",0)) or None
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
        with database.connect() as db:
            try: c=db.execute("""INSERT INTO resources(kind,code,name,specialty,plate,capacity_kg,quantity,state,availability_start,availability_end,notes)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                              (kind,code,name,body.get("specialty","")[:100],body.get("plate","")[:40],cap,qty,state,start,end,body.get("notes","")[:500]))
            except Exception: raise APIError(409,"Code de ressource déjà utilisé.")
            audit(db,user,"create","resource",c.lastrowid,kind)
            return {"id":c.lastrowid}
    if len(p)==3 and p[1]=="resources" and method=="PATCH":
        need(user,"logistics_manager","admin"); rid=int(p[2])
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
        with database.connect() as db:
            return {"assignments":rows(db.execute("""SELECT r.id resource_id,r.name,r.kind,t.id tour_id,t.scheduled_date,t.status,a.quantity
               FROM resources r LEFT JOIN assignments a ON a.resource_id=r.id LEFT JOIN tours t ON t.id=a.tour_id
               WHERE r.active=1 ORDER BY r.kind,r.name,t.scheduled_date""").fetchall()),
               "blocks":rows(db.execute("SELECT b.*,r.name resource_name FROM resource_blocks b JOIN resources r ON r.id=b.resource_id").fetchall())}
    if path=="/api/calendar/blocks" and method=="POST":
        need(user,"logistics_manager","admin"); rid=int(body.get("resource_id",0)); start=dte(body.get("start_date")); end=dte(body.get("end_date"))
        if end<start: raise APIError(400,"Période invalide.")
        with database.connect() as db:
            c=db.execute("INSERT INTO resource_blocks(resource_id,start_date,end_date,reason) VALUES(?,?,?,?)",
                         (rid,start,end,txt(body,"reason",True,500)))
            return {"id":c.lastrowid}
    if path=="/api/deliveries" and method=="GET":
        need(user,"mill_manager","admin","collection_manager")
        with database.connect() as db:
            return rows(db.execute("""SELECT d.*,r.code bin_code,r.name bin_name,t.scheduled_date FROM deliveries d
               JOIN resources r ON r.id=d.bin_id JOIN tours t ON t.id=d.tour_id ORDER BY d.created_at DESC""").fetchall())
    if path=="/api/deliveries/receive" and method=="PATCH":
        need(user,"mill_manager","admin"); did=int(body.get("id",0))
        with database.connect() as db:
            c=db.execute("UPDATE deliveries SET status='received',arrived_at=CURRENT_TIMESTAMP,received_by=? WHERE id=? AND status='in_transit'",(user["id"],did))
            if not c.rowcount: raise APIError(409,"Benne inconnue ou déjà réceptionnée.")
        return {"id":did,"status":"received"}
    if path=="/api/deliveries/weight" and method=="PATCH":
        need(user,"mill_manager","admin"); did=int(body.get("id",0)); kg=num(body,"weight_kg",.1,1e8); quality=txt(body,"quality",limit=100)
        with database.connect() as db:
            c=db.execute("UPDATE deliveries SET weight_kg=?,quality=?,notes=? WHERE id=? AND status='received'",
                         (kg,quality,body.get("notes","")[:500],did))
            if not c.rowcount: raise APIError(409,"Confirmez d'abord la réception.")
        return {"id":did,"weight_kg":kg}
    if path=="/api/capacities" and method=="GET":
        need(user,"mill_manager","collection_manager","admin")
        with database.connect() as db: return rows(db.execute("SELECT * FROM mill_capacities ORDER BY period_start DESC").fetchall())
    if path=="/api/capacities" and method=="POST":
        need(user,"mill_manager","admin"); name=txt(body,"mill_name",limit=140); kg=num(body,"capacity_kg",0,1e8)
        a=dte(body.get("period_start")); z=dte(body.get("period_end"))
        if z<a: raise APIError(400,"Période invalide.")
        with database.connect() as db:
            c=db.execute("INSERT INTO mill_capacities(mill_name,capacity_kg,period_start,period_end) VALUES(?,?,?,?)",(name,kg,a,z))
            return {"id":c.lastrowid}
    if path=="/api/notifications" and method=="GET":
        need(user)
        with database.connect() as db: return rows(db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",(user["id"],)).fetchall())
    if path=="/api/notifications/read" and method=="PATCH":
        need(user); nid=int(body.get("id",0))
        with database.connect() as db:
            c=db.execute("UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?",(nid,user["id"]))
            if not c.rowcount: raise APIError(404,"Notification introuvable.")
        return {"id":nid,"read":True}
    if path=="/api/performance" and method=="GET":
        need(user,"collection_manager","admin")
        period=query.get("period",["season"])[0]
        with database.connect() as db: return performance_metrics(db,period)
    if path=="/api/dashboard" and method=="GET":
        need(user)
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
        with database.connect() as db: return rows(db.execute("SELECT id,name,email,role,active,created_at FROM users ORDER BY name").fetchall())
    if path=="/api/users" and method=="POST":
        need(user,"admin"); name=txt(body,"name",limit=140); email=txt(body,"email",limit=254).lower()
        role=body.get("role"); pw=txt(body,"password",limit=200)
        if role not in security.ROLES or len(pw)<12: raise APIError(400,"Profil invalide ou mot de passe de 12 caractères minimum.")
        digest,salt=security.password_record(pw)
        with database.connect() as db:
            try: c=db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",(name,email,digest,salt,role))
            except Exception: raise APIError(409,"E-mail déjà utilisé.")
            audit(db,user,"create","user",c.lastrowid,role)
            return {"id":c.lastrowid,"name":name,"email":email,"role":role}
    if len(p)==3 and p[1]=="users" and method=="PATCH":
        need(user,"admin"); uid=int(p[2])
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
        with database.connect() as db: return rows(db.execute("SELECT * FROM registration_requests ORDER BY created_at DESC").fetchall())
    if path=="/api/registration-requests/review" and method=="PATCH":
        need(user,"admin"); rid=int(body.get("id",0)); decision=body.get("decision")
        if decision not in ("approved","rejected"): raise APIError(400,"Décision invalide.")
        with database.connect() as db:
            r=db.execute("SELECT * FROM registration_requests WHERE id=? AND status='pending'",(rid,)).fetchone()
            if not r: raise APIError(404,"Demande introuvable.")
            if decision=="approved":
                pw=txt(body,"password",limit=200)
                if len(pw)<12: raise APIError(400,"Mot de passe de 12 caractères minimum.")
                digest,salt=security.password_record(pw)
                db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?, 'farmer')",(r["name"],r["email"],digest,salt))
            db.execute("UPDATE registration_requests SET status=?,reviewed_by=?,reviewed_at=?,note=? WHERE id=?",
                       (decision,user["id"],datetime.now(timezone.utc).isoformat(),body.get("note","")[:800],rid))
            return {"id":rid,"status":decision}
    if path=="/api/settings" and method=="GET":
        need(user,"admin")
        with database.connect() as db: return {r["key"]:r["value"] for r in db.execute("SELECT key,value FROM settings")}
    if path=="/api/settings" and method in ("PUT","PATCH"):
        need(user,"admin"); allowed={"maturity_threshold","max_login_attempts","login_lock_minutes","notification_retention_days"}; vals=body.get("settings",{})
        with database.connect() as db:
            for k,v in vals.items():
                if k not in allowed: continue
                try: n=float(v)
                except: raise APIError(400,f"Paramètre invalide : {k}.")
                if k=="maturity_threshold" and not 0<=n<=1 or k!="maturity_threshold" and n<1: raise APIError(400,f"Valeur invalide : {k}.")
                db.execute("""INSERT INTO settings(key,value,updated_by) VALUES(?,?,?) ON CONFLICT(key)
                              DO UPDATE SET value=excluded.value,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",(k,str(v),user["id"]))
            audit(db,user,"configure","settings",None,json.dumps(vals))
            return {r["key"]:r["value"] for r in db.execute("SELECT key,value FROM settings")}
    if path=="/api/xml/validate" and method=="POST":
        need(user,"admin","collection_manager"); kind=txt(body,"kind",limit=40); xml=txt(body,"xml",limit=2_000_000)
        try:
            root=xml_service.validate_xml(kind,xml)
            with database.connect() as db: db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('validation',?,?, 'success','Conforme au XSD.',?)",(kind,body.get("filename",""),user["id"]))
            return {"valid":True,"root":root.tag}
        except ValueError as e:
            with database.connect() as db: db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('validation',?,?,'rejected',?,?)",(kind,body.get("filename",""),str(e)[:1000],user["id"]))
            raise APIError(422,str(e))
    if path=="/api/xml/import" and method=="POST":
        need(user,"admin"); kind=txt(body,"kind",limit=40); xml=txt(body,"xml",limit=2_000_000)
        try: root=xml_service.validate_xml(kind,xml)
        except ValueError as e: raise APIError(422,str(e))
        count=0
        with database.connect() as db:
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
                for n in root.findall("./resources/resource"):
                    db.execute("""INSERT INTO resources(kind,code,name,specialty,plate,capacity_kg,quantity,state,active,availability_start,availability_end,notes)
                                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET kind=excluded.kind,name=excluded.name,
                                  specialty=excluded.specialty,plate=excluded.plate,capacity_kg=excluded.capacity_kg,quantity=excluded.quantity,
                                  state=excluded.state,active=excluded.active,availability_start=excluded.availability_start,
                                  availability_end=excluded.availability_end,notes=excluded.notes""",
                               (n.get("kind"),n.get("code"),n.get("name"),n.get("specialty","")[:100],n.get("plate","")[:40],float(n.get("capacityKg","0")),int(n.get("quantity","1")),n.get("state","available"),int(n.get("active","true").lower() in ("true","1")),n.get("availabilityStart"),n.get("availabilityEnd"),n.get("notes","")[:500]))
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
            else: raise APIError(400,"Import non disponible pour ce XML.")
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('import',?,?, 'success',?,?)",
                       (kind,body.get("filename",""),f"{count} lignes importées.",user["id"]))
            return {"imported":count,"kind":kind}
    if path=="/api/xml/export/resources" and method=="POST":
        need(user,"logistics_manager","admin")
        with database.connect() as db:
            root=xml_service.etree.Element("referenceData", {
                "generatedAt": datetime.now(timezone.utc).isoformat()
            })
            resources_el=xml_service.etree.SubElement(root,"resources")
            resources=db.execute("SELECT * FROM resources ORDER BY kind,code").fetchall()
            for r in resources:
                attrs={"kind":r["kind"],"code":r["code"],"name":r["name"],
                       "capacityKg":str(r["capacity_kg"]),"quantity":str(r["quantity"]),
                       "state":r["state"],"active":"true" if r["active"] else "false"}
                for key,column in (("specialty","specialty"),("plate","plate"),
                                   ("availabilityStart","availability_start"),("availabilityEnd","availability_end"),
                                   ("notes","notes")):
                    if r[column]: attrs[key]=str(r[column])
                xml_service.etree.SubElement(resources_el,"resource",attrs)
            mills=db.execute("SELECT mill_name,capacity_kg,period_start,period_end FROM mill_capacities ORDER BY mill_name,period_start").fetchall()
            if mills:
                mills_el=xml_service.etree.SubElement(root,"mills")
                for m in mills:
                    xml_service.etree.SubElement(mills_el,"mill",{
                        "name":m["mill_name"],"capacityKg":str(m["capacity_kg"]),
                        "periodStart":m["period_start"],"periodEnd":m["period_end"]})
            xml=xml_service.serialize_xml(root)
            try: xml_service.validate_xml("references",xml)
            except ValueError as e: raise APIError(500,"Export XML non conforme au XSD : "+str(e))
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('export','references','references-export.xml','success',?,?)",
                       (f"{len(resources)} ressource(s) et {len(mills)} capacité(s) exportée(s).",user["id"]))
            audit(db,user,"export","references",None,f"{len(resources)} ressources, {len(mills)} capacités")
            return {"filename":"references-export.xml","xml":xml}
    if path=="/api/xml/export/report" and method=="POST":
        need(user,"admin","collection_manager")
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
            xml=xml_service.serialize_xml(root); xml_service.validate_xml("report",xml)
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id) VALUES('export','report','campaign-report.xml','success','Rapport XML valide.',?)",(user["id"],))
            return {"filename":"campaign-report.xml","xml":xml}
    if path=="/api/xml/logs" and method=="GET":
        need(user,"admin")
        with database.connect() as db: return rows(db.execute("SELECT * FROM xml_exchanges ORDER BY created_at DESC LIMIT 200").fetchall())
    if path=="/api/help/chat" and method=="POST":
        msg=txt(body,"message",limit=3000)
        if not config.GEMINI_API_KEY: raise APIError(503,"Aide IA non configurée. Ajoutez GEMINI_API_KEY dans .env. L'aide écrite reste disponible.")
        cid=body.get("conversation_id") or uuid.uuid4().hex
        with database.connect() as db:
            r=db.execute("SELECT * FROM ai_conversations WHERE id=?",(cid,)).fetchone()
            if r and (user and r["user_id"]!=user["id"] or not user and r["user_id"] is not None): raise APIError(404,"Conversation inconnue.")
            if not r: db.execute("INSERT INTO ai_conversations(id,user_id) VALUES(?,?)",(cid,user["id"] if user else None))
            db.execute("INSERT INTO ai_messages(conversation_id,role,content) VALUES(?,'user',?)",(cid,msg))
            hist=rows(db.execute("SELECT role,content FROM ai_messages WHERE conversation_id=? ORDER BY id DESC LIMIT 10",(cid,)).fetchall())[::-1]
            context="Visiteur non connecté." if not user else f"Profil connecté : {security.ROLES.get(user['role'],'utilisateur')}."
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
        with database.connect() as db:
            db.execute("INSERT INTO ai_messages(conversation_id,role,content) VALUES(?,'model',?)",(cid,answer[:6000]))
            db.execute("UPDATE ai_conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?",(cid,))
        return {"conversation_id":cid,"answer":answer}
    if path=="/api/help/history" and method=="GET":
        cid=query.get("conversation_id",[""])[0]
        if not cid: return []
        with database.connect() as db:
            r=db.execute("SELECT * FROM ai_conversations WHERE id=?",(cid,)).fetchone()
            if not r or user and r["user_id"]!=user["id"] or not user and r["user_id"] is not None: raise APIError(404,"Conversation inconnue.")
            return rows(db.execute("SELECT role,content,created_at FROM ai_messages WHERE conversation_id=? ORDER BY id",(cid,)).fetchall())
    raise APIError(404,"Route API inconnue.")
