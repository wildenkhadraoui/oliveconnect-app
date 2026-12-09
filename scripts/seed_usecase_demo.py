"""Seed isolated, clearly labelled UI data for OliveConnect reviews."""
from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import config, database, security

config.DB_PATH = Path(os.environ.get("OLIVECONNECT_DB", Path(__file__).with_name("ui-demo.sqlite3")))
config.DEMO_MODE = False
if not any(part in config.DB_PATH.name.lower() for part in ("demo", "test")):
    raise SystemExit("Refus du seed : le nom de la base doit contenir 'demo' ou 'test'.")
database.initialize()

DEMO_PASSWORD = secrets.token_urlsafe(18)
ACTORS = [
    ("Wilden Khadaroui", "wilden@example.demo", "admin"),
    ("Rahma Ben Hassine", "rahma@example.demo", "farmer"),
    ("Alaa Missaoui", "alaa@example.demo", "collection_manager"),
    ("Sofiane Jlassi", "sofiane@example.demo", "team_lead"),
    ("Mouna Khemiri", "mouna@example.demo", "logistics_manager"),
    ("Hichem Gharbi", "hichem@example.demo", "mill_manager"),
    ("Sana Trabelsi", "sana@example.demo", "farmer"),
    ("Nabil Ayari", "nabil@example.demo", "farmer"),
]

# Fictional demo parcels are placed in the rural olive-growing area near Chaal
# (about 34.6244 N, 10.2927 E). Their outlines are illustrative, not surveyed boundaries.
ORCHARDS = [
    ("rahma@example.demo", "DÉMO · Verger El Amal", 34.6225, 10.2877, 3.8, "Chemlali", .44),
    ("rahma@example.demo", "DÉMO · Oliviers Sidi Mansour", 34.6252, 10.2898, 2.4, "Chetoui", .69),
    ("rahma@example.demo", "DÉMO · Domaine Chott Meriem", 34.6273, 10.2947, 4.6, "Chemlali", .88),
    ("sana@example.demo", "DÉMO · Verger Jasmin", 34.6210, 10.2995, 2.1, "Chetoui", .28),
    ("sana@example.demo", "DÉMO · Oliviers du Nord", 34.6180, 10.2930, 5.2, "Chemlali", .78),
    ("nabil@example.demo", "DÉMO · Verger des Oliviers", 34.6290, 10.2870, 1.9, "Chemlali", .58),
    ("nabil@example.demo", "DÉMO · Domaine du Sahel", 34.6238, 10.3020, 6.1, "Chetoui", .93),
]

def illustrative_boundary(lat, lon, area_ha):
    # Approximate an irregular example footprint sized from the listed hectares.
    side_m = (area_ha * 10_000) ** .5
    dlat, dlon = side_m / 111_320 / 2, side_m / (92_000 * 2)
    return [[lat-dlat,lon-dlon*.85],[lat+dlat*.12,lon-dlon],[lat+dlat,lon-dlon*.1],
            [lat+dlat*.52,lon+dlon],[lat-dlat*.8,lon+dlon*.72]]

def get_or_create(db, sql, args):
    row = db.execute(sql, args).fetchone()
    return row[0] if row else None

dig, salt = security.password_record(DEMO_PASSWORD)
today = date.today()
tomorrow = today + timedelta(days=1)
future = today + timedelta(days=3)
observed = datetime.now(timezone.utc).isoformat()

with database.connect() as db:
    # Clean up legacy records only in the disposable demo database. Never delete
    # existing rows when this script is pointed at the application's database.
    if config.DB_PATH.resolve() == Path(__file__).with_name("ui-demo.sqlite3").resolve():
        legacy_names = ("Verger El Amal", "Oliviers Sidi Mansour", "Domaine Chott Meriem")
        marks = ",".join("?" for _ in legacy_names)
        legacy_orchards = [r[0] for r in db.execute(
            f"SELECT id FROM orchards WHERE name IN ({marks})", legacy_names
        )]
        for oid in legacy_orchards:
            legacy_harvests = [r[0] for r in db.execute(
                "SELECT id FROM harvest_requests WHERE orchard_id=?", (oid,)
            )]
            for hid in legacy_harvests:
                legacy_tours = [r[0] for r in db.execute(
                    "SELECT tour_id FROM tour_harvests WHERE harvest_id=?", (hid,)
                )]
                db.execute("DELETE FROM harvest_entries WHERE harvest_id=?", (hid,))
                db.execute("DELETE FROM tour_harvests WHERE harvest_id=?", (hid,))
                db.execute("DELETE FROM harvest_history WHERE harvest_id=?", (hid,))
                db.execute("DELETE FROM harvest_requests WHERE id=?", (hid,))
                for tid in legacy_tours:
                    if not db.execute("SELECT 1 FROM tour_harvests WHERE tour_id=?", (tid,)).fetchone():
                        db.execute("DELETE FROM deliveries WHERE tour_id=?", (tid,))
                        db.execute("DELETE FROM assignments WHERE tour_id=?", (tid,))
                        db.execute("DELETE FROM tours WHERE id=?", (tid,))
            legacy_alerts = [r[0] for r in db.execute("SELECT id FROM alerts WHERE orchard_id=?", (oid,))]
            for aid in legacy_alerts:
                db.execute("DELETE FROM alert_history WHERE alert_id=?", (aid,))
                db.execute("DELETE FROM alerts WHERE id=?", (aid,))
            db.execute("DELETE FROM maturity_measurements WHERE orchard_id=?", (oid,))
            db.execute("DELETE FROM weather_measurements WHERE orchard_id=?", (oid,))
            db.execute("DELETE FROM plots WHERE orchard_id=?", (oid,))
            db.execute("DELETE FROM orchards WHERE id=?", (oid,))

    user_ids = {}
    for name, email, role in ACTORS:
        user_id = get_or_create(db, "SELECT id FROM users WHERE email=?", (email,))
        if user_id is None:
            legacy_login = {
                "wilden@example.demo": ("wilden", "admin"),
                "alaa@example.demo": ("alaa", "collection_manager"),
            }.get(email)
            if legacy_login:
                row = db.execute(
                    "SELECT id FROM users WHERE lower(name)=? AND role=? ORDER BY id LIMIT 1",
                    legacy_login,
                ).fetchone()
                if row:
                    user_id = row[0]
                    # The user requested these exact display names. Preserve the
                    # existing account's email, role, password and sessions.
                    db.execute("UPDATE users SET name=? WHERE id=?", (name, user_id))
        if user_id is None:
            db.execute(
                "INSERT OR IGNORE INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,?)",
                (name, email, dig, salt, role),
            )
            user_id = get_or_create(db, "SELECT id FROM users WHERE email=?", (email,))
        user_ids[email] = user_id
        # All roles in this isolated sample database must be usable for the walkthrough.
        db.execute("UPDATE users SET name=?,role=?,active=1,password_hash=?,salt=?,failed_attempts=0,locked_until=NULL WHERE id=?",
                   (name, role, dig, salt, user_id))

    db.execute("INSERT OR IGNORE INTO olive_varieties(name,optimal_maturity) VALUES('Chemlali',.72),('Chetoui',.76)")
    orchard_ids = []
    for owner_email, name, lat, lon, area, variety, score in ORCHARDS:
        boundary = illustrative_boundary(lat, lon, area)
        owner_id = user_ids[owner_email]
        row = db.execute("SELECT id FROM orchards WHERE owner_id=? AND name=?", (owner_id, name)).fetchone()
        if row:
            oid = row[0]
            db.execute("""UPDATE orchards SET latitude=?,longitude=?,area_ha=?,variety=?,tree_count=185,
                publicly_visible=1,status='available',maturity_score=? WHERE id=?""",
                (lat, lon, area, variety, score, oid))
        else:
            cur = db.execute("""INSERT INTO orchards(owner_id,name,latitude,longitude,area_ha,variety,tree_count,
                publicly_visible,status,maturity_score) VALUES(?,?,?,?,?,?,185,1,'available',?)""",
                (owner_id, name, lat, lon, area, variety, score))
            oid = cur.lastrowid
        orchard_ids.append(oid)
        db.execute("""INSERT INTO plots(orchard_id,code,area_ha,variety,tree_count,geometry_json)
            VALUES(?,?,?,?,?,?) ON CONFLICT(orchard_id,code) DO UPDATE SET area_ha=excluded.area_ha,
            variety=excluded.variety,tree_count=excluded.tree_count,geometry_json=excluded.geometry_json""",
            (oid, "P-01", area, variety, 185, json.dumps(boundary, separators=(",", ":"))))
        db.execute("DELETE FROM maturity_measurements WHERE orchard_id=? AND source='demo'", (oid,))
        db.execute("INSERT INTO maturity_measurements(orchard_id,score,observed_at,source) VALUES(?,?,?,'demo')",
                   (oid, score, observed))

    # Give each sample farmer visible work at more than one maturity stage.
    statuses = ["pending_review", "approved", "approved", "pending_review", "scheduled", "pending_review", "approved"]
    harvest_ids = []
    for index, (oid, status) in enumerate(zip(orchard_ids, statuses)):
        owner_id = db.execute("SELECT owner_id FROM orchards WHERE id=?", (oid,)).fetchone()[0]
        existing = db.execute("SELECT id FROM harvest_requests WHERE orchard_id=? AND harvest_type='planned' ORDER BY id LIMIT 1", (oid,)).fetchone()
        desired = ((today - timedelta(days=1)).isoformat() if status == "completed" else
                   future.isoformat() if status != "pending_review" else
                   (today + timedelta(days=6 + index)).isoformat())
        kg = 600 + index * 90
        if existing:
            hid = existing[0]
            db.execute("UPDATE harvest_requests SET owner_id=?,desired_date=?,estimated_kg=?,status=?,reviewed_by=NULL,reviewed_at=NULL WHERE id=?",
                       (owner_id, desired, kg, status, hid))
        else:
            cur = db.execute("INSERT INTO harvest_requests(orchard_id,owner_id,harvest_type,desired_date,estimated_kg,status) VALUES(?,?,'planned',?,?,?)",
                             (oid, owner_id, desired, kg, status))
            hid = cur.lastrowid
        harvest_ids.append(hid)

    for oid, kind, description in (
        (orchard_ids[0], "ravageurs", "DÉMO : vérifier une petite zone du verger."),
        (orchard_ids[4], "maturité optimale", "DÉMO : maturité proche du seuil de récolte."),
    ):
        if not db.execute("SELECT 1 FROM alerts WHERE orchard_id=? AND description=?", (oid, description)).fetchone():
            orchard = db.execute("SELECT owner_id,latitude,longitude FROM orchards WHERE id=?", (oid,)).fetchone()
            cur = db.execute("INSERT INTO alerts(orchard_id,owner_id,alert_type,description,latitude,longitude) VALUES(?,?,?,?,?,?)",
                             (oid, orchard["owner_id"], kind, description, orchard["latitude"], orchard["longitude"]))
            db.execute("INSERT INTO alert_history(alert_id,actor_id,status,note) VALUES(?,?,'new','Donnée de démonstration.')",
                       (cur.lastrowid, orchard["owner_id"]))

    resource_specs = [
        ("worker", "DEMO-WRK-01", "Équipe de récolte démo", "Récolte", "", 0, 8, "available"),
        ("tractor", "DEMO-TR-01", "Tracteur démo", "Transport", "DEMO-TN-001", 0, 1, "available"),
        ("bin", "DEMO-BIN-01", "Benne démo 1", "", "", 1200, 2, "available"),
        ("equipment", "DEMO-EQ-01", "Filets de récolte démo", "Récolte", "", 0, 12, "available"),
        ("equipment", "DEMO-EQ-02", "Équipement démo en maintenance", "Récolte", "", 0, 1, "maintenance"),
    ]
    resource_ids = {}
    for kind, code, name, specialty, plate, cap, qty, state in resource_specs:
        db.execute("""INSERT OR IGNORE INTO resources(kind,code,name,specialty,plate,capacity_kg,quantity,state,notes)
            VALUES(?,?,?,?,?,?,?,?, 'Ressource fictive réservée aux essais locaux.')""",
            (kind, code, name, specialty, plate, cap, qty, state))
        resource_ids[code] = get_or_create(db, "SELECT id FROM resources WHERE code=?", (code,))

    # Seed planned, active, and completed collection tours for the use-case walkthrough.
    tour_specs = [
        (tomorrow.isoformat(), user_ids["sofiane@example.demo"], "planned", "DÉMO UI — tournée planifiée", harvest_ids[6],
         ["DEMO-WRK-01", "DEMO-TR-01", "DEMO-BIN-01", "DEMO-EQ-01"]),
        (today.isoformat(), user_ids["sofiane@example.demo"], "in_progress", "DÉMO UI — tournée en cours", harvest_ids[4],
         ["DEMO-WRK-01", "DEMO-BIN-01"]),
        ((today - timedelta(days=1)).isoformat(), user_ids["sofiane@example.demo"], "completed", "DÉMO UI — tournée terminée", harvest_ids[2],
         ["DEMO-WRK-01", "DEMO-BIN-01"]),
    ]
    tour_ids = []
    for day, lead_id, status, notes, hid, codes in tour_specs:
        row = db.execute("SELECT id FROM tours WHERE notes=?", (notes,)).fetchone()
        if row:
            tid = row[0]
            db.execute("UPDATE tours SET scheduled_date=?,lead_user_id=?,manager_id=?,status=?,started_at=?,completed_at=? WHERE id=?",
                       (day, lead_id, user_ids["alaa@example.demo"], status,
                        observed if status in ("in_progress", "completed") else None,
                        observed if status == "completed" else None, tid))
        else:
            cur = db.execute("INSERT INTO tours(scheduled_date,lead_user_id,manager_id,status,notes,started_at,completed_at) VALUES(?,?,?,?,?,?,?)",
                             (day, lead_id, user_ids["alaa@example.demo"], status, notes,
                 observed if status in ("in_progress", "completed") else None,
                 observed if status == "completed" else None))
            tid = cur.lastrowid
        tour_ids.append(tid)
        db.execute("DELETE FROM tour_harvests WHERE tour_id=?", (tid,))
        db.execute("INSERT OR IGNORE INTO tour_harvests(tour_id,harvest_id) VALUES(?,?)", (tid, hid))
        db.execute("UPDATE harvest_requests SET status=? WHERE id=?",
                   ("completed" if status == "completed" else "scheduled", hid))
        db.execute("DELETE FROM assignments WHERE tour_id=?", (tid,))
        db.execute("DELETE FROM deliveries WHERE tour_id=?", (tid,))
        for code in codes:
            rid = resource_ids[code]
            db.execute("INSERT INTO assignments(tour_id,resource_id,quantity) VALUES(?,?,?)", (tid, rid, 1))
            if code.startswith("DEMO-BIN"):
                db.execute("INSERT INTO deliveries(tour_id,bin_id,status) VALUES(?,?,'in_transit')", (tid, rid))
        if status in ("in_progress", "completed"):
            bin_id = resource_ids["DEMO-BIN-01"]
            quantity = 520 if status == "in_progress" else 980
            if not db.execute("SELECT 1 FROM harvest_entries WHERE tour_id=? AND harvest_id=?", (tid, hid)).fetchone():
                db.execute("INSERT INTO harvest_entries(tour_id,harvest_id,orchard_id,bin_id,quantity_kg,recorded_by) VALUES(?,?,?,?,?,?)",
                           (tid, hid, db.execute("SELECT orchard_id FROM harvest_requests WHERE id=?", (hid,)).fetchone()[0],
                            bin_id, quantity, lead_id))
            if status == "completed":
                db.execute("UPDATE deliveries SET status='received',arrived_at=?,weight_kg=?,quality=?,received_by=?,notes=? WHERE tour_id=? AND bin_id=?",
                           (observed, 965.5, "Extra vierge · lot démo", user_ids["hichem@example.demo"],
                            "Réception de démonstration; données fictives.", tid, bin_id))

    if not db.execute("SELECT 1 FROM mill_capacities WHERE mill_name='DÉMO · Pressoir de Sfax' LIMIT 1").fetchone():
        db.execute("INSERT INTO mill_capacities(mill_name,capacity_kg,period_start,period_end,source) VALUES(?,?,?,?, 'manual')",
                   ("DÉMO · Pressoir de Sfax", 9000, today.isoformat(), (today + timedelta(days=30)).isoformat()))

    for oid in orchard_ids:
        if not db.execute("SELECT 1 FROM weather_measurements WHERE orchard_id=? AND source='demo'", (oid,)).fetchone():
            db.execute("INSERT INTO weather_measurements(orchard_id,rain_mm,temperature_c,observed_at,source) VALUES(?,2.4,21.0,?,'demo')",
                       (oid, observed))

    if not db.execute("SELECT 1 FROM registration_requests WHERE email='demo.agriculteur@example.demo'").fetchone():
        db.execute("INSERT INTO registration_requests(name,email,phone,orchard_summary,status,note) VALUES(?,?,?,?, 'pending','Demande fictive pour tester la validation administrateur.')",
                   ("Demo Agriculteur", "demo.agriculteur@example.demo", "+216 00 000 000", "Deux parcelles de démonstration"))

    # Representative exchange records make the XML monitoring use cases immediately explorable.
    xml_examples = [
        ("import", "references", "references.xml", "success", "Référentiels de démonstration importés."),
        ("import", "weather", "weather.xml", "success", "Mesures météo de démonstration importées."),
        ("import", "maturity", "maturity.xml", "success", "Mesures de maturité de démonstration importées."),
        ("import", "capacity", "capacity.xml", "success", "Capacité de pressoir de démonstration importée."),
        ("validation", "harvest", "harvest.xml", "success", "Déclaration de récolte conforme au XSD."),
        ("validation", "alert", "alert.xml", "success", "Alerte de verger conforme au XSD."),
        ("export", "report", "campaign-report.xml", "success", "Rapport de campagne de démonstration exporté."),
    ]
    for direction, kind, filename, status, message in xml_examples:
        if not db.execute("SELECT 1 FROM xml_exchanges WHERE filename=?", ("DÉMO " + filename,)).fetchone():
            payload_path = config.ROOT / "samples" / filename
            payload = payload_path.read_text(encoding="utf-8") if payload_path.exists() else None
            db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,payload) VALUES(?,?,?,?,?,?,?)",
                       (direction, kind, "DÉMO " + filename, status, message, user_ids["wilden@example.demo"], payload))
    retry_xml = ('<?xml version="1.0" encoding="UTF-8"?>'
                 '<referenceData><varieties><variety name="Chemlali" optimalMaturity="0.74"/>'
                 '</varieties><orchards><orchard id="DÉMO-RETRY-01" name="DÉMO · Verger à réimporter" '
                 'ownerEmail="rahma@example.demo" latitude="34.6240" longitude="10.2910" areaHa="1.2" '
                 'variety="Chemlali" treeCount="55" publiclyVisible="true"><plots><plot number="P-XML-01" '
                 'areaHa="1.2" variety="Chemlali" treeCount="55"/></plots></orchard></orchards></referenceData>')
    if not db.execute("SELECT 1 FROM xml_exchanges WHERE filename='DÉMO references-retry.xml'").fetchone():
        db.execute("INSERT INTO xml_exchanges(direction,kind,filename,status,message,actor_id,payload) VALUES('import','references','DÉMO references-retry.xml','rejected','Échange fictif en échec; charge utile corrigée disponible pour tester Relancer.',?,?)",
                   (user_ids["wilden@example.demo"], retry_xml))

    for email, title, body, link in (
        ("rahma@example.demo", "DÉMO · Récolte à préparer", "Une demande de récolte est en attente de validation.", "/harvests"),
        ("alaa@example.demo", "DÉMO · Campagne prête", "Des parcelles de démonstration attendent une tournée.", "/dashboard"),
    ):
        uid = user_ids[email]
        if not db.execute("SELECT 1 FROM notifications WHERE user_id=? AND title=?", (uid, title)).fetchone():
            db.execute("INSERT INTO notifications(user_id,title,body,link) VALUES(?,?,?,?)", (uid, title, body, link))

print(f"Démo prête : {len({owner for owner, *_ in ORCHARDS})} agriculteurs, {len(ORCHARDS)} vergers, 3 tournées (planifiée/en cours/terminée), ressources, alertes et journaux XML.")
print(f"Base ciblée : {config.DB_PATH}. Les parcelles fictives sont préfixées DÉMO.")
print(f"Mot de passe temporaire commun aux comptes de démonstration : {DEMO_PASSWORD}")
print("Conservez-le dans un gestionnaire de mots de passe. Une nouvelle exécution le renouvelle.")
