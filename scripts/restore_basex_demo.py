"""Restore local OliveConnect walkthrough users and representative BaseX scenarios."""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config, security
from backend.basex_db import BaseXDB
from backend.basex_domain import BaseXDomainStore
from backend.basex_identity import BaseXIdentityStore


PASSWORD = "123456789123"
SCORES = (.44, .69, .88, .28, .78, .58, .93)


def main() -> None:
    if config.STORAGE_BACKEND != "basex":
        raise SystemExit("Refus : STORAGE_BACKEND doit valoir basex.")

    identity = BaseXIdentityStore()
    password_hash, salt = security.password_record(PASSWORD)
    users = identity.users()
    if not users:
        raise SystemExit("La base BaseX ne contient aucun compte OliveConnect.")

    actor_by_role = {}
    updated = []
    for user in users:
        user.update(password_hash=password_hash, salt=salt, active=True,
                    failed_attempts=0, locked_until=None)
        identity.save_user(user)
        identity.delete_sessions_for_user(user["id"])
        actor_by_role.setdefault(user["role"], user)
        updated.append(user["email"])

    now = datetime.now(timezone.utc).isoformat()
    domain = BaseXDomainStore()
    with BaseXDB() as db:
        orchards = sorted(db.find("orchards"), key=lambda item: int(item.get("id", 0)))
        for orchard, score in zip(orchards, SCORES):
            orchard.set("maturityScore", str(score))
            db.put("orchards", int(orchard.get("id")), orchard)
            measurements = db.find("maturity_measurements", orchardId=int(orchard.get("id")))
            measurements.sort(key=lambda item: (item.get("observedAt", ""), int(item.get("id", 0))), reverse=True)
            if measurements:
                latest = measurements[0]
                latest.set("score", str(score))
                latest.set("observedAt", now)
                latest.set("source", "demo")
                db.put("maturity_measurements", int(latest.get("id")), latest)

    if not any(item.get("status") == "pending" for item in identity.registration_requests()):
        identity.create_registration_request(
            name="Visiteur Démo", email="visiteur.demo@example.test", phone="+216 00 000 000",
            orchard_summary="Demande fictive pour tester la validation d'inscription par l'administrateur.",
            role="farmer",
        )

    admin = actor_by_role.get("admin")
    lead = actor_by_role.get("team_lead")
    mill = actor_by_role.get("mill_manager")
    if admin and lead and mill:
        with BaseXDB() as db:
            tours = db.find("tours")
            has_completed_demo = any("tournée terminée" in item.get("notes", "").lower() for item in tours)
            resources = db.find("resources")
            bin_resource = next((item for item in resources if item.tag == "bin" and item.get("state") == "available"), None)
            harvests = db.find("harvests")
            orchards_by_id = {item.get("id"): item for item in db.find("orchards")}
            varieties = {item.get("name", "").casefold(): item for item in db.find("varieties")}
            linked_harvests = {ref.get("ref") for tour in tours for ref in tour.findall("harvestRef")}
            eligible = next((item for item in harvests if item.get("status") == "approved"
                and item.get("id") not in linked_harvests
                and float(orchards_by_id.get(item.get("orchardId"), {}).get("maturityScore", 0)) >= float(
                    varieties.get(orchards_by_id.get(item.get("orchardId"), {}).get("variety", "").casefold(), {}).get("optimalMaturity", .72))), None)

        if not has_completed_demo and bin_resource is not None and eligible is not None:
            planned = domain.create_tour(
                harvest_ids=[int(eligible.get("id"))],
                scheduled_date=(date.today() + timedelta(days=5)).isoformat(),
                lead_user_id=lead["id"], manager_id=admin["id"], notes="DÉMO UI · tournée terminée",
            )
            if "id" in planned:
                tour_id = planned["id"]
                assigned = domain.assign_resources(tour_id, [{"resource_id": int(bin_resource.get("id")), "quantity": 1}], admin["id"])
                if "error" not in assigned:
                    lead_actor = {"id": lead["id"], "role": "team_lead"}
                    domain.progress_tour(tour_id, status="in_progress", actor=lead_actor)
                    domain.harvest_entry(tour_id=tour_id, harvest_id=int(eligible.get("id")),
                        quantity_kg=420, bin_id=int(bin_resource.get("id")), actor=lead_actor)
                    domain.progress_tour(tour_id, status="completed", actor=lead_actor)
                    delivery = next((item for item in domain.deliveries()
                                     if item.get("tour_id") == tour_id and item.get("status") == "in_transit"), None)
                    if delivery:
                        domain.receive_delivery(delivery["id"], mill["id"])
                        domain.weigh_delivery(delivery["id"], weight_kg=418.5,
                            quality="Lot fictif de démonstration", notes="Données de test", actor_id=mill["id"])

    print(f"BaseX active : {config.BASEX_DB}")
    print(f"Comptes activés/réinitialisés : {len(updated)}")
    print("Niveaux de maturité rétablis pour afficher les 4 couleurs de la carte.")
    print("Demande d'inscription visiteur en attente ajoutée si nécessaire.")
    print("Scénario de tournée terminée ajouté si les données existantes le permettent.")
    print(f"Mot de passe de démonstration commun : {PASSWORD}")
    for email in updated:
        print(f"  {email}")


if __name__ == "__main__":
    main()
